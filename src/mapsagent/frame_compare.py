"""B vs C on one saved decision frame: the outbound route on screen, immediately after "Show me the walk back."

The frame is the turn-1 terminal state (screenshot + accessibility XML) of a real run whose turn 1 the grader
passed. The candidate list is built ONCE from it and both models receive that exact object. Nothing is executed
on a device. Output goes to runs/frame-compare/<timestamp>/ (no meta.json, so it is not counted as a run).
"""

from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path

from PIL import Image, ImageDraw

from .agents.lookup import box_lookup
from .agents.loop import history_line
from .agents.prompts import LOOKUP_CATALOG
from .agents.structured import CandidateSet, JevChooser, OpenAIChooser, Pick, build_candidates
from .harness import load_journeys
from .metrics.report import call_cost
from .observe.ax_filter import filter_tree
from .replay.render import BASE_COLOR, TAP_COLOR, _font, annotate
from .settings import eval_config
from .trace.store import LoadedRun, RunStore

LABELS = {
    "structured_llm": "B · structured LLM",
    "jev_choice": "C · Jev Choice",
    "jev_choice_box": "C+box follow-up",
}


def load_frame(run_dir: Path) -> dict:
    run = LoadedRun(run_dir)
    t1 = run.turns[0]
    g1 = run.grade.turns[0] if run.grade else None
    if t1.status != "done" or g1 is None or g1.verdict != "pass":
        raise SystemExit(
            f"{run_dir.name}: turn 1 must be declared done and graded pass (got {t1.status}, {g1 and g1.verdict})"
        )
    journey = next(
        j for j in load_journeys("development") + load_journeys("held_out") if j["id"] == run.meta.journey_id
    )
    window = tuple(run.meta.device.get("window_pt") or (393, 852))
    history = [
        history_line(st.action, "screen_unchanged" not in st.flags)
        for st in run.steps
        if st.turn == 1 and st.action.kind not in {"finish", "stuck"}
    ]
    return {
        "run": run,
        "journey": journey,
        "window": window,
        "xml": (run_dir / t1.terminal_ax).read_text(),
        "png": (run_dir / t1.terminal_frame).read_bytes(),
        "history": history,
    }


def pick_record(cond: str, repeat: int, pick: Pick, cs: CandidateSet) -> dict:
    cand = cs.by_id(pick.choice) if pick.choice else None
    costs = [call_cost(c) for c in pick.calls]
    return {
        "condition": cond,
        "repeat": repeat,
        "choice": pick.choice,
        "description": cand.description if cand else None,
        "action": cand.action.label if cand else None,
        "probability": (pick.probabilities or {}).get(pick.choice) if pick.probabilities else None,
        "confidence": pick.confidence,
        "top3": sorted((pick.probabilities or {}).items(), key=lambda kv: -kv[1])[:3] if pick.probabilities else None,
        "latency_s": round(sum(c.latency_s for c in pick.calls), 3),
        "calls": len(pick.calls),
        "input_tokens": sum(c.input_tokens or 0 for c in pick.calls),
        "output_tokens": sum(c.output_tokens or 0 for c in pick.calls),
        "reasoning_tokens": sum(c.reasoning_tokens or 0 for c in pick.calls),
        "cost_usd": None if any(x is None for x in costs) else round(sum(costs), 6),
        "models_returned": sorted({c.model_returned for c in pick.calls if c.model_returned}),
        "error": pick.error,
        "call_ids": [c.call_id for c in pick.calls],
    }


def overlay(png: bytes, window, panels: list[tuple[str, dict, CandidateSet]], out: Path) -> None:
    """One image: per condition, the frame with the selected candidate drawn on it and a header."""
    img0 = Image.open(__import__("io").BytesIO(png))
    px_per_pt = img0.width / window[0]
    tiles = []
    for title, rec, cs in panels:
        cand = cs.by_id(rec["choice"]) if rec["choice"] else None
        rects = [cand.rect] if cand and cand.rect else []
        if rec.get("box_rect"):
            rects.append(rec["box_rect"])
        a = cand.action if cand else None
        tap = (a.x_pt, a.y_pt) if a and a.x_pt is not None and a.kind != "type_text" else None
        if rec.get("box_tap"):
            tap = rec["box_tap"]
        color = BASE_COLOR if title.startswith("B") else TAP_COLOR
        tiles.append(
            (title, rec, annotate(png, px_per_pt, rects, tap, color, caption=(a.label if a else "no pick")[:60]))
        )
    w, h = tiles[0][2].size
    head = int(h * 0.09)
    gap = 24
    canvas = Image.new("RGB", (len(tiles) * w + (len(tiles) - 1) * gap, h + head), (13, 17, 23))
    d = ImageDraw.Draw(canvas)
    f1, f2 = _font(int(w / 400 * 26)), _font(int(w / 400 * 15))
    for i, (title, rec, tile) in enumerate(tiles):
        x = i * (w + gap)
        canvas.paste(tile, (x, head))
        d.text((x + 10, 8), title, fill=(230, 237, 243), font=f1)
        p = f"p={rec['probability']:.2f}  " if rec.get("probability") is not None else ""
        cost = f"${rec['cost_usd']:.5f}" if rec.get("cost_usd") is not None else "cost unknown"
        d.text((x + 10, head * 0.55), f"{p}{rec['latency_s']:.2f}s  {cost}", fill=(201, 209, 217), font=f2)
    canvas.save(out)


