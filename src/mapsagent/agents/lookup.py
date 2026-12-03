"""Targeted visual lookup: one Box + one companion Noul on the current screenshot.

The target description is the catalog entry the step's `lookup` Choice selected (same request, no extra
call). Box has no "not found" answer, so the Noul decides whether to trust it.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..geometry import box_to_rect
from ..models.typesafe_io import JevClient
from ..observe.frames import prepare_for_model
from ..trace.schema import BoxSummary, ModelCall
from ..trace.store import RunStore


@dataclass
class LookupResult:
    summary: BoxSummary | None
    calls: list[ModelCall]
    infer_s: float
    error: str | None = None


def box_lookup(
    jev: JevClient,
    store: RunStore,
    png: bytes,
    window: tuple[float, float],
    target_key: str,
    description: str,
    name: str,
    min_visible: float,
    min_confidence: float,
    max_side: int = 1568,
) -> LookupResult:
    from typesafe_sdk import Box, Image, Noul

    sent, w, h = prepare_for_model(png, max_side)
    ref = store.save_sent_image(name, sent, w, h)
    questions = {
        "target": Box(instructions=f"{description} in `screen`"),
        "visible": Noul(instructions=f"Is {description} visible in `screen`?"),
    }
    resp, calls = jev.ask(
        purpose="jev_box",
        state={"screen": Image(sent)},
        state_for_log={"screen": {"image": ref.path, "sha256": ref.sha256, "size": [w, h]}},
        questions=questions,
        images=[ref],
    )
    infer_s = sum(c.latency_s for c in calls)
    if resp is None:
        return LookupResult(None, calls, infer_s, error=calls[-1].error if calls else "no call")
    box_ans = resp.answers["target"]
    visible = resp.answers["visible"].noul
    edges = box_ans.box.model_dump()
    rect = box_to_rect(edges, *window, confidence=box_ans.confidence)
    rect.label = target_key
    accepted = visible >= min_visible and (box_ans.confidence or 0.0) >= min_confidence
    return LookupResult(
        BoxSummary(
            target_key=target_key,
            target_description=description,
            box=edges,
            confidence=box_ans.confidence,
            visible_probability=visible,
            rect_pt=rect,
            accepted=accepted,
        ),
        calls,
        infer_s,
    )
