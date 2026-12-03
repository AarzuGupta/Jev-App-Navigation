"""Loop + executor + grader + metrics on the FIXTURE device (no model, no simulator)."""

from mapsagent.fixtures import make_fixture_runs
from mapsagent.metrics.report import build_report
from mapsagent.trace.redact import find_secrets
from mapsagent.trace.store import LoadedRun


def test_fixture_runs_grade_and_report(tmp_path):
    runs = make_fixture_runs(tmp_path / "runs")
    by_agent = {LoadedRun(r).meta.agent: LoadedRun(r) for r in runs}
    assert all(r.meta.mode == "fixture" for r in by_agent.values())
    jev, base = by_agent["jev"], by_agent["baseline"]
    assert jev.grade.journey_verdict == "pass"
    assert base.grade.turns[1].false_finish  # declared done without reversing
    assert all(s.post_frame for s in jev.steps if s.action.kind == "tap")
    rep = build_report([tmp_path / "runs"], tmp_path / "out", None, include_fixtures=True)
    assert rep["aggregate"]["jev"]["journeys"] == "1/1"
    assert rep["aggregate"]["baseline"]["spend_per_success_usd"] == "undefined (0 successes)"
    assert "FIXTURE DATA INCLUDED" in (tmp_path / "out" / "results.md").read_text()
    excluded = build_report([tmp_path / "runs"], tmp_path / "out2", None, include_fixtures=False)
    assert excluded["rows"] == []


def test_redaction_and_secret_scan(tmp_path):
    from mapsagent.trace.redact import redact

    secret = "sk-test-0123456789abcdef"
    red = redact({"Authorization": f"Bearer {secret}", "note": f"key={secret}"}, [secret])
    assert red["Authorization"] == "[REDACTED]" and secret not in red["note"]
    (tmp_path / "a.json").write_text(f'{{"x": "{secret}"}}')
    assert find_secrets(tmp_path, [secret])
