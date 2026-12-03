"""One turn of either agent: observe -> decide -> act -> observe, with shared limits and logging."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from ..device.executor import Executor, Snapshot
from ..trace.schema import Action, BoxSummary, ChoiceSummary, Rect, Step, TurnResult
from ..trace.store import RunStore
from .common import Limits, StopTracker


@dataclass
class Decision:
    action: Action
    infer_s: float = 0.0
    rects: list[Rect] = field(default_factory=list)
    choices: list[ChoiceSummary] = field(default_factory=list)
    box: BoxSummary | None = None
    call_ids: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    reason: str | None = None
    observation_path: str | None = None
    model_input_path: str | None = None
    error: str | None = None  # infrastructure/model failure that ends the turn


@dataclass
class TurnContext:
    turns: list[str]
    turn_idx: int
    history: list[str]
    tracker: StopTracker
    name: str  # frame name prefix, e.g. "t1_s03"


class Agent(Protocol):
    name: str

    def decide(self, snap: Snapshot, ctx: TurnContext, store: RunStore) -> Decision: ...


def history_line(action: Action, changed: bool) -> str:
    return f"{action.label}{'' if changed else ' (screen did not change)'}"


def run_turn(
    agent: Agent,
    executor: Executor,
    store: RunStore,
    turns: list[str],
    turn_idx: int,
    history: list[str],
    limits: Limits,
    snap: Snapshot | None = None,
) -> tuple[TurnResult, Snapshot]:
    tracker = StopTracker(limits)
    turn_no = turn_idx + 1
    if snap is None:
        snap = executor.observe()
    status: str | None = None
    detail = None
    i = 0
    while status is None:
        status = tracker.check_budget()
        if status:
            break
        i += 1
        name = f"t{turn_no}_s{i:02d}"
        t_start = store.now()
        pre = store.save_frame(f"{name}_pre", snap.png)
        store.save_ax(f"{name}_pre", snap.xml)
        ctx = TurnContext(turns, turn_idx, history, tracker, name)
        dec = agent.decide(snap, ctx, store)
        timings = {"observe": round(snap.observe_s, 4), "infer": round(dec.infer_s, 4)}
        step = Step(
            run_id=store.root.name,
            agent=agent.name,  # type: ignore[arg-type]
            turn=turn_no,
            index=i,
            t_start=t_start,
            t_end=t_start,
            pre_frame=pre,
            observation=dec.observation_path,
            model_input=dec.model_input_path,
            signature=snap.obs.signature,
            action=dec.action,
            rects=dec.rects,
            choices=dec.choices,
            box=dec.box,
            call_ids=dec.call_ids,
            flags=dec.flags,
            reason=dec.reason,
        )
        if dec.error:
            status, detail = "error", dec.error
        elif dec.action.kind == "finish":
            status = "done"
        elif dec.action.kind == "stuck":
            status = "stuck"
        if status:
            step.t_end = store.now()
            step.timings = timings
            store.add_step(step)
            break
        before = snap.obs.signature
        timings.update({k: round(v, 4) for k, v in executor.execute(dec.action).items()})
        snap = executor.observe()
        timings["post_observe"] = round(snap.observe_s, 4)
        step.post_frame = store.save_frame(f"{name}_post", snap.png)
        store.save_ax(f"{name}_post", snap.xml)
        step.t_end = store.now()
        step.timings = timings
        changed = snap.obs.signature != before
        if not changed:
            step.flags.append("screen_unchanged")
        store.add_step(step)
        history.append(history_line(dec.action, changed))
        status = tracker.record(before, dec.action.label, snap.obs.signature)

    term_name = f"t{turn_no}_terminal"
    result = TurnResult(
        turn=turn_no,
        instruction=turns[turn_idx],
        status=status,  # type: ignore[arg-type]
        elapsed_s=round(tracker.elapsed(), 3),
        actions=tracker.actions,
        terminal_frame=store.save_frame(term_name, snap.png),
        terminal_ax=store.save_ax(term_name, snap.xml),
        detail=detail,
    )
    return result, snap
