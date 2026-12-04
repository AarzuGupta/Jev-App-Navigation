"""Regenerate the results table from saved traces only. No model is called here."""

from __future__ import annotations

import json
import statistics
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..settings import pricing_config
from ..trace.schema import ModelCall
from ..trace.store import LoadedRun, find_runs

DEVICE_ACTIONS = {"tap", "long_press", "double_tap", "type_text", "swipe", "drag", "dismiss_keyboard"}
NO_SUCCESS = "undefined (0 successes)"
UNPRICED = "unknown (model not in pricing table)"
CONDITIONS = {
    "baseline": "A: screenshot LLM",
    "structured_llm": "B: structured LLM",
    "jev_choice": "C: Jev Choice",
    "jev_choice_box": "C+box follow-up",
    "jev": "Jev v1 (multi-question + Box)",
}


def price_for(model: str | None) -> dict | None:
    if not model:
        return None
    models = pricing_config()["models"]
    best = max((k for k in models if model.startswith(k)), key=len, default=None)
    return models[best] if best else None


def call_cost(c: ModelCall) -> float | None:
    p = price_for(c.model_returned or c.model_requested)
    if p is None:
        return None
    if c.input_tokens is None and c.output_tokens is None:
        return 0.0 if c.error else None  # failed before usage: nothing billed is reported
    inp, out = c.input_tokens or 0, c.output_tokens or 0
    cached = c.cached_input_tokens or 0
    cached_rate = p.get("cached_input") if p.get("cached_input") is not None else p["input"]
    return ((inp - cached) * p["input"] + cached * cached_rate + out * p["output"]) / 1e6


@dataclass
class RunRow:
    run_id: str
    agent: str
    journey: str
    split: str
    mode: str
    batch: str | None
    contract: str
    models_returned: list[str]
    turn_verdicts: list[str]
    turn_status: list[str]
    journey_verdict: str
    false_finishes: int
    declared_done: int
    elapsed_s: float
    model_calls: int
    images_sent: int
    device_actions: int
    visual_lookups: int
    infra_failures: int
    refused_start: bool
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    cost_known_fraction: float
    calls_by_purpose: dict[str, int] = field(default_factory=dict)


def summarize_run(run_dir: Path) -> RunRow:
    run = LoadedRun(run_dir)
    costs = [call_cost(c) for c in run.calls]
    known = [c for c in costs if c is not None]
    by_purpose: dict[str, int] = {}
    for c in run.calls:
        by_purpose[c.purpose] = by_purpose.get(c.purpose, 0) + 1
    g = run.grade
    return RunRow(
        run_id=run.meta.run_id,
        agent=run.meta.agent,
        journey=run.meta.journey_id,
        split=run.meta.split,
        mode=run.meta.mode,
        batch=run.meta.eval_batch,
        contract=run.meta.config_versions.get("eval", "?"),
        models_returned=sorted({c.model_returned for c in run.calls if c.model_returned}),
        turn_verdicts=[t.verdict for t in g.turns] if g else ["ungraded"] * len(run.turns),
        turn_status=[t.status for t in run.turns],
        journey_verdict=g.journey_verdict if g else "ungraded",
        false_finishes=sum(t.false_finish for t in g.turns) if g else 0,
        declared_done=sum(t.status == "done" for t in run.turns),
        elapsed_s=round(sum(t.elapsed_s for t in run.turns), 2),
        model_calls=len(run.calls),
        images_sent=sum(len(c.images_sent) for c in run.calls),
        device_actions=sum(s.action.kind in DEVICE_ACTIONS for s in run.steps),
        visual_lookups=sum(c.purpose == "jev_box" and c.attempt == 1 for c in run.calls),
        infra_failures=len(run.meta.infra_failures) + sum(t.status == "error" for t in run.turns),
        refused_start=any(f.startswith("start state not equivalent") for f in run.meta.infra_failures),
        input_tokens=sum(c.input_tokens or 0 for c in run.calls),
        output_tokens=sum(c.output_tokens or 0 for c in run.calls),
        cost_usd=round(sum(known), 6) if len(known) == len(costs) else None,
        cost_known_fraction=(len(known) / len(costs)) if costs else 1.0,
        calls_by_purpose=by_purpose,
    )


def frac(n: int, d: int) -> str:
    return f"{n}/{d}" if d else "0/0"


