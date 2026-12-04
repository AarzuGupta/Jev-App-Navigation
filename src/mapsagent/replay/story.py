"""Saved Ferry Building trips for the replay. Reads traces. Does not call a model."""

from __future__ import annotations

import json
import re
from pathlib import Path

from mapsagent.settings import ROOT

KIND_WORD = {
    "tap": "Tap",
    "type_text": "Type",
    "type": "Type",
    "done": "Done",
    "finish": "Done",
    "visual_lookup": "Look at the screen",
    "dismiss_keyboard": "Hide the keyboard",
    "scroll_up": "Scroll up",
    "scroll_down": "Scroll down",
    "stuck": "Stuck",
    "swipe": "Swipe",
}

_CLASSY = ("PlaceSummary", "RoutePlanning", "TableView", "TextField", "UIKeyboard", "Waypoint", "SearchBar")
_QUOTE = re.compile(r"'([^']+)'")


def run_dir(run_id: str) -> Path:
    return ROOT / "runs" / run_id


def _read_json(path: Path):
    return json.loads(path.read_text())


def _jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _first_plain(label: str) -> str | None:
    if "Coit Tower" in label:
        return None
    quoted = [q for q in _QUOTE.findall(label) if not any(bit in q for bit in _CLASSY)]
    if quoted:
        return quoted[0].split(",")[0].strip()
    cleaned = re.sub(r"\s*\([^)]*\)\s*$", "", label).strip().strip("'")
    if not cleaned or any(bit in cleaned for bit in _CLASSY) or "Coit Tower" in cleaned:
        return None
    return cleaned.split(",")[0].strip()


def control_name(label: str, choices: list[dict]) -> str:
    held = re.search(r"placeholder '([^']+)' value '([^']+)'", label)
    if held:
        return f"{held.group(1)}, {held.group(2)}"
    named = _first_plain(label)
    if named and not label.strip().startswith("tap ("):
        return named
    for choice in choices:
        if choice.get("question") != "target":
            continue
        beside = re.search(r"beside '([^']+)'", choice.get("choice_label") or "")
        if beside:
            plain = _first_plain(beside.group(1))
            if plain:
                return plain
    return named or "the control"


def headline(step: dict) -> str:
    action = step.get("action") or {}
    kind = action.get("kind") or ""
    label = action.get("label") or ""
    if kind == "finish":
        return "Done"
    if kind == "swipe":
        return "Swipe down" if action.get("direction") == "down" else "Swipe up"
    if kind == "type_text":
        return f"Type {action.get('text') or ''}".strip()
    if kind == "noop":
        return "Lookup did not find a control"
    if kind == "tap" and re.search(r"\(\d", label):
        reason = (step.get("reason") or "").rstrip(".")
        return reason or "Tap"
    if kind == "tap":
        return f"Tap {control_name(label, step.get('choices') or [])}"
    reason = (step.get("reason") or "").rstrip(".")
    return reason or label or kind


def follows_swipe(steps: list[dict], index: int) -> bool:
    if index <= 0:
        return False
    previous = steps[index - 1]
    return previous.get("action", {}).get("kind") == "swipe" and previous.get("turn") == steps[index].get("turn")


def action_category(*parts: str) -> str:
    """Map an action's own words to one stable category. Longer phrases win."""
    blob = " ".join(part for part in parts if part).lower().replace("_", " ")
    for name, keys in (
        ("long press", ("long press",)),
        ("double tap", ("double tap",)),
        ("scroll", ("scroll",)),
        ("drag", ("drag",)),
        ("swipe", ("swipe",)),
        ("type", ("type text", "type")),
        ("done", ("finish", "done")),
        ("stuck", ("stuck",)),
        ("tap", ("tap",)),
    ):
        if any(key in blob for key in keys):
            return name
    return "tap"


def short_option(question: str, option: str, label: str) -> str | None:
    if "Coit Tower" in f"{option} {label}":
        return None
    if question == "kind":
        return KIND_WORD.get(option, option.replace("_", " "))
    plain = _first_plain(label) or _first_plain(option)
    if plain is None:
        return None
    return plain[:52]


def questions_for(kind: str) -> tuple[str, ...]:
    if kind == "type_text":
        return ("kind", "text")
    if kind in {"tap", "noop"}:
        return ("kind", "target")
    return ("kind",)


def bar_groups(choices: list[dict], kind: str) -> list[dict]:
    has_action = any(choice.get("question") == "action" for choice in choices)
    wanted = {"action"} if has_action else set(questions_for(kind))
    groups = []
    for choice in choices:
        question = choice.get("question") or ""
        if question not in wanted:
            continue
        rows = []
        for alt in choice.get("top") or []:
            if alt.get("probability") is None:
                continue
            label = short_option(question, str(alt.get("option") or ""), str(alt.get("label") or ""))
            if not label:
                continue
            rows.append(
                {
                    "label": label,
                    "probability": float(alt["probability"]),
                    "picked": alt.get("option") == choice.get("choice"),
                    "category": action_category(
                        str(alt.get("option") or ""), str(alt.get("label") or ""), question
                    ),
                }
            )
        if rows:
            groups.append({"question": question, "rows": rows})
    return groups


