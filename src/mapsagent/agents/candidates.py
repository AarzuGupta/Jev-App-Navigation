"""Build the per-step TypeSafe request: state + questions over currently executable actions only.

Inputs are the user's turns, the filtered observation, and the agent's own history. Expected endpoints and
route answers are not importable from here (tests/test_import_boundaries.py).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..observe.ax_filter import Observation
from . import prompts
from .common import conversation
from .spans import extract_spans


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

    def label_for(self, question: str, option: str) -> str:
        table = {
            "kind": self.kind_options,
            "target": self.target_options,
            "field": self.field_options,
            "text": self.text_options,
            "lookup": self.lookup_options,
            "lookup_action": prompts.LOOKUP_ACTIONS,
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
    if not tappables:
        kind.pop("tap")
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
    lookup_options = dict(prompts.LOOKUP_CATALOG)

    questions: dict = {"kind": Choice(instructions=prompts.JEV_KIND_INSTRUCTIONS, criteria=kind)}
    if "tap" in kind:
        questions["target"] = Choice(instructions=prompts.JEV_TARGET_INSTRUCTIONS, criteria=target_options)
    if "type_text" in kind:
        questions["field"] = Choice(instructions=prompts.JEV_FIELD_INSTRUCTIONS, criteria=field_options)
        questions["text"] = Choice(instructions=prompts.JEV_TEXT_INSTRUCTIONS, criteria=text_options)
    questions["lookup"] = Choice(instructions=prompts.JEV_LOOKUP_INSTRUCTIONS, criteria=lookup_options)
    questions["lookup_action"] = Choice(
        instructions=prompts.JEV_LOOKUP_ACTION_INSTRUCTIONS, criteria=dict(prompts.LOOKUP_ACTIONS)
    )
    questions["goal_met"] = Noul(instructions=prompts.JEV_GOAL_MET_INSTRUCTIONS)

    return StepQuestions(
        state=state,
        questions=questions,
        kind_options=kind,
        target_options=target_options if "tap" in kind else {},
        field_options=field_options if "type_text" in kind else {},
        text_options=text_options if "type_text" in kind else {},
        text_values=text_values,
        lookup_options=lookup_options,
    )