def aggregate(rows: list[RunRow]) -> dict:
    out = {}
    for agent in sorted({r.agent for r in rows}):
        refused = sum(r.refused_start for r in rows if r.agent == agent)
        rs = [r for r in rows if r.agent == agent and not r.refused_start]  # the agent never ran
        n = len(rs)
        succ = [r for r in rs if r.journey_verdict == "pass"]
        t1_att = sum(1 for r in rs if len(r.turn_verdicts) > 0 and r.turn_verdicts[0] != "unattempted")
        t1_ok = sum(1 for r in rs if len(r.turn_verdicts) > 0 and r.turn_verdicts[0] == "pass")
        t2_att = sum(1 for r in rs if len(r.turn_verdicts) > 1 and r.turn_verdicts[1] != "unattempted")
        t2_ok = sum(1 for r in rs if len(r.turn_verdicts) > 1 and r.turn_verdicts[1] == "pass")
        costs = [r.cost_usd for r in rs]
        all_known = all(c is not None for c in costs)
        total_cost = sum(costs) if all_known and costs else None
        out[agent] = {
            "condition": CONDITIONS.get(agent, agent),
            "contract": sorted({r.contract for r in rows if r.agent == agent}),
            "models": sorted({m for r in rs for m in r.models_returned}),
            "journeys": frac(len(succ), n),
            "turn1": frac(t1_ok, t1_att),
            "turn2": frac(t2_ok, t2_att),
            "needs_review_turns": sum(v == "needs_review" for r in rs for v in r.turn_verdicts),
            "false_finishes": frac(sum(r.false_finishes for r in rs), sum(r.declared_done for r in rs)),
            "median_elapsed_success_s": (
                round(statistics.median([r.elapsed_s for r in succ]), 1) if succ else NO_SUCCESS
            ),
            "total_elapsed_all_s": round(sum(r.elapsed_s for r in rs), 1),
            "mean_cost_per_attempt_usd": (UNPRICED if total_cost is None else round(total_cost / n, 5) if n else None),
            "spend_per_success_usd": (
                UNPRICED if total_cost is None else round(total_cost / len(succ), 5) if succ else NO_SUCCESS
            ),
            "total_spend_usd": UNPRICED if total_cost is None else round(total_cost, 5),
            "model_calls": sum(r.model_calls for r in rs),
            "images_sent": sum(r.images_sent for r in rs),
            "device_actions": sum(r.device_actions for r in rs),
            "visual_lookups": sum(r.visual_lookups for r in rs),
            "infra_failures": sum(r.infra_failures for r in rs),
            "refused_starts_excluded": refused,
            "input_tokens": sum(r.input_tokens for r in rs),
            "output_tokens": sum(r.output_tokens for r in rs),
        }
    return out


def fmt(v) -> str:
    if v is None:
        return "undefined/unknown"
    if isinstance(v, float):
        return f"{v:g}"
    if isinstance(v, list):
        return ", ".join(v) or "-"
    return str(v)


def render_markdown(rows: list[RunRow], agg: dict, title: str) -> str:
    pricing = pricing_config()
    modes = sorted({r.mode for r in rows})
    lines = [
        f"# {title}",
        "",
        f"Runs: {len(rows)}; modes: {', '.join(modes) or '-'}; pricing: "
        f"{pricing['version']} (retrieved {pricing['retrieved']}). Costs are estimates from reported usage.",
        "",
        "`spend_per_success_usd` = total spend of all started attempts (failed ones included) / verified "
        "successes. Refused starts (the agent never ran) are excluded from every rate and counted separately.",
        "",
    ]
    if "fixture" in modes:
        lines += ["> **FIXTURE DATA INCLUDED: not measured runs.**", ""]
    if not rows:
        return "\n".join([*lines, "No runs found for this split. Nothing has been measured yet.", ""])
    agents = list(agg)
    keys = [
        "condition",
        "contract",
        "models",
        "journeys",
        "turn1",
        "turn2",
        "needs_review_turns",
        "false_finishes",
        "median_elapsed_success_s",
        "total_elapsed_all_s",
        "mean_cost_per_attempt_usd",
        "spend_per_success_usd",
        "total_spend_usd",
        "model_calls",
        "images_sent",
        "device_actions",
        "visual_lookups",
        "infra_failures",
        "refused_starts_excluded",
        "input_tokens",
        "output_tokens",
    ]
    lines.append("| metric | " + " | ".join(agents) + " |")
    lines.append("|---|" + "---|" * len(agents))
    for k in keys:
        lines.append(f"| {k} | " + " | ".join(fmt(agg[a][k]) for a in agents) + " |")
    lines += [
        "",
        "## Runs",
        "",
        "| run | agent | contract | journey | mode | turns (status → verdict) | s | calls | imgs | actions "
        "| lookups | cost |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        tv = "; ".join(f"{s}→{v}" for s, v in zip(r.turn_status, r.turn_verdicts, strict=False))
        lines.append(
            f"| {r.run_id} | {r.agent} | {r.contract} | {r.journey} | {r.mode} | {tv or 'refused start'} | "
            f"{r.elapsed_s} | {r.model_calls} | {r.images_sent} | {r.device_actions} | {r.visual_lookups} | "
            f"{fmt(r.cost_usd)} |"
        )
    return "\n".join(lines) + "\n"


def build_report(paths: list[Path], out_dir: Path, split: str | None, include_fixtures: bool) -> dict:
    run_dirs = [d for p in paths for d in ([p] if (p / "meta.json").exists() else find_runs(p))]
    rows = [summarize_run(d) for d in run_dirs]
    if not include_fixtures:
        rows = [r for r in rows if r.mode != "fixture"]
    if split:
        rows = [r for r in rows if r.split == split]
    agg = aggregate(rows)
    out_dir.mkdir(parents=True, exist_ok=True)
    title = f"Results ({split or 'all splits'})"
    (out_dir / "results.md").write_text(render_markdown(rows, agg, title))
    (out_dir / "results.json").write_text(json.dumps({"aggregate": agg, "runs": [asdict(r) for r in rows]}, indent=2))
    return {"aggregate": agg, "rows": rows}
