"""Two-turn Jev journey with no accessibility tree.

Choice sees only the current goal and a fixed set of next steps. Box runs only when that choice is to
look at the screen, and the sentence it is given is the goal itself. An accepted box is a tap at its
centre. Anything else does not call Box. The 0.35 tap gate is not used.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .geometry import box_to_rect
from .metrics.report import call_cost
from .observe.frames import prepare_for_model
from .settings import ROOT, eval_config
from .trace.schema import Action, ImageRef

TURN_1 = "I'm at the Ferry Building in San Francisco. Show me walking directions to City Lights Bookstore."
GOAL = "Change of plans. Show me the walk back."
TURNS = [TURN_1, GOAL]
RESULTS = ROOT / "results" / "no_tree_journey.json"
STEP_CAP = 12
LOCATION = {"lat": 37.7955, "lon": -122.3937}

LOOK = "look at the screen for what the request needs"
OPTIONS = [LOOK, "scroll up", "scroll down", "done", "stuck"]
FORBIDDEN = ("drag handle", "three horizontal lines", "right end", "starting-point row")


def box_should_run(choice: str | None) -> bool:
    return choice == LOOK


def sent_texts(width: int, height: int) -> list[str]:
    """Every sentence these calls can send. Width and height are unused; the calls send no image size."""
    del width, height
    return [*TURNS, *OPTIONS]


def _forbid(texts: list[str]) -> None:
    blob = "\n".join(texts).lower()
    found = [phrase for phrase in FORBIDDEN if phrase in blob]
    if found:
        raise RuntimeError(f"prompt contains a hand-written handle phrase: {found}")


def _cost(call) -> float | None:
    cost = call_cost(call)
    return None if cost is None else cost


def _ref(data: bytes, width: int, height: int) -> ImageRef:
    return ImageRef(path="not-stored", sha256=hashlib.sha256(data).hexdigest(), width=width, height=height)


def _write(payload: dict) -> None:
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    costs = [step["cost_usd"] for turn in payload["turns"] for step in turn["steps"]]
    lats = [step["latency_s"] for turn in payload["turns"] for step in turn["steps"]]
    payload["model_latency_s"] = round(sum(lats), 3) if lats else 0.0
    payload["model_cost_usd"] = None if any(c is None for c in costs) else round(sum(costs), 6)
    RESULTS.write_text(json.dumps(payload, indent=2))


def _choice(jev, goal: str) -> tuple[str | None, dict, dict]:
    from typesafe_sdk import Choice

    _forbid([goal, *OPTIONS])
    resp, calls = jev.ask(
        purpose="notree_choice",
        state=goal,
        questions={"action": Choice(instructions=goal, criteria={option: None for option in OPTIONS})},
    )
    call = calls[-1]
    info = {
        "latency_s": call.latency_s,
        "cost_usd": _cost(call),
        "model_returned": call.model_returned,
        "error": call.error,
    }
    if resp is None:
        return None, {}, info
    answer = resp.answers["action"]
    probabilities = {str(key): float(value) for key, value in answer.probabilities.items()}
    return answer.choice, probabilities, info


def _box(jev, png: bytes, goal: str, window, max_side: int, min_visible: float, min_confidence: float) -> dict:
    from typesafe_sdk import Box, Noul
    from typesafe_sdk import Image as JevImage

    _forbid([goal])
    sent, width, height = prepare_for_model(png, max_side)
    resp, calls = jev.ask(
        purpose="notree_box",
        state={"screen": JevImage(sent)},
        state_for_log={"screen": {"size": [width, height]}},
        questions={"target": Box(instructions=goal), "visible": Noul(instructions=goal)},
        images=[_ref(sent, width, height)],
    )
    call = calls[-1]
    result = {
        "goal": goal,
        "accepted": False,
        "confidence": None,
        "visible_probability": None,
        "center_pt": None,
        "latency_s": call.latency_s,
        "cost_usd": _cost(call),
        "model_returned": call.model_returned,
        "error": call.error,
    }
    if resp is None:
        return result
    target = resp.answers["target"]
    visible = resp.answers["visible"].noul
    edges = target.box.model_dump()
    rect = box_to_rect(edges, *window, confidence=target.confidence)
    cx, cy = rect.center
    accepted = visible >= min_visible and (target.confidence or 0.0) >= min_confidence
    result.update(
        {
            "accepted": accepted,
            "confidence": target.confidence,
            "visible_probability": visible,
            "center_pt": [cx, cy],
            "box": edges,
        }
    )
    return result


def run_no_tree(settings) -> Path:
    """Reset Maps at the Ferry Building, then run both turns. Raises if the phone cannot be started."""
    from .device import simctl
    from .device.executor import Executor
    from .device.reset import reset_maps, start_evidence
    from .device.session import AppiumDevice
    from .harness import all_place_terms
    from .models.typesafe_io import JevClient

    _forbid(sent_texts(1, 1))
    udid = settings.simulator_udid
    if not udid:
        raise RuntimeError("SIMULATOR_UDID is not set")
    info = simctl.device_info(udid)
    if info is None:
        raise RuntimeError(f"simulator {udid} is not in simctl")
    if info.get("state") != "Booted":
        simctl.boot(udid)

    cfg = eval_config()
    jev = JevClient(cfg["models"]["jev"], settings.typesafe_api_key, timeout=60, max_attempts=1)
    device = None
    frames = ROOT / "runs" / "no-tree-journey"
    frames.mkdir(parents=True, exist_ok=True)
    payload: dict = {
        "accessibility_tree": False,
        "step_cap": STEP_CAP,
        "box_min_visible": cfg["jev"]["box_min_visible"],
        "box_min_confidence": cfg["jev"]["box_min_confidence"],
        "turns": [],
    }
    try:
        device = AppiumDevice(settings.appium_url, udid)
        opened = reset_maps(device, udid, LOCATION)
        evidence = start_evidence(opened["obs"], all_place_terms())
        payload["start_equivalent"] = evidence["equivalent"]
        if not evidence["equivalent"]:
            payload["error"] = f"start state not equivalent: {evidence}"
            _write(payload)
            raise RuntimeError(payload["error"])
        executor = Executor(device, cfg["device"]["settle_poll_s"], cfg["device"]["settle_max_s"])
        window = device.window_size()
        for turn_no, goal in enumerate(TURNS, start=1):
            turn = {"turn": turn_no, "goal": goal, "status": None, "steps": []}
            payload["turns"].append(turn)
            status = "step_limit"
            for step_no in range(1, STEP_CAP + 1):
                picked, probabilities, choice_info = _choice(jev, goal)
                step = {
                    "turn": turn_no,
                    "step": step_no,
                    "choice": picked,
                    "probabilities": probabilities,
                    "box_ran": False,
                    "box": None,
                    "action": None,
                    "latency_s": choice_info["latency_s"],
                    "cost_usd": choice_info["cost_usd"],
                    "error": choice_info["error"],
                }
                turn["steps"].append(step)
                if choice_info["error"] or picked is None:
                    status = "error"
                    _write(payload)
                    break
                if box_should_run(picked):
                    png = device.screenshot_png()
                    (frames / f"t{turn_no}_s{step_no:02d}.png").write_bytes(png)
                    box = _box(
                        jev,
                        png,
                        goal,
                        window,
                        settings.image_max_side,
                        cfg["jev"]["box_min_visible"],
                        cfg["jev"]["box_min_confidence"],
                    )
                    step["box_ran"] = True
                    step["box"] = box
                    step["latency_s"] = choice_info["latency_s"] + box["latency_s"]
                    if choice_info["cost_usd"] is None or box["cost_usd"] is None:
                        step["cost_usd"] = None
                    else:
                        step["cost_usd"] = choice_info["cost_usd"] + box["cost_usd"]
                    if box["accepted"] and box["center_pt"] is not None:
                        x_pt, y_pt = box["center_pt"]
                        executor.execute(Action(kind="tap", x_pt=x_pt, y_pt=y_pt, label="tap"))
                        step["action"] = "tap"
                    else:
                        step["action"] = "noop"
                elif picked == "scroll up":
                    executor.execute(Action(kind="swipe", direction="up", label="scroll up"))
                    step["action"] = "scroll up"
                elif picked == "scroll down":
                    executor.execute(Action(kind="swipe", direction="down", label="scroll down"))
                    step["action"] = "scroll down"
                elif picked == "done":
                    step["action"] = "done"
                    status = "done"
                    _write(payload)
                    break
                elif picked == "stuck":
                    step["action"] = "stuck"
                    status = "stuck"
                    _write(payload)
                    break
                else:
                    step["action"] = "unrecognized"
                    status = "error"
                    _write(payload)
                    break
                _write(payload)
                print(
                    f"t{turn_no} s{step_no} {picked} box={step['box_ran']} {step['action']}",
                    flush=True,
                )
            else:
                _write(payload)
            turn["status"] = status
            end = device.screenshot_png()
            (frames / f"t{turn_no}_end.png").write_bytes(end)
            _write(payload)
            if status == "error":
                break
    finally:
        if device is not None:
            device.quit()
    _write(payload)
    return RESULTS
