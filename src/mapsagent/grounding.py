"""Screenshot vs screenshot: vision LLM and Jev Box locate the same annotated target on the same image.

Both receive the identical `prepare_for_model` image and the identical description from
grounding/annotations.v1.yaml (committed before either model ran). Both answers are normalized to screenshot
pixels; a hit is a predicted centre inside the annotated bounds and outside any excluded rect. Nothing is
executed on a device and none of this enters journey metrics. Output: grounding/results/<timestamp>/.
"""

from __future__ import annotations

import io
import json
import time
from pathlib import Path

import yaml
from PIL import Image, ImageDraw

from .agents.lookup import box_lookup
from .metrics.report import call_cost
from .observe.frames import prepare_for_model
from .settings import eval_config
from .trace.store import RunStore

ROOT = Path(__file__).resolve().parents[2]
GROUNDING = ROOT / "grounding"

VISION_SYSTEM = (
    "You locate one control on an iPhone screenshot. Return the pixel coordinates of the centre of the "
    "described control in the attached image (origin top-left, x to the right, y down)."
)
POINT_SCHEMA = {
    "type": "object",
    "properties": {"x": {"type": "number"}, "y": {"type": "number"}},
    "required": ["x", "y"],
    "additionalProperties": False,
}


def _px(rect_pt: list[float], k: float) -> list[float]:
    x, y, w, h = rect_pt
    return [x * k, y * k, w * k, h * k]


def _inside(p: tuple[float, float], r: list[float]) -> bool:
    return r[0] <= p[0] <= r[0] + r[2] and r[1] <= p[1] <= r[1] + r[3]


def is_hit(p: tuple[float, float] | None, target_px: list[float], exclude_px: list[list[float]]) -> bool | None:
    if p is None:
        return None
    return _inside(p, target_px) and not any(_inside(p, e) for e in exclude_px)


def _cost(calls) -> float | None:
    costs = [call_cost(c) for c in calls]
    return None if not costs or None in costs else round(sum(costs), 6)


def vision_result(llm, store: RunStore, png: bytes, description: str, tag: str, max_side: int) -> dict:
    sent, w, h = prepare_for_model(png, max_side)
    ref = store.save_sent_image(f"vision_{tag}", sent, w, h)
    text = f"Image size: {w}x{h} pixels.\nControl: {description}"
    out, call = llm.ask_json("grounding_point", VISION_SYSTEM, text, sent, ref, POINT_SCHEMA, "point")
    store.add_call(call)
    scr_w, scr_h = Image.open(io.BytesIO(png)).size
    pt = [out["x"] * scr_w / w, out["y"] * scr_h / h] if out else None
    return {
        "point_px": pt,
        "raw_point_sent_px": [out["x"], out["y"]] if out else None,
        "sent_size": [w, h],
        "latency_s": round(call.latency_s, 3),
        "cost_usd": _cost([call]),
        "input_tokens": call.input_tokens,
        "output_tokens": call.output_tokens,
        "model_returned": call.model_returned,
        "error": call.error,
    }


def box_result(jev, store: RunStore, png: bytes, window, key: str, description: str, tag: str, cfg, max_side) -> dict:
    res = box_lookup(
        jev, store, png, window, key, description, f"box_{tag}",
        cfg["jev"]["box_min_visible"], cfg["jev"]["box_min_confidence"], max_side,
    )  # fmt: skip
    for c in res.calls:
        store.add_call(c)
    sm = res.summary
    k = Image.open(io.BytesIO(png)).size[0] / window[0]
    rect = [sm.rect_pt.x * k, sm.rect_pt.y * k, sm.rect_pt.w * k, sm.rect_pt.h * k] if sm else None
    return {
        "point_px": [rect[0] + rect[2] / 2, rect[1] + rect[3] / 2] if rect else None,
        "box_px": rect,
        "box_normalized": sm.box if sm else None,
        "confidence": sm.confidence if sm else None,
        "visible_probability": sm.visible_probability if sm else None,
        "accepted_by_agent_thresholds": sm.accepted if sm else None,
        "latency_s": round(res.infer_s, 3),
        "cost_usd": _cost(res.calls),
        "input_tokens": sum(c.input_tokens or 0 for c in res.calls),
        "output_tokens": sum(c.output_tokens or 0 for c in res.calls),
        "model_returned": res.calls[-1].model_returned if res.calls else None,
        "error": res.error,
    }


