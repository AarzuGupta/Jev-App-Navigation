"""Grade a saved run, and export blinded bundles for anything the rules could not decide."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from ..trace.schema import FactResult, RunGrade, TurnGrade
from ..trace.store import LoadedRun
from .facts import GRADER_VERSION, expectation, grade_turn


def _unattempted(turn: int) -> TurnGrade:
    na = FactResult(verdict="fail", evidence="turn not attempted")
    return TurnGrade(
        turn=turn,
        origin=na,
        destination=na,
        walking=na,
        route_displayed=na,
        verdict="unattempted",
        agent_declared_done=False,
        false_finish=False,
    )


def grade_run(run_dir: Path, overrides: dict[int, str] | None = None) -> RunGrade:
    run = LoadedRun(run_dir)
    turns: list[TurnGrade] = []
    for tr in run.turns:
        if tr.status == "unattempted" or not tr.terminal_ax:
            turns.append(_unattempted(tr.turn))
            continue
        xml = (run_dir / tr.terminal_ax).read_text()
        g = grade_turn(xml, expectation(run.meta.journey_id, tr.turn), tr.turn, tr.status == "done")
        if overrides and tr.turn in overrides:  # blinded human review result
            g.verdict = overrides[tr.turn]  # type: ignore[assignment]
            g.false_finish = g.agent_declared_done and g.verdict == "fail"
        turns.append(g)
    verdicts = [t.verdict for t in turns]
    if verdicts and all(v == "pass" for v in verdicts) and len(verdicts) == 2:
        jv = "pass"
    elif any(v in {"fail", "unattempted"} for v in verdicts) or len(verdicts) < 2:
        jv = "fail"
    else:
        jv = "needs_review"
    grade = RunGrade(run_id=run.meta.run_id, grader_version=GRADER_VERSION, turns=turns, journey_verdict=jv)
    (run_dir / "grade.json").write_text(grade.model_dump_json(indent=2))
    return grade


def export_blinded(run_dir: Path, out: Path) -> list[Path]:
    """Copy terminal evidence for needs_review turns under an opaque name, without the agent identity."""
    run = LoadedRun(run_dir)
    if run.grade is None:
        return []
    made = []
    for g in run.grade.turns:
        if g.verdict != "needs_review":
            continue
        tr = next(t for t in run.turns if t.turn == g.turn)
        token = hashlib.sha1(f"{run.meta.run_id}/{g.turn}".encode()).hexdigest()[:10]
        d = out / token
        d.mkdir(parents=True, exist_ok=True)
        shutil.copy(run_dir / tr.terminal_frame, d / "terminal.png")
        shutil.copy(run_dir / tr.terminal_ax, d / "terminal.xml")
        (d / "question.json").write_text(
            json.dumps(
                {
                    "request": tr.instruction,
                    "facts": {
                        k: getattr(g, k).model_dump() for k in ("origin", "destination", "walking", "route_displayed")
                    },
                },
                indent=2,
            )
        )
        # The key lives beside (not inside) the bundle directory, so reviewers never see it.
        with out.with_name(out.name + "_key.jsonl").open("a") as f:
            f.write(json.dumps({"token": token, "run_dir": str(run_dir), "turn": g.turn}) + "\n")
        made.append(d)
    return made