def step_model_latency(step: dict, calls_by_id: dict[str, dict]) -> dict | None:
    """Model-call time for one step, taken only from recorded call latencies.

    The total includes a Box call when that call is in the trace. Missing calls are left out.
    """
    matched = []
    for call_id in step.get("call_ids") or []:
        call = calls_by_id.get(call_id)
        if not call or call.get("latency_s") is None:
            continue
        matched.append(call)
    if not matched:
        return None
    box_calls = [call for call in matched if call.get("purpose") == "jev_box"]
    total = sum(float(call["latency_s"]) for call in matched)
    box_s = sum(float(call["latency_s"]) for call in box_calls) if box_calls else None
    return {"latency_s": total, "box_s": box_s}


def step_frame_times(step: dict, calls_by_id: dict[str, dict]) -> dict[str, float | None]:
    """Time on the frame, and model time, using only numbers the trace recorded.

    On the frame is observe + model + act + settle when observe, act, or settle is present.
    Model time is timings.infer, or the recorded call latency when infer was not stored.
    A step with no wall-clock split leaves the frame time empty. post_observe is the next
    frame's observe, so it is not added again.
    """
    timings = step.get("timings") if isinstance(step.get("timings"), dict) else {}
    thinking = None
    if timings.get("infer") is not None:
        thinking = float(timings["infer"])
    else:
        model = step_model_latency(step, calls_by_id)
        if model is not None:
            thinking = float(model["latency_s"])
    wall = [key for key in ("observe", "act", "settle") if timings.get(key) is not None]
    frame_s = None
    if wall:
        frame_s = sum(float(timings[key]) for key in wall)
        if timings.get("infer") is not None:
            frame_s += float(timings["infer"])
        elif thinking is not None:
            frame_s += thinking
    return {"frame_s": frame_s, "thinking_s": thinking}


def _outcome(turn: dict, grade: dict | None) -> str:
    if turn.get("status") == "action_limit":
        return "Hit the action limit"
    if grade and grade.get("verdict") == "pass":
        return "Passed"
    if grade and grade.get("verdict") == "fail":
        return "Failed"
    if turn.get("status") == "done":
        return "Finished"
    return str(turn.get("status") or "")


def load_trip(run_id: str) -> dict | None:
    root = run_dir(run_id)
    if not (root / "steps.jsonl").exists():
        return None
    meta = _read_json(root / "meta.json")
    grades = {item["turn"]: item for item in _read_json(root / "grade.json").get("turns", [])}
    calls = {call["call_id"]: call for call in _jsonl(root / "calls.jsonl") if call.get("call_id")}
    steps = _jsonl(root / "steps.jsonl")
    frames = []
    for index, step in enumerate(steps):
        image = root / step["pre_frame"]
        if not image.exists():
            continue
        action = step.get("action") or {}
        box = step.get("box") if isinstance(step.get("box"), dict) else None
        rect = box.get("rect_pt") if box else None
        timing = step_model_latency(step, calls)
        clock = step_frame_times(step, calls)
        frames.append(
            {
                "turn": step["turn"],
                "index": step["index"],
                "image": image,
                "headline": headline(step),
                "note": "After the swipe" if follows_swipe(steps, index) else "",
                "kind": action.get("kind") or "",
                "category": action_category(action.get("kind") or "", action.get("label") or ""),
                "direction": action.get("direction"),
                "x_pt": action.get("x_pt"),
                "y_pt": action.get("y_pt"),
                "bars": bar_groups(step.get("choices") or [], action.get("kind") or ""),
                "box": box,
                "box_rect": (rect["x"], rect["y"], rect["w"], rect["h"]) if rect else None,
                "latency_s": None if timing is None else timing["latency_s"],
                "box_s": None if timing is None else timing["box_s"],
                "frame_s": clock["frame_s"],
                "thinking_s": clock["thinking_s"],
            }
        )
    turns = []
    for turn in _read_json(root / "turns.json"):
        number = turn["turn"]
        turns.append(
            {
                "turn": number,
                "instruction": turn.get("instruction") or "",
                "outcome": _outcome(turn, grades.get(number)),
                "frames": [frame for frame in frames if frame["turn"] == number],
            }
        )
    return {"run_id": run_id, "agent": meta.get("agent"), "model": _model_name(meta), "turns": turns}


def _model_name(meta: dict) -> str:
    models = meta.get("models") or {}
    for value in models.values():
        if value:
            return str(value)
    return ""


def column_line(agent: str | None) -> str:
    del agent
    return "Both were given the screenshot and the tree."


def latest_shared_run(agent: str) -> str | None:
    """Newest Ferry run whose logged observation says the screenshot and the candidate ids were sent."""
    root = ROOT / "runs"
    if not root.exists():
        return None
    found = []
    for path in sorted(root.glob(f"*-{agent}-dev-ferry-citylights")):
        obs = path / "obs"
        if not obs.is_dir():
            continue
        for item in obs.glob("*_candidates.json"):
            data = json.loads(item.read_text())
            if data.get("image_attached") and data.get("candidate_ids"):
                found.append(path.name)
                break
    return found[-1] if found else None
