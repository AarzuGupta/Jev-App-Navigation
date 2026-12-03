"""Workflow A: send the unannotated screenshot every step; the vision model returns one action."""

from __future__ import annotations

import json

from ..device.executor import Snapshot
from ..geometry import image_px_to_pt
from ..models.openai_io import OpenAIVision
from ..observe.frames import prepare_for_model
from ..trace.schema import Action
from ..trace.store import RunStore
from . import prompts
from .common import conversation
from .loop import Decision, TurnContext


def validate(data: dict | None, w: int, h: int) -> str | None:
    if not isinstance(data, dict):
        return "no JSON object"
    a = data.get("action")
    if a == "tap" or a == "swipe":
        x, y = data.get("x"), data.get("y")
        if not (isinstance(x, int) and isinstance(y, int)):
            return f"{a} needs integer x, y"
        if not (0 <= x < w and 0 <= y < h):
            return f"({x},{y}) outside the {w}x{h} image"
    if a == "type" and not data.get("text"):
        return "type needs text"
    if a == "swipe" and data.get("direction") not in {"up", "down"}:
        return "swipe needs direction up|down"
    if a not in {"tap", "type", "swipe", "finish", "stuck"}:
        return f"unknown action {a!r}"
    return None


class BaselineAgent:
    name = "baseline"

    def __init__(self, vision: OpenAIVision, max_side: int = 1568, max_retries: int = 1, history_window: int = 8):
        self.vision = vision
        self.max_side = max_side
        self.max_retries = max_retries
        self.history_window = history_window

    def decide(self, snap: Snapshot, ctx: TurnContext, store: RunStore) -> Decision:
        sent, w, h = prepare_for_model(snap.png, self.max_side)
        ref = store.save_sent_image(f"{ctx.name}_baseline", sent, w, h)
        system = prompts.BASELINE_SYSTEM.format(width=w, height=h)
        user = json.dumps(
            {
                "conversation": conversation(ctx.turns, ctx.turn_idx),
                "latest_request": ctx.turns[ctx.turn_idx],
                "recent_actions": ctx.history[-self.history_window :],
            },
            indent=1,
        )
        model_input = store.save_json(
            "obs",
            f"{ctx.name}_baseline_input",
            {"system": system, "user_text": user, "image": ref.model_dump(), "schema": prompts.BASELINE_SCHEMA},
        )
        dec = Decision(action=Action(kind="noop", label="noop"), model_input_path=model_input)
        data, error = None, None
        for attempt in range(1, self.max_retries + 2):
            data, call = self.vision.ask_json(
                "baseline_step", system, user, sent, ref, prompts.BASELINE_SCHEMA, "phone_action", attempt=attempt
            )
            store.add_call(call)
            dec.call_ids.append(call.call_id)
            dec.infer_s += call.latency_s
            error = call.error or validate(data, w, h)
            if not error:
                break
            dec.flags.append(f"retry: {error}"[:160])
        if error:
            dec.error = f"baseline output invalid after retries: {error}"
            dec.action = Action(kind="stuck", label="invalid output")
            return dec

        assert data is not None
        dec.reason = data.get("reason")
        a = data["action"]
        win_w, win_h = snap.window
        if a in {"tap", "swipe"}:
            x_pt, y_pt = image_px_to_pt(data["x"], data["y"], w, h, win_w, win_h)
        else:
            x_pt = y_pt = None
        if a == "tap":
            dec.action = Action(kind="tap", x_pt=x_pt, y_pt=y_pt, label=f"tap ({x_pt:.0f}, {y_pt:.0f})pt")
        elif a == "type":
            dec.action = Action(kind="type_text", text=data["text"], label=f"type '{data['text']}'")
        elif a == "swipe":
            dec.action = Action(
                kind="swipe", x_pt=x_pt, y_pt=y_pt, direction=data["direction"], label=f"swipe {data['direction']}"
            )
        elif a == "finish":
            dec.action = Action(kind="finish", label="finish")
        else:
            dec.action = Action(kind="stuck", label="stuck")
        return dec
