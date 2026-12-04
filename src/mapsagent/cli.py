"""mapsagent command line. Paid calls happen only in: doctor --api, slice, run, eval, notree."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from .settings import ROOT, eval_config, load_settings


def cmd_doctor(a) -> int:
    from .doctor import Doctor, print_checks

    s = load_settings()
    results = Doctor(s).run_local(s.runs_dir / "doctor")
    code = print_checks(results)
    if a.api:
        from .slice import run_smoke

        print("\n--- API smoke test (paid: one OpenAI call, one Jev Choice, one Jev Box) ---")
        code = max(code, run_smoke(s, Path(a.image) if a.image else None))
    return code


def cmd_prepare(a) -> int:
    """One-time simulator preparation before timed runs (not part of any agent run)."""
    from .device import simctl

    s = load_settings()
    udid = s.simulator_udid
    if not udid:
        print("SIMULATOR_UDID is not set")
        return 1
    simctl.boot(udid)
    simctl.grant_location(udid)
    simctl.status_bar_override(udid)
    simctl.set_appearance(udid, "light")
    from .harness import load_journeys

    loc = load_journeys("development")[0]["sim_location"]
    simctl.set_location(udid, loc["lat"], loc["lon"])
    simctl.launch(udid)
    print(
        "Booted, location granted and set, status bar fixed, Maps launched.\n"
        "Now, by hand in the Simulator: dismiss any Maps welcome/onboarding sheets, confirm the language is "
        "English (US), and clear Recents (see README). Then run `mapsagent doctor`."
    )
    return 0


def cmd_slice(a) -> int:
    from .slice import run_slice

    return run_slice(load_settings(), Path(a.frames) if a.frames else None, not a.no_tap)


def _make_agent(name: str, s):
    cfg = eval_config()
    if name == "baseline":
        from .agents.baseline import BaselineAgent
        from .models.openai_io import OpenAIVision

        vision = OpenAIVision(s.baseline_model or "", s.openai_api_key, s.baseline_reasoning_effort)
        return BaselineAgent(
            vision, s.image_max_side, cfg["limits"]["baseline_max_retries"], cfg["jev"]["history_window"]
        ), {"baseline": s.baseline_model}
    from .models.typesafe_io import JevClient

    if name == "structured_llm":
        from .agents.structured import OpenAIChooser, StructuredAgent
        from .models.openai_io import OpenAIVision

        llm = OpenAIVision(s.baseline_model or "", s.openai_api_key, s.baseline_reasoning_effort)
        chooser = OpenAIChooser(llm, cfg["limits"]["baseline_max_retries"])
        return StructuredAgent(name, chooser, cfg["jev"], s.image_max_side), {"structured_llm": s.baseline_model}
    if name in {"jev_choice", "jev_choice_box"}:
        from .agents.structured import JevChooser, StructuredAgent

        jev = JevClient(cfg["models"]["jev"], s.typesafe_api_key)
        box = jev if name == "jev_choice_box" else None
        return StructuredAgent(name, JevChooser(jev), cfg["jev"], s.image_max_side, box), {name: cfg["models"]["jev"]}
    from .agents.jev_agent import JevAgent

    jev = JevClient(cfg["models"]["jev"], s.typesafe_api_key)
    return JevAgent(jev, cfg["jev"], s.image_max_side), {"jev": cfg["models"]["jev"]}


AGENTS = ["baseline", "structured_llm", "jev_choice", "jev_choice_box", "jev"]


def cmd_run(a) -> int:
    from .device.session import AppiumDevice
    from .harness import load_journeys, run_journey

    s = load_settings()
    journeys = {j["id"]: j for j in load_journeys("development") + load_journeys("held_out")}
    journey = journeys[a.journey]
    agent, models = _make_agent(a.agent, s)
    device = AppiumDevice(s.appium_url, s.simulator_udid)
    try:
        out = run_journey(
            agent, device, s.simulator_udid, journey, s.runs_dir, models, allow_dirty_start=a.allow_dirty_start
        )
    finally:
        device.quit()
    print(f"run -> {out}")
    return 0


def cmd_eval(a) -> int:
    from .device.session import AppiumDevice
    from .harness import frozen_mismatches, load_journeys, run_journey

    mism = frozen_mismatches()
    if mism is None and not a.allow_unfrozen:
        print("Evaluation contract is not frozen. Finish the development route, then `mapsagent freeze`.")
        return 2
    if mism and not a.allow_unfrozen:
        print(f"Frozen files changed since freezing: {mism}")
        return 2
    s = load_settings()
    cfg = eval_config()
    batch = f"eval-{time.strftime('%Y%m%dT%H%M%S')}"
    out_dir = s.runs_dir / batch
    conds = a.agents or cfg["conditions"]
    plan = []
    for p_i, j in enumerate(load_journeys("held_out")):
        if a.only and j["id"] not in a.only:
            continue
        for r in range(cfg["journeys"]["repeats"]):
            k = (p_i + r) % len(conds)  # rotate which condition goes first per (pair, repeat)
            order = conds[k:] + conds[:k]
            plan += [(j, r, pos, name) for pos, name in enumerate(order)]
    for j, r, pos, name in plan:
        print(f"{j['id']} repeat {r + 1}: {name} (position {pos + 1})")
    if a.dry_run:
        return 0
    agents = {n: _make_agent(n, s) for n in conds}
    device = AppiumDevice(s.appium_url, s.simulator_udid)
    try:
        for j, r, pos, name in plan:
            agent, models = agents[name]
            out = run_journey(
                agent,
                device,
                s.simulator_udid,
                j,
                out_dir,
                models,
                eval_batch=batch,
                order_in_pair=pos,
                repeat=r,
                allow_dirty_start=a.allow_dirty_start,
            )
            print(f"  -> {out}")
    finally:
        device.quit()
    from .metrics.report import build_report

    build_report([out_dir], out_dir, "held_out", include_fixtures=False)
    print(f"results -> {out_dir / 'results.md'}")
    return 0


def cmd_frame_compare(a) -> int:
    import json

    from .frame_compare import run_frame_compare

    out = run_frame_compare(load_settings(), Path(a.run), a.repeats, a.with_box)
    res = json.loads((out / "results.json").read_text())
    for r in res["records"] + res["box_followup_records"]:
        p = f"p={r['probability']:.2f}" if r["probability"] is not None else "p=n/a"
        print(f"{r['condition']:15s} r{r['repeat']} {r['choice']} {p} {r['latency_s']}s ${r['cost_usd']} {r['action']}")
    print(f"frame-compare -> {out}")
    return 0


def cmd_notree(a) -> int:
    from .notree import run_no_tree

    out = run_no_tree(load_settings())
    print(out.read_text())
    print(f"notree -> {out}")
    return 0


def cmd_grounding(a) -> int:
    import json

    from .grounding import run_grounding

    out = run_grounding(load_settings(), a.repeats)
    print(json.loads((out / "results.json").read_text())["summary_text"])
    print(f"grounding -> {out}")
    return 0


def cmd_grade(a) -> int:
    from .grader.review import export_blinded, grade_run

    for p in a.runs:
        g = grade_run(Path(p))
        print(p, g.journey_verdict, [t.verdict for t in g.turns])
        if a.export_review:
            export_blinded(Path(p), Path(a.export_review))
    return 0


def cmd_metrics(a) -> int:
    from .metrics.report import build_report

    s = load_settings()
    paths = [Path(p) for p in a.paths] or [s.runs_dir]
    out = Path(a.out) if a.out else ROOT / "results"
    rep = build_report(paths, out, a.split, a.include_fixtures)
    print((out / "results.md").read_text())
    return 0 if rep["rows"] else 1


def cmd_freeze(a) -> int:
    from .harness import freeze

    print(freeze())
    return 0


def cmd_fixture(a) -> int:
    from .fixtures import make_fixture_runs

    s = load_settings()
    for p in make_fixture_runs(s.runs_dir / "fixtures"):
        print(f"FIXTURE run -> {p}")
    return 0


def cmd_check_secrets(a) -> int:
    from .trace.redact import find_secrets

    s = load_settings()
    hits = [h for d in (s.runs_dir, ROOT / "results") if d.exists() for h in find_secrets(d)]
    print("no secrets found in traces" if not hits else f"SECRETS FOUND in: {hits}")
    return 1 if hits else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="mapsagent")
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("doctor", help="free local checks; --api adds 3 small paid calls")
    d.add_argument("--api", action="store_true")
    d.add_argument("--image", help="saved screenshot for the API smoke test (a .xml beside it is used too)")
    d.set_defaults(fn=cmd_doctor)

    sub.add_parser("prepare", help="one-time simulator prep").set_defaults(fn=cmd_prepare)

    sl = sub.add_parser("slice", help="M1 one-screen vertical slice (paid: 3 calls)")
    sl.add_argument("--frames", help="offline: dir with screenshot.png, source.xml, window.json")
    sl.add_argument("--no-tap", action="store_true")
    sl.set_defaults(fn=cmd_slice)

    r = sub.add_parser("run", help="run one agent on one journey (paid)")
    r.add_argument("--agent", choices=AGENTS, required=True)
    r.add_argument("--journey", default="dev-ferry-citylights")
    r.add_argument("--allow-dirty-start", action="store_true")
    r.set_defaults(fn=cmd_run)

    e = sub.add_parser("eval", help="paired held-out evaluation (paid)")
    e.add_argument("--dry-run", action="store_true")
    e.add_argument("--allow-unfrozen", action="store_true")
    e.add_argument("--allow-dirty-start", action="store_true")
    e.add_argument("--only", nargs="+", help="rerun only these held-out journey ids (e.g. after an infra refusal)")
    e.add_argument("--agents", nargs="+", choices=AGENTS, help="conditions to run (default: eval config)")
    e.set_defaults(fn=cmd_eval)

    fc = sub.add_parser("frame-compare", help="B vs C on one saved decision frame (paid, no device)")
    fc.add_argument("--run", required=True, help="run dir whose turn-1 terminal state is the frame")
    fc.add_argument("--repeats", type=int, default=3)
    fc.add_argument("--with-box", action="store_true", help="also run the C+box follow-up on the same frame")
    fc.set_defaults(fn=cmd_frame_compare)

    nt = sub.add_parser(
        "notree",
        help="two-turn Jev journey with no accessibility tree (paid, one simulator)",
    )
    nt.set_defaults(fn=cmd_notree)

    gr = sub.add_parser("grounding", help="vision LLM vs Jev Box on the annotated frames (paid, no device)")
    gr.add_argument("--repeats", type=int, default=1)
    gr.set_defaults(fn=cmd_grounding)

    g = sub.add_parser("grade", help="(re)grade saved runs")
    g.add_argument("runs", nargs="+")
    g.add_argument("--export-review", help="dir for blinded needs_review bundles")
    g.set_defaults(fn=cmd_grade)

    m = sub.add_parser("metrics", help="regenerate results from saved traces (free)")
    m.add_argument("paths", nargs="*")
    m.add_argument("--split", choices=["development", "held_out"])
    m.add_argument("--include-fixtures", action="store_true")
    m.add_argument("--out")
    m.set_defaults(fn=cmd_metrics)

    sub.add_parser("freeze", help="freeze the evaluation contract").set_defaults(fn=cmd_freeze)
    sub.add_parser("fixture", help="write clearly-labelled FIXTURE runs for UI testing").set_defaults(fn=cmd_fixture)
    sub.add_parser("check-secrets", help="scan traces for credential values").set_defaults(fn=cmd_check_secrets)

    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