USER_TURN = "Change of plans. Show me the walk back."
REORDER_FRAME = ROOT / "runs/20261203T024025-baseline-dev-ferry-citylights/frames/t2_s01_pre.png"
# The hand-written handle sentence must not be sent. These phrases are the check.
_FORBIDDEN = ("drag handle", "three horizontal lines", "right end", "starting-point row")


def _forbid(text: str) -> None:
    low = text.lower()
    found = [p for p in _FORBIDDEN if p in low]
    if found:
        raise RuntimeError(f"prompt contains a hand-written handle phrase: {found}")


def run_reorder_user_turn(s) -> Path:
    """One vision call and one Jev Box call on the pre-drag frame.

    Both receive that screenshot and the user's turn, and not the catalog sentence.
    """
    from .agents.prompts import BASELINE_SCHEMA
    from .models.openai_io import OpenAIVision
    from .models.typesafe_io import JevClient

    _forbid(USER_TURN)
    if not REORDER_FRAME.exists():
        raise RuntimeError(f"missing frame {REORDER_FRAME}")
    cfg = eval_config()
    ann = yaml.safe_load((GROUNDING / "annotations.v1.yaml").read_text())
    item = next(it for it in ann["items"] if it["id"] == "reorder_handle")
    if item.get("prompt") != USER_TURN:
        raise RuntimeError("reorder_handle prompt is not the user's turn")
    window = tuple(ann["window_pt"])
    png = REORDER_FRAME.read_bytes()
    out = GROUNDING / "results" / time.strftime("%Y%m%dT%H%M%S")
    store = RunStore(out)
    llm = OpenAIVision(s.baseline_model or "", s.openai_api_key, s.baseline_reasoning_effort)
    jev = JevClient(cfg["models"]["jev"], s.typesafe_api_key)

    sent, w, h = prepare_for_model(png, s.image_max_side)
    ref = store.save_sent_image("vision_reorder_user_turn", sent, w, h)
    system = (
        f"The attached image is an iPhone screenshot, {w} pixels wide and {h} pixels tall. "
        "The user message is the request. Return the next action."
    )
    _forbid(system)
    raw, call = llm.ask_json("reorder_user_turn", system, USER_TURN, sent, ref, BASELINE_SCHEMA, "phone_action")
    store.add_call(call)
    scr_w, scr_h = Image.open(io.BytesIO(png)).size
    point = None
    if raw and raw.get("x") is not None and raw.get("y") is not None:
        point = [raw["x"] * scr_w / w, raw["y"] * scr_h / h]
    k = scr_w / window[0]
    target_px = _px(item["target_pt"], k)
    vision = {
        "action": raw.get("action") if raw else None,
        "direction": raw.get("direction") if raw else None,
        "text": raw.get("text") if raw else None,
        "reason": raw.get("reason") if raw else None,
        "response": raw,
        "point_px": point,
        "raw_point_sent_px": [raw["x"], raw["y"]] if point else None,
        "sent_size": [w, h],
        "latency_s": round(call.latency_s, 3),
        "cost_usd": _cost([call]),
        "input_tokens": call.input_tokens,
        "output_tokens": call.output_tokens,
        "model_returned": call.model_returned,
        "error": call.error,
        "hit": is_hit(tuple(point) if point else None, target_px, []),
    }

    from typesafe_sdk import Box, Noul
    from typesafe_sdk import Image as JevImage

    box_sent, bw, bh = prepare_for_model(png, s.image_max_side)
    box_ref = store.save_sent_image("box_reorder_user_turn", box_sent, bw, bh)
    _forbid(USER_TURN)
    questions = {"target": Box(instructions=USER_TURN), "visible": Noul(instructions=USER_TURN)}
    resp, calls = jev.ask(
        purpose="jev_box",
        state={"screen": JevImage(box_sent)},
        state_for_log={"screen": {"image": box_ref.path, "sha256": box_ref.sha256, "size": [bw, bh]}},
        questions=questions,
        images=[box_ref],
    )
    for c in calls:
        store.add_call(c)
    jev_res: dict = {
        "latency_s": round(sum(c.latency_s for c in calls), 3),
        "cost_usd": _cost(calls),
        "input_tokens": sum(c.input_tokens or 0 for c in calls),
        "output_tokens": sum(c.output_tokens or 0 for c in calls),
        "model_returned": calls[-1].model_returned if calls else None,
        "error": None if resp is not None else (calls[-1].error if calls else "no call"),
        "point_px": None,
        "box_px": None,
        "confidence": None,
        "visible_probability": None,
    }
    if resp is not None:
        from .geometry import box_to_rect

        box_ans = resp.answers["target"]
        visible = resp.answers["visible"].noul
        edges = box_ans.box.model_dump()
        rect = box_to_rect(edges, *window, confidence=box_ans.confidence)
        box_px = [rect.x * k, rect.y * k, rect.w * k, rect.h * k]
        centre = (box_px[0] + box_px[2] / 2, box_px[1] + box_px[3] / 2)
        jev_res.update(
            {
                "point_px": [centre[0], centre[1]],
                "box_px": box_px,
                "box_normalized": edges,
                "confidence": box_ans.confidence,
                "visible_probability": visible,
                "accepted_by_agent_thresholds": visible >= cfg["jev"]["box_min_visible"]
                and (box_ans.confidence or 0.0) >= cfg["jev"]["box_min_confidence"],
                "hit": is_hit(centre, target_px, []),
            }
        )
    else:
        jev_res["hit"] = None

    summary = {
        "annotations": "grounding/annotations.v1.yaml",
        "models": {"vision_llm": s.baseline_model, "jev_box": cfg["models"]["jev"]},
        "repeats": 1,
        "note": "Reorder card only. Both models received the screenshot and the user's turn.",
        "items": [
            {
                "id": "reorder_handle",
                "kind": item["kind"],
                "repeat": 1,
                "prompt": USER_TURN,
                "frame": "grounding/frames/reorder_handle.png",
                "source_frame": "runs/20261203T024025-baseline-dev-ferry-citylights/frames/t2_s01_pre.png",
                "target_px": target_px,
                "exclude_px": [],
                "results": {"vision_llm": vision, "jev_box": jev_res},
            }
        ],
    }
    (out / "results.json").write_text(json.dumps(summary, indent=2, default=str))
    return out


