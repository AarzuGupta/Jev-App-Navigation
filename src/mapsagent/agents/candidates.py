"""Build the per-step TypeSafe request: state + questions over currently executable actions only.

Inputs are the user's turns, the filtered observation, and the agent's own history. Expected endpoints and
route answers are not importable from here (tests/test_import_boundaries.py).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..observe.ax_filter import Control, Observation
from . import prompts
from .common import conversation
from .spans import extract_spans

# Maps names each route stop with this element name. The stop's accessibility label is the place.
WAYPOINT_CELL = "RoutePlanningWaypointCell"
_PRESS_KINDS = ("tap", "long_press", "double_tap")
_ROW_KINDS = ("drag_up", "drag_down", "swipe_left", "swipe_right")


def spoken_label(control: Control) -> str:
    """Words taken from the control itself: its accessibility label, else the value it shows."""
    access = (control.access_label or "").strip()
    if access:
        return access
    value = (control.value or "").strip()
    if value:
        return value
    return (control.label or "").strip() or control.role


def waypoint_rows(obs: Observation) -> list[Control]:
    return [c for c in obs.tappables if c.ax_name == WAYPOINT_CELL]


def uncovered_point(obs: Observation, control: Control) -> tuple[float, float]:
    """A point on `control` that is not inside a smaller nested tappable.

    A route row's text field covers the middle of the cell, so a drag of the row starts on the
    remaining part of the cell.
    """
    x, y, w, h = control.rect
    nested = []
    for other in obs.tappables:
        if other.id == control.id or other.rect[2] * other.rect[3] >= w * h:
            continue
        ox, oy, ow, oh = other.rect
        if x <= ox and y <= oy and ox + ow <= x + w and oy + oh <= y + h:
            nested.append(other.ax_rect())
    for fx in (0.92, 0.88, 0.08, 0.5, 0.25, 0.75):
        px, py = x + w * fx, y + h * 0.5
        if not any(rect.contains(px, py) for rect in nested):
            return (px, py)
    return obs.tap_point(control)


@dataclass
class StepQuestions:
    state: dict
    questions: dict
    kind_options: dict[str, str]
    target_options: dict[str, str] = field(default_factory=dict)
    field_options: dict[str, str] = field(default_factory=dict)
    text_options: dict[str, str] = field(default_factory=dict)
    text_values: dict[str, str] = field(default_factory=dict)
    lookup_options: dict[str, str] = field(default_factory=dict)
    row_options: dict[str, str] = field(default_factory=dict)

    def label_for(self, question: str, option: str) -> str:
        table = {
            "kind": self.kind_options,
            "target": self.target_options,
            "field": self.field_options,
            "text": self.text_options,
            "lookup": self.lookup_options,
            "lookup_action": prompts.LOOKUP_ACTIONS,
            "row": self.row_options,
        }[question]
        return table.get(option, option)


def build(
    turns: list[str],
    turn_idx: int,
    obs: Observation,
    history: list[str],
    tried: list[str],
    history_window: int = 8,
    max_spans: int = 120,
) -> StepQuestions:
    from typesafe_sdk import Choice, Noul

    convo = conversation(turns, turn_idx)
    spans = extract_spans([c["user"] for c in convo], limit=max_spans)
    tappables = obs.tappables
    fields = obs.fields

    kind = dict(prompts.JEV_KIND_CRITERIA)
    # Box is a later call. The Choice request does not offer the hand-written lookup catalog.
    kind.pop("visual_lookup", None)
    rows = waypoint_rows(obs)
    if not tappables:
        for key in _PRESS_KINDS:
            kind.pop(key, None)
    if not rows:
        for key in _ROW_KINDS:
            kind.pop(key, None)
    if not (fields and spans):
        kind.pop("type_text")
    if not obs.keyboard_visible:
        kind.pop("dismiss_keyboard")

    state = {
        "conversation": convo,
        "latest_request": turns[turn_idx],
        "screen": obs.to_state(),
        "previous_actions": history[-history_window:],
        "already_tried_on_this_screen": tried,
    }
    target_options = {c.id: c.describe() for c in tappables}
    field_options = {c.id: c.describe() for c in fields}
    text_options = {f"s{i}": f"'{p}' (said in turn {t})" for i, (p, t) in enumerate(spans, start=1)}
    text_values = {f"s{i}": p for i, (p, _t) in enumerate(spans, start=1)}
    row_options = {c.id: spoken_label(c) for c in rows}

    questions: dict = {"kind": Choice(instructions=prompts.JEV_KIND_INSTRUCTIONS, criteria=kind)}
    needs_target = any(key in kind for key in _PRESS_KINDS)
    if needs_target:
        questions["target"] = Choice(instructions=prompts.JEV_TARGET_INSTRUCTIONS, criteria=target_options)
    if "type_text" in kind:
        questions["field"] = Choice(instructions=prompts.JEV_FIELD_INSTRUCTIONS, criteria=field_options)
        questions["text"] = Choice(instructions=prompts.JEV_TEXT_INSTRUCTIONS, criteria=text_options)
    if row_options:
        questions["row"] = Choice(instructions=prompts.JEV_ROW_INSTRUCTIONS, criteria=row_options)
    questions["goal_met"] = Noul(instructions=prompts.JEV_GOAL_MET_INSTRUCTIONS)

    return StepQuestions(
        state=state,
        questions=questions,
        kind_options=kind,
        target_options=target_options if needs_target else {},
        field_options=field_options if "type_text" in kind else {},
        text_options=text_options if "type_text" in kind else {},
        text_values=text_values,
        lookup_options={},
        row_options=row_options if row_options else {},
    )
