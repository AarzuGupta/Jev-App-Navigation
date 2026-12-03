"""Run one journey for one agent: reset -> start evidence -> turn 1 -> grade gate -> turn 2 -> terminal grade.

The harness may read grader config (for the turn-1 gate and recents check); the agents never do.
"""

from __future__ import annotations

import hashlib
import subprocess
import time
from pathlib import Path

import yaml

from .agents.common import Limits
from .agents.loop import Agent, run_turn
from .device import reset as reset_mod
from .device.executor import Executor
from .grader.facts import expectation, grade_turn
from .grader.review import grade_run
from .settings import ROOT, eval_config, file_sha256, load_yaml
from .trace.schema import RunMeta, TurnResult
from .trace.store import RunStore

FROZEN_FILES = [
    "config/eval.v2.yaml",
    "config/pricing.v1.yaml",
    "config/grader_rules.v1.yaml",
    "src/mapsagent/agents/prompts.py",
    "src/mapsagent/agents/candidates.py",
    "src/mapsagent/agents/spans.py",
    "src/mapsagent/agents/jev_agent.py",
    "src/mapsagent/agents/baseline.py",
    "src/mapsagent/agents/structured.py",
    "src/mapsagent/agents/lookup.py",
    "src/mapsagent/observe/ax_filter.py",
]


def config_hashes() -> dict[str, str]:
    return {f: file_sha256(ROOT / f)[:16] for f in FROZEN_FILES}


def git_sha() -> str | None:
    try:
        return (
            subprocess.run(
                ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True
            ).stdout.strip()
            or None
        )
    except Exception:
        return None


def load_journeys(split: str) -> list[dict]:
    cfg = eval_config()
    path = cfg["journeys"]["development" if split == "development" else "held_out"]
    return load_yaml(path)["journeys"]


def all_place_terms() -> list[str]:
    """Every alias of every place in every journey: used only to detect recents leaking into the start state."""
    terms = []
    for f in ("config/routes/dev.yaml", "config/routes/heldout.yaml"):
        for p in load_yaml(f)["places"].values():
            terms += p["aliases"]
    return terms


def limits_from_config() -> Limits:
    c = eval_config()
    return Limits(
        max_actions=c["limits"]["max_actions_per_turn"],
        max_seconds=c["limits"]["max_seconds_per_turn"],
        stall_unchanged=c["stopping"]["stall_unchanged_actions"],
        loop_repeats=c["stopping"]["loop_repeats"],
    )


def run_journey(
    agent: Agent,
    device,
    udid: str,
    journey: dict,
    runs_dir: Path,
    models: dict,
    eval_batch: str | None = None,
    order_in_pair: int | None = None,
    repeat: int | None = None,
    allow_dirty_start: bool = False,
    mode: str = "live",
) -> Path:
    run_id = f"{time.strftime('%Y%m%dT%H%M%S')}-{agent.name}-{journey['id']}"
    store = RunStore(runs_dir / run_id)
    cfg = eval_config()
    meta = RunMeta(
        run_id=run_id,
        agent=agent.name,
        journey_id=journey["id"],
        split=journey["split"],
        mode=mode,  # type: ignore[arg-type]
        started_at=time.time(),
        models=models,
        config_versions={
            "eval": cfg["version"],
            "pricing": load_yaml("config/pricing.v1.yaml")["version"],
            "grader_rules": load_yaml("config/grader_rules.v1.yaml")["version"],
        },
        config_hashes=config_hashes(),
        git_sha=git_sha(),
        eval_batch=eval_batch,
        order_in_pair=order_in_pair,
        repeat=repeat,
    )
    executor = Executor(device, cfg["device"]["settle_poll_s"], cfg["device"]["settle_max_s"])

    # ---- reset (outside the timed turns) ----
    try:
        r = reset_mod.reset_maps(device, udid, journey["sim_location"])
    except Exception as e:
        meta.infra_failures.append(f"reset: {e}")
        store.write_meta(meta)
        store.write_turns([])
        return store.root
    evidence = reset_mod.start_evidence(r["obs"], all_place_terms())
    evidence["frame"] = store.save_frame("start", r["png"])
    evidence["ax"] = store.save_ax("start", r["xml"])
    evidence["sim_location"] = journey["sim_location"]
    evidence["recents_cleared"] = r.get("recents_cleared", [])
    evidence["library_unpinned"] = r.get("library_unpinned", [])
    meta.start_evidence = evidence
    meta.device = device.info()
    store.write_meta(meta)
    if not evidence["equivalent"] and not allow_dirty_start:
        meta.infra_failures.append(f"start state not equivalent: {evidence}")
        store.write_meta(meta)
        store.write_turns([])
        return store.root

    limits = limits_from_config()
    turns_text = journey["turns"]
    history: list[str] = []
    results: list[TurnResult] = []
    snap = None
    for t_idx in range(len(turns_text)):
        if t_idx > 0:
            prev = results[-1]
            gate = (
                grade_turn(
                    (store.root / prev.terminal_ax).read_text(),
                    expectation(journey["id"], prev.turn),
                    prev.turn,
                    prev.status == "done",
                )
                if prev.terminal_ax
                else None
            )
            if gate is None or gate.verdict == "fail" or prev.status == "error":
                results.append(
                    TurnResult(
                        turn=t_idx + 1,
                        instruction=turns_text[t_idx],
                        status="unattempted",
                        elapsed_s=0.0,
                        actions=0,
                        detail="previous turn failed",
                    )
                )
                continue
        try:
            res, snap = run_turn(agent, executor, store, turns_text, t_idx, history, limits, snap)
        except Exception as e:
            meta.infra_failures.append(f"turn {t_idx + 1}: {type(e).__name__}: {e}")
            res = TurnResult(
                turn=t_idx + 1,
                instruction=turns_text[t_idx],
                status="error",
                elapsed_s=0.0,
                actions=0,
                detail=str(e)[:300],
            )
        results.append(res)
        store.write_turns(results)
        if res.status == "error":
            for k in range(t_idx + 1, len(turns_text)):
                results.append(
                    TurnResult(
                        turn=k + 1,
                        instruction=turns_text[k],
                        status="unattempted",
                        elapsed_s=0.0,
                        actions=0,
                        detail="previous turn errored",
                    )
                )
            break
    store.write_turns(results)
    store.write_meta(meta)
    grade_run(store.root)
    return store.root


def freeze(path: Path = ROOT / "config" / "FROZEN.yaml") -> dict:
    data = {"frozen_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "git_sha": git_sha(), "hashes": config_hashes()}
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    return data


def frozen_mismatches(path: Path = ROOT / "config" / "FROZEN.yaml") -> list[str] | None:
    """None if never frozen; otherwise the files whose hash changed since freezing."""
    if not path.exists():
        return None
    frozen = yaml.safe_load(path.read_text())["hashes"]
    now = config_hashes()
    return [f for f in FROZEN_FILES if frozen.get(f) != now.get(f)]


def short_hash(s: str) -> str:
    return hashlib.sha1(s.encode()).hexdigest()[:8]