def run_grounding(s, repeats: int = 1) -> Path:
    from .models.openai_io import OpenAIVision
    from .models.typesafe_io import JevClient

    cfg = eval_config()
    ann = yaml.safe_load((GROUNDING / "annotations.v1.yaml").read_text())
    window = tuple(ann["window_pt"])
    out = GROUNDING / "results" / time.strftime("%Y%m%dT%H%M%S")
    store = RunStore(out)
    llm = OpenAIVision(s.baseline_model or "", s.openai_api_key, s.baseline_reasoning_effort)
    jev = JevClient(cfg["models"]["jev"], s.typesafe_api_key)

    items = []
    for r in range(repeats):
        for i, it in enumerate(ann["items"]):
            png = (GROUNDING / it["frame"]).read_bytes()
            k = Image.open(io.BytesIO(png)).size[0] / window[0]
            target_px = _px(it["target_pt"], k)
            exclude_px = [_px(e, k) for e in it.get("exclude_pt", [])]
            tag = f"{it['id']}_r{r + 1}"
            text = it["prompt"] if it.get("prompt") else it["description"]
            order = ["vision_llm", "jev_box"] if (r + i) % 2 == 0 else ["jev_box", "vision_llm"]
            results: dict[str, dict] = {}
            for who in order:
                if who == "vision_llm":
                    results[who] = vision_result(llm, store, png, text, tag, s.image_max_side)
                else:
                    results[who] = box_result(jev, store, png, window, it["id"], text, tag, cfg, s.image_max_side)
                results[who]["hit"] = is_hit(results[who]["point_px"], target_px, exclude_px)
            items.append(
                {
                    "id": it["id"],
                    "kind": it["kind"],
                    "repeat": r + 1,
                    "prompt": it.get("prompt"),
                    "description": None if it.get("prompt") else it["description"],
                    "frame": str((GROUNDING / it["frame"]).relative_to(ROOT)),
                    "target_px": target_px,
                    "exclude_px": exclude_px,
                    "called_first": order[0],
                    "results": results,
                }
            )
            overlay(GROUNDING / it["frame"], target_px, exclude_px, results, out / f"overlay_{tag}.png")
            items[-1]["overlay"] = str((out / f"overlay_{tag}.png").relative_to(ROOT))

    def tally(who: str) -> dict:
        rs = [x["results"][who] for x in items]
        lat = sorted(r["latency_s"] for r in rs)
        costs = [r["cost_usd"] for r in rs]
        return {
            "hits": sum(1 for r in rs if r["hit"]),
            "attempts": len(rs),
            "median_latency_s": lat[len(lat) // 2] if lat else None,
            "total_cost_usd": None if None in costs else round(sum(costs), 6),
        }

    totals = {"vision_llm": tally("vision_llm"), "jev_box": tally("jev_box")}
    v, b = totals["vision_llm"], totals["jev_box"]
    summary = {
        "annotations": "grounding/annotations.v1.yaml",
        "models": {"vision_llm": s.baseline_model, "jev_box": cfg["models"]["jev"]},
        "repeats": repeats,
        "totals": totals,
        "summary_text": (
            f"Vision LLM hit {v['hits']}/{v['attempts']}, Jev Box hit {b['hits']}/{b['attempts']}. "
            f"Median latency {v['median_latency_s']} s vs {b['median_latency_s']} s. "
            f"Total cost ${v['total_cost_usd']} vs ${b['total_cost_usd']}."
        ),
        "note": "Offline: saved real frames, no device. Separate from journey results.",
        "cost_note": (
            "Repeated OpenAI calls on the same frame can hit its prompt cache, so later repeats cost less. "
            "Jev Box cost includes the companion visibility (Noul) question in the same request."
        ),
        "items": items,
    }
    (out / "results.json").write_text(json.dumps(summary, indent=2, default=str))
    return out


def overlay(frame: Path, target_px, exclude_px, results: dict, out: Path) -> None:
    img = Image.open(frame).convert("RGB")
    d = ImageDraw.Draw(img)
    x, y, w, h = target_px
    d.rectangle((x, y, x + w, y + h), outline=(60, 220, 60), width=8)
    for x, y, w, h in exclude_px:
        d.rectangle((x, y, x + w, y + h), outline=(240, 60, 60), width=8)
    b = results["jev_box"].get("box_px")
    if b:
        d.rectangle((b[0], b[1], b[0] + b[2], b[1] + b[3]), outline=(255, 105, 180), width=6)
    for who, col in (("vision_llm", (255, 200, 0)), ("jev_box", (255, 105, 180))):
        p = results[who].get("point_px")
        if p:
            d.ellipse((p[0] - 22, p[1] - 22, p[0] + 22, p[1] + 22), outline=col, width=8)
            d.line((p[0] - 34, p[1], p[0] + 34, p[1]), fill=col, width=5)
            d.line((p[0], p[1] - 34, p[0], p[1] + 34), fill=col, width=5)
    img.save(out)
