"""Conditions B (structured LLM) and C (Jev Choice): one candidate list per state, one constrained pick.

`build_candidates` builds the observation's candidate list ONCE per state. B (the same OpenAI model and version
as A, text only, strict JSON enum over candidate ids) and C (a single Jev Choice over the same ids) receive the
same state, instructions, candidate ids, descriptions and order, including done and stuck. Each candidate's
device action is fixed when the list is built, so the shared executor does the same thing whichever model picks.

Visual lookup (Box) is off in the primary head-to-head. `visual_lookup=True` adds lookup candidates for the
separately labelled C+box follow-up.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Protocol

from ..device.executor import Snapshot
from ..models.openai_io import OpenAIVision
from ..models.typesafe_io import JevClient
from ..observe.ax_filter import Observation
from ..trace.schema import Action, Alternative, ChoiceSummary, ModelCall, Rect
from ..trace.store import RunStore
from . import prompts
from .common import conversation
from .lookup import box_lookup
from .loop import Decision, TurnContext
from .spans import extract_spans


@dataclass
class Candidate:
    id: str
    description: str
    action: Action
    rect: Rect | None = None
    lookup: tuple[str, str] | None = None  # (catalog key, tap|drag_up|drag_down), C+box only


@dataclass
class CandidateSet:
    state: dict
    instructions: str
    candidates: list[Candidate]

    def options(self) -> dict[str, str]:
        return {c.id: c.description for c in self.candidates}

    def by_id(self, cid: str) -> Candidate | None:
        return next((c for c in self.candidates if c.id == cid), None)

    def to_json(self) -> dict:
        return {
            "instructions": self.instructions,
            "state": self.state,
            "candidates": [
                {"id": c.id, "description": c.description, "action": c.action.model_dump(exclude_none=True)}
                for c in self.candidates
            ],
        }


def build_candidates(
    turns: list[str],
    turn_idx: int,
    obs: Observation,
    window: tuple[float, float],
    history: list[str],
    tried: list[str],
    history_window: int = 8,
    max_spans: int = 120,
    visual_lookup: bool = False,
) -> CandidateSet:
    convo = conversation(turns, turn_idx)
    spans = extract_spans([c["user"] for c in convo], limit=max_spans)
    win_w, win_h = window
    out: list[Candidate] = []

    def add(desc: str, action: Action, rect: Rect | None = None, lookup: tuple[str, str] | None = None) -> None:
        out.append(Candidate(f"a{len(out) + 1}", desc, action, rect, lookup))

    for c in obs.tappables:
        x, y = obs.tap_point(c)
        add(
            f"tap {c.describe()}",
            Action(kind="tap", x_pt=x, y_pt=y, target_id=c.id, label=f"tap {c.short()}"),
            c.ax_rect(),
        )
    for f in obs.fields:
        for phrase, t in spans:
            if f.value.strip().lower() == phrase.lower():
                continue
            x, y = f.center
            act = Action(
                kind="type_text", x_pt=x, y_pt=y, text=phrase, target_id=f.id, label=f"type '{phrase}' into {f.short()}"
            )
            add(f"type '{phrase}' (said in turn {t}) into {f.describe()}", act, f.ax_rect())
    for d in ("up", "down"):
        add(
            prompts.STRUCTURED_SCROLL[d],
            Action(
                kind="swipe", direction=d, x_pt=win_w / 2, y_pt=win_h * (0.7 if d == "up" else 0.4), label=f"scroll_{d}"
            ),
        )
    if obs.keyboard_visible:
        add(prompts.STRUCTURED_DISMISS, Action(kind="dismiss_keyboard", label="dismiss keyboard"))
    if visual_lookup:
        for key, desc in prompts.LOOKUP_CATALOG.items():
            hows = ["tap", "drag_up", "drag_down"] if key in prompts.DRAGGABLE_LOOKUPS else ["tap"]
            for how in hows:
                verb = {
                    "tap": "tap it",
                    "drag_up": "press and drag it upward",
                    "drag_down": "press and drag it downward",
                }[how]
                add(
                    f"look at the screen image for {desc} (not in the list), then {verb}",
                    Action(kind="noop", label=f"visual lookup: {how} {key}"),
                    lookup=(key, how),
                )
    add(prompts.STRUCTURED_DONE, Action(kind="finish", label="done"))
    add(prompts.STRUCTURED_STUCK, Action(kind="stuck", label="stuck"))

    state = {
        "conversation": convo,
        "latest_request": turns[turn_idx],
        "screen": obs.to_state(),
        "previous_actions": history[-history_window:],
        "already_tried_on_this_screen": tried,
    }
    return CandidateSet(state=state, instructions=prompts.STRUCTURED_INSTRUCTIONS, candidates=out)


# ---------------------------------------------------------------- choosers


@dataclass
class Pick:
    choice: str | None
    calls: list[ModelCall] = field(default_factory=list)
    probabilities: dict[str, float] | None = None  # only when the API returns them (Jev)
    confidence: float | None = None
    error: str | None = None


class Chooser(Protocol):
    def choose(self, cs: CandidateSet) -> Pick: ...


def candidate_schema(ids: list[str]) -> dict:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {"candidate": {"type": "string", "enum": ids}},
        "required": ["candidate"],
    }


def llm_user_text(cs: CandidateSet) -> str:
    return json.dumps(
        {"state": cs.state, "candidates": [{"id": c.id, "action": c.description} for c in cs.candidates]}, indent=1
    )


class OpenAIChooser:
    """Condition B: the same OpenAI model as A, text only; strict JSON schema whose only field is an enum of ids."""

    def __init__(self, llm: OpenAIVision, max_retries: int = 1):
        self.llm = llm
        self.max_retries = max_retries

    def choose(self, cs: CandidateSet) -> Pick:
        ids = [c.id for c in cs.candidates]
        schema = candidate_schema(ids)
        user = llm_user_text(cs)
        pick = Pick(choice=None)
        for attempt in range(1, self.max_retries + 2):
            data, call = self.llm.ask_json(
                "structured_step", cs.instructions, user, None, None, schema, "candidate_pick", attempt=attempt
            )
            pick.calls.append(call)
            cid = data.get("candidate") if isinstance(data, dict) else None
            pick.error = call.error or (None if cid in ids else f"candidate {cid!r} not in list")
            if not pick.error:
                pick.choice = cid
                break
        return pick


class JevChooser:
    """Condition C: one Jev Choice whose criteria are the candidate ids and descriptions, in the same order."""

    def __init__(self, jev: JevClient):
        self.jev = jev

    def choose(self, cs: CandidateSet) -> Pick:
        from typesafe_sdk import Choice

        q = {"action": Choice(instructions=cs.instructions, criteria=cs.options())}
        resp, calls = self.jev.ask("jev_choice_step", cs.state, q)
        if resp is None:
            return Pick(None, calls, error=calls[-1].error if calls else "no call")
        a = resp.answers["action"]
        return Pick(a.choice, calls, dict(a.probabilities), a.confidence)


# ---------------------------------------------------------------- agent


class StructuredAgent:
    def __init__(
        self,
        name: str,
        chooser: Chooser,
        cfg: dict,
        max_side: int = 1568,
        box_jev: JevClient | None = None,
    ):
        self.name = name
        self.chooser = chooser
        self.cfg = cfg
        self.max_side = max_side
        self.box_jev = box_jev  # set only for the C+box follow-up

    def candidates_for(self, snap: Snapshot, ctx: TurnContext) -> CandidateSet:
        return build_candidates(
            ctx.turns,
            ctx.turn_idx,
            snap.obs,
            snap.window,
            ctx.history,
            ctx.tracker.tried_on(snap.obs.signature),
            history_window=self.cfg["history_window"],
            max_spans=self.cfg["max_spans"],
            visual_lookup=self.box_jev is not None,
        )

    def decide(self, snap: Snapshot, ctx: TurnContext, store: RunStore) -> Decision:
        cs = self.candidates_for(snap, ctx)
        obs_path = store.save_json("obs", f"{ctx.name}_observation", snap.obs.to_json())
        input_path = store.save_json("obs", f"{ctx.name}_candidates", cs.to_json())
        dec = Decision(action=Action(kind="noop", label="noop"), observation_path=obs_path, model_input_path=input_path)
        pick = self.chooser.choose(cs)
        for c in pick.calls:
            store.add_call(c)
            dec.call_ids.append(c.call_id)
            dec.infer_s += c.latency_s
        cand = cs.by_id(pick.choice) if pick.choice else None
        if cand is None:
            dec.error = f"{self.name} pick failed: {pick.error}"
            dec.action = Action(kind="stuck", label="model error")
            return dec
        dec.choices.append(summarize_pick(pick, cs))
        if cand.lookup is None:
            dec.action = cand.action
            if cand.rect:
                dec.rects.append(cand.rect)
            return dec
        return self._lookup(cand, snap, ctx, store, dec)

    def _lookup(self, cand: Candidate, snap: Snapshot, ctx: TurnContext, store: RunStore, dec: Decision) -> Decision:
        assert self.box_jev is not None and cand.lookup is not None
        key, how = cand.lookup
        res = box_lookup(
            self.box_jev,
            store,
            snap.png,
            snap.window,
            key,
            prompts.LOOKUP_CATALOG[key],
            f"{ctx.name}_box",
            self.cfg["box_min_visible"],
            self.cfg["box_min_confidence"],
            self.max_side,
        )
        for c in res.calls:
            store.add_call(c)
            dec.call_ids.append(c.call_id)
        dec.infer_s += res.infer_s
        if res.summary is None:
            dec.error = f"jev_box failed: {res.error}"
            dec.action = Action(kind="stuck", label="box error")
            return dec
        dec.box = res.summary
        dec.rects.append(res.summary.rect_pt)
        if not res.summary.accepted:
            dec.flags.append("lookup_rejected")
            dec.action = Action(kind="noop", label=f"visual lookup: {key} not found")
            return dec
        x, y = res.summary.rect_pt.center
        if how == "tap":
            dec.action = Action(kind="tap", x_pt=x, y_pt=y, label=f"visual lookup: tap {key}")
        else:
            d = "up" if how == "drag_up" else "down"
            dec.action = Action(kind="swipe", direction=d, x_pt=x, y_pt=y, label=f"visual lookup: drag {key} {d}")
        return dec


def summarize_pick(pick: Pick, cs: CandidateSet, top_k: int = 3) -> ChoiceSummary:
    opts = cs.options()
    probs = sorted((pick.probabilities or {}).items(), key=lambda kv: -kv[1])
    return ChoiceSummary(
        question="action",
        choice=pick.choice or "",
        choice_label=opts.get(pick.choice or "", ""),
        probability=(pick.probabilities or {}).get(pick.choice or "") if pick.probabilities else None,
        confidence=pick.confidence,
        top=[Alternative(option=k, label=opts.get(k, k), probability=v) for k, v in probs[:top_k]],
    )