def run_frame_compare(s, run_dir: Path, repeats: int, with_box: bool) -> Path:
    from .models.openai_io import OpenAIVision
    from .models.typesafe_io import JevClient

    cfg = eval_config()
    fr = load_frame(run_dir)
    obs = filter_tree(fr["xml"], fr["window"])
    turns = fr["journey"]["turns"]
    common = dict(history_window=cfg["jev"]["history_window"], max_spans=cfg["jev"]["max_spans"])
    cs = build_candidates(turns, 1, obs, fr["window"], fr["history"], [], **common)

    out = s.runs_dir / "frame-compare" / time.strftime("%Y%m%dT%H%M%S")
    store = RunStore(out)
    store.save_frame("frame", fr["png"])
    store.save_ax("frame", fr["xml"])
    store.save_json("obs", "observation", obs.to_json())
    store.save_json("obs", "candidates", cs.to_json())

    jev = JevClient(cfg["models"]["jev"], s.typesafe_api_key)
    choosers = {
        "structured_llm": OpenAIChooser(
            OpenAIVision(s.baseline_model or "", s.openai_api_key, s.baseline_reasoning_effort),
            cfg["limits"]["baseline_max_retries"],
        ),
        "jev_choice": JevChooser(jev),
    }
    records = []
    for r in range(repeats):
        order = list(choosers) if r % 2 == 0 else list(choosers)[::-1]
        for cond in order:
            pick = choosers[cond].choose(cs)
            for c in pick.calls:
                store.add_call(c)
            records.append(pick_record(cond, r + 1, pick, cs))

    box_records, cs_box = [], None
    if with_box:
        cs_box = build_candidates(turns, 1, obs, fr["window"], fr["history"], [], visual_lookup=True, **common)
        store.save_json("obs", "candidates_box_followup", cs_box.to_json())
        for r in range(repeats):
            pick = JevChooser(jev).choose(cs_box)
            for c in pick.calls:
                store.add_call(c)
            rec = pick_record("jev_choice_box", r + 1, pick, cs_box)
            cand = cs_box.by_id(pick.choice) if pick.choice else None
            if cand and cand.lookup:
                key = cand.lookup[0]
                res = box_lookup(
                    jev, store, fr["png"], fr["window"], key, LOOKUP_CATALOG[key], f"box_r{r + 1}",
                    cfg["jev"]["box_min_visible"], cfg["jev"]["box_min_confidence"], s.image_max_side,
                )  # fmt: skip
                for c in res.calls:
                    store.add_call(c)
                costs = [call_cost(c) for c in res.calls]
                rec["box"] = res.summary.model_dump(mode="json") if res.summary else {"error": res.error}
                rec["latency_s"] = round(rec["latency_s"] + res.infer_s, 3)
                rec["calls"] += len(res.calls)
                rec["input_tokens"] += sum(c.input_tokens or 0 for c in res.calls)
                if rec["cost_usd"] is not None and None not in costs:
                    rec["cost_usd"] = round(rec["cost_usd"] + sum(costs), 6)
                if res.summary:
                    rec["box_rect"] = res.summary.rect_pt
                    rec["box_tap"] = res.summary.rect_pt.center if res.summary.accepted else None
            box_records.append(rec)

    def modal(recs: list[dict]) -> dict:
        top = Counter(r["choice"] for r in recs).most_common(1)[0][0]
        return next(r for r in recs if r["choice"] == top)

    panels = [(LABELS[c], modal([r for r in records if r["condition"] == c]), cs) for c in choosers]
    if box_records and cs_box:
        panels.append((LABELS["jev_choice_box"], modal(box_records), cs_box))
    overlay(fr["png"], fr["window"], panels, out / "overlay.png")

    summary = {
        "source_run": str(run_dir),
        "journey": fr["journey"]["id"],
        "turn_prompt": turns[1],
        "history": fr["history"],
        "candidates": len(cs.candidates),
        "candidates_box_followup": len(cs_box.candidates) if cs_box else None,
        "records": records,
        "box_followup_records": [{k: v for k, v in r.items() if k not in {"box_rect", "box_tap"}} for r in box_records],
        "overlay": str(out / "overlay.png"),
        "note": "Selections are what each model returned on this exact input; nothing was executed on a device.",
    }
    (out / "results.json").write_text(json.dumps(summary, indent=2, default=str))
    return out
