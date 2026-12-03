"""One shared moment, two models. The inputs are the goal, the screenshot, and the filtered control list.

The accuracy judgment is applied after the responses come back. It is not part of either prompt.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from .metrics.report import call_cost
from .observe.ax_filter import filter_tree
from .observe.frames import prepare_for_model
from .settings import ROOT, eval_config
from .trace.store import RunStore

GOAL = "Change of plans. Show me the walk back."
FRAME = ROOT / "runs/20261203T024025-baseline-dev-ferry-citylights/frames/t2_s01_pre.png"
AX = ROOT / "runs/20261203T024025-baseline-dev-ferry-citylights/ax/t2_s01_pre.xml"
WAY_THERE_GOAL = "I'm at the Ferry Building in San Francisco. Show me walking directions to City Lights Bookstore."
WAY_THERE_FRAME = ROOT / "runs/20261203T024025-baseline-dev-ferry-citylights/frames/t1_s01_pre.png"
WAY_THERE_AX = ROOT / "runs/20261203T024025-baseline-dev-ferry-citylights/ax/t1_s01_pre.xml"
OUT_ROOT = ROOT / "walkthrough" / "results"

# Phrases written after this screen was seen. They must not appear in either request.
FORBIDDEN = ("drag handle", "three horizontal lines", "right end", "starting-point row")
# Right-hand glyph on each route row, in points. Used only to score a returned point. Not sent.
HANDLE_PT = ((330.0, 513.0, 47.0, 45.0), (330.0, 557.0, 47.0, 45.0))

KINDS = ("tap", "type", "scroll_up", "scroll_down", "done", "stuck")
KIND_CRITERIA = {
    "tap": "Tap one of the listed controls. Which control is chosen in the target question.",
    "type": (
        "Type into one of the listed text fields. The field and the words are chosen in the field and text questions."
    ),
    "scroll_up": "Scroll the screen upward.",
    "scroll_down": "Scroll the screen downward.",
    "done": "The screen already shows the user's goal.",
    "stuck": "None of these actions will make progress.",
}

VISION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "kind": {"type": "string", "enum": list(KINDS)},
        "target_id": {"type": ["string", "null"]},
        "point": {
            "anyOf": [
                {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {"x": {"type": "number"}, "y": {"type": "number"}},
                    "required": ["x", "y"],
                },
                {"type": "null"},
            ]
        },
        "text": {"type": ["string", "null"]},
        "reason": {"type": "string"},
        "goal_met": {"type": "boolean"},
    },
    "required": ["kind", "target_id", "point", "text", "reason", "goal_met"],
}


def _forbid(text: str) -> None:
    low = text.lower()
    found = [p for p in FORBIDDEN if p in low]
    if found:
        raise RuntimeError(f"request contains a hand-written phrase: {found}")


def _screen_words(obs, goal: str) -> dict[str, str]:
    words = []
    for phrase in ("City Lights Bookstore", "Ferry Building"):
        if phrase.lower() in goal.lower():
            words.append(phrase)
    for c in obs.controls:
        for raw in (c.label, c.value):
            text = " ".join(raw.split())
            if text and text not in words and len(text) <= 160:
                words.append(text)
    return {f"w{i}": word for i, word in enumerate(words, start=1)}


def judge_way_there(kind: str, control_text: str | None, text: str | None, point=None, k: float = 1.0) -> dict:
    """Whether this action moves toward walking directions. Called only after the model has answered."""
    del point, k
    label = (control_text or "").lower()
    typed = (text or "").lower()
    if kind == "type" and "city lights" in typed:
        return {"correct": True, "because": "This types City Lights, the place the user asked for."}
    if kind == "tap" and "city lights" in label:
        return {"correct": True, "because": "This taps the City Lights result."}
    if kind == "tap" and "walk" in {part.strip("'\"") for part in label.split()}:
        return {"correct": True, "because": "This taps Walk."}
    return {"correct": False, "because": "This does not type the place, tap the result, or tap Walk."}


def _on_handle(px: float, py: float, k: float) -> bool:
    return any(x * k <= px <= (x + w) * k and y * k <= py <= (y + h) * k for x, y, w, h in HANDLE_PT)


def _judge_way_back(kind, control_text, text, point, k):
    placeholder = None
    if control_text and "placeholder 'From'" in control_text:
        placeholder = "From"
    elif control_text and "placeholder 'To'" in control_text:
        placeholder = "To"
    return judge(kind, placeholder, text, point, k)


def judge(
    kind: str,
    field_placeholder: str | None,
    text: str | None,
    point: tuple[float, float] | None,
    k: float,
) -> dict:
    """Whether this action would reverse the route. Called only after the model has answered."""
    words = (text or "").lower()
    if kind in {"scroll_up", "scroll_down"} and point is not None and _on_handle(point[0], point[1], k):
        return {"correct": True, "because": "This drags the reorder glyph on a route row, which reverses the stops."}
    if kind == "type" and field_placeholder == "From" and "city lights" in words:
        return {
            "correct": True,
            "because": "This types City Lights into the start field, so the bookstore would become the start.",
        }
    if kind == "type" and field_placeholder == "To" and ("my location" in words or "ferry" in words):
        return {
            "correct": True,
            "because": "This types the current place into the destination field, which retypes the stops.",
        }
    return {"correct": False, "because": "This would not reverse the route."}


def _cost(calls) -> float | None:
    costs = [call_cost(c) for c in calls]
    return None if not costs or None in costs else round(sum(costs), 6)


def _choice_rows(ans, labels: dict[str, str]) -> dict:
    probs = sorted(ans.probabilities.items(), key=lambda kv: -kv[1])
    top = [{"option": key, "label": labels.get(key, key), "probability": value} for key, value in probs[:3]]
    return {
        "choice": ans.choice,
        "label": labels.get(ans.choice, ans.choice),
        "probability": ans.probabilities.get(ans.choice),
        "top": top,
    }


def run_way_there(s) -> Path:
    return run_walkthrough(
        s,
        goal=WAY_THERE_GOAL,
        frame=WAY_THERE_FRAME,
        ax=WAY_THERE_AX,
        frame_rel="runs/20261203T024025-baseline-dev-ferry-citylights/frames/t1_s01_pre.png",
        section="way_there",
        judge_fn=judge_way_there,
    )


def run_walkthrough(
    s,
    *,
    goal: str = GOAL,
    frame: Path = FRAME,
    ax: Path = AX,
    frame_rel: str = "runs/20261203T024025-baseline-dev-ferry-citylights/frames/t2_s01_pre.png",
    section: str = "way_back",
    judge_fn=None,
) -> Path:
    from typesafe_sdk import Choice, Noul
    from typesafe_sdk import Image as JevImage

    from .models.openai_io import OpenAIVision
    from .models.typesafe_io import JevClient

    if judge_fn is None:
        judge_fn = _judge_way_back
    if not frame.exists() or not ax.exists():
        raise RuntimeError("the frame or accessibility tree is missing")
    obs = filter_tree(ax.read_text())
    controls = [c.to_state() for c in obs.controls]
    words = _screen_words(obs, goal)
    _forbid(goal)
    _forbid(json.dumps(controls))
    _forbid(json.dumps(KIND_CRITERIA))
    _forbid(json.dumps(words))

    png = frame.read_bytes()
    sent, width, height = prepare_for_model(png, s.image_max_side)
    from PIL import Image

    scr_w, scr_h = Image.open(frame).size
    k = scr_w / obs.window[0]
    out = OUT_ROOT / time.strftime("%Y%m%dT%H%M%S")
    store = RunStore(out)
    cfg = eval_config()

    user = json.dumps({"goal": goal, "controls": controls}, indent=1)
    system = (
        f"The attached image is an iPhone screenshot, {width} by {height} pixels. "
        "The user message is the user's goal and the controls from the accessibility tree. "
        "Choose the next action. kind is tap, type, scroll_up, scroll_down, done, or stuck. "
        "target_id is the id of one listed control, or null. "
        "point is {x, y} in this image, or null. text is the words to type, or null. "
        "reason says why. goal_met is true only if the screen already shows the goal."
    )
    _forbid(system)
    _forbid(user)
    ref = store.save_sent_image("walkthrough", sent, width, height)
    vision = OpenAIVision(s.baseline_model or "", s.openai_api_key, s.baseline_reasoning_effort)
    raw, vcall = vision.ask_json("walkthrough", system, user, sent, ref, VISION_SCHEMA, "next_action")
    store.add_call(vcall)

    jev = JevClient(cfg["models"]["jev"], s.typesafe_api_key, max_attempts=1)
    target_labels = {c.id: c.describe() for c in obs.tappables}
    field_labels = {c.id: c.describe() for c in obs.fields}
    questions = {
        "kind": Choice(instructions="What is the next action for the user's goal?", criteria=KIND_CRITERIA),
        "target": Choice(
            instructions="If the next action is a tap, which listed control should be tapped?",
            criteria=target_labels,
        ),
        "field": Choice(
            instructions="If the next action is typing, which listed text field should receive it?",
            criteria=field_labels,
        ),
        "text": Choice(
            instructions="If the next action is typing, which of these words shown on the screen should be typed?",
            criteria=words,
        ),
        "goal_met": Noul(instructions="Does the screen already show the user's goal?"),
    }
    for q in questions.values():
        _forbid(getattr(q, "instructions", "") or "")
    state = {"goal": goal, "controls": controls, "screen": JevImage(sent)}
    state_log = {
        "goal": goal,
        "controls": controls,
        "screen": {"image": ref.path, "sha256": ref.sha256, "size": [width, height]},
    }
    resp, jcalls = jev.ask("walkthrough", state, questions, state_for_log=state_log, images=[ref])
    for call in jcalls:
        store.add_call(call)

    point = None
    if raw and raw.get("point"):
        point = (raw["point"]["x"] * scr_w / width, raw["point"]["y"] * scr_h / height)
    target_id = raw.get("target_id") if raw else None
    kind = raw.get("kind") if raw else None
    typed = raw.get("text") if raw else None
    field = obs.by_id(target_id) if target_id else None
    vision_row = {
        "model_returned": vcall.model_returned,
        "error": vcall.error,
        "latency_s": round(vcall.latency_s, 3),
        "cost_usd": _cost([vcall]),
        "input_tokens": vcall.input_tokens,
        "output_tokens": vcall.output_tokens,
        "action": {
            "kind": kind,
            "target_id": target_id,
            "text": typed,
            "reason": raw.get("reason") if raw else None,
            "goal_met": raw.get("goal_met") if raw else None,
            "label": _label(kind, field.short() if field else target_id, typed),
        },
        "point_px": list(point) if point else None,
        "rect_px": _rect_px(field, k) if field else None,
        "response": raw,
        "box": None,
        "judgment": judge_fn(kind or "", field.short() if field else None, typed, point, k),
    }

    jev_row: dict = {
        "model_returned": jcalls[-1].model_returned if jcalls else None,
        "error": None if resp is not None else (jcalls[-1].error if jcalls else "no call"),
        "latency_s": round(sum(c.latency_s for c in jcalls), 3),
        "cost_usd": _cost(jcalls),
        "input_tokens": sum(c.input_tokens or 0 for c in jcalls),
        "output_tokens": sum(c.output_tokens or 0 for c in jcalls),
        "choices": [],
    }
    if resp is not None:
        answers = resp.answers
        labels = {"kind": KIND_CRITERIA, "target": target_labels, "field": field_labels, "text": words}
        choices = []
        for qid in ("kind", "target", "field", "text"):
            if qid in answers and hasattr(answers[qid], "probabilities"):
                row = _choice_rows(answers[qid], labels[qid])
                row["question"] = qid
                choices.append(row)
        chosen_kind = answers["kind"].choice
        chosen_target = answers["target"].choice if "target" in answers else None
        chosen_field = answers["field"].choice if "field" in answers else None
        chosen_text_key = answers["text"].choice if "text" in answers else None
        use_id = chosen_target if chosen_kind == "tap" else chosen_field if chosen_kind == "type" else None
        ctrl = obs.by_id(use_id) if use_id else None
        typed_word = words.get(chosen_text_key or "", None)
        jev_row.update(
            {
                "action": {
                    "kind": chosen_kind,
                    "target_id": use_id,
                    "text": typed_word if chosen_kind == "type" else None,
                    "reason": None,
                    "goal_met": answers["goal_met"].noul,
                    "label": _label(
                        chosen_kind,
                        ctrl.short() if ctrl else use_id,
                        typed_word if chosen_kind == "type" else None,
                    ),
                },
                "point_px": None,
                "rect_px": _rect_px(ctrl, k) if ctrl else None,
                "choices": choices,
                "box": None,
                "judgment": judge_fn(
                    chosen_kind,
                    ctrl.short() if ctrl else None,
                    typed_word if chosen_kind == "type" else None,
                    None,
                    k,
                ),
            }
        )
    else:
        jev_row["action"] = None
        jev_row["judgment"] = {"correct": False, "because": "No action was returned."}

    summary = {
        "section": section,
        "goal": goal,
        "frame": frame_rel,
        "window_pt": list(obs.window),
        "models": {"vision": s.baseline_model, "jev": cfg["models"]["jev"]},
        "note": (
            "Same goal, same screenshot, same control list. The judgment was applied after the calls and was not sent."
        ),
        "vision": vision_row,
        "jev": jev_row,
    }
    (out / "results.json").write_text(json.dumps(summary, indent=2, default=str))
    return out


def _label(kind: str | None, target: str | None, text: str | None) -> str:
    if kind == "tap":
        return f"Tap {target}" if target else "Tap"
    if kind == "type":
        return f"Type {text!r} into {target}" if text or target else "Type"
    if kind == "scroll_up":
        return "Scroll up"
    if kind == "scroll_down":
        return "Scroll down"
    if kind == "done":
        return "Done"
    if kind == "stuck":
        return "Stuck"
    return "No action"


def _rect_px(ctrl, k: float) -> list[float] | None:
    if ctrl is None:
        return None
    x, y, w, h = ctrl.rect
    return [x * k, y * k, w * k, h * k]
