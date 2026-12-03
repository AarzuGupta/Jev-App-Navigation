from mapsagent.agents.common import Limits, StopTracker
from mapsagent.metrics.report import call_cost
from mapsagent.trace.schema import ModelCall


def test_stall_after_three_unchanged_actions():
    t = StopTracker(Limits(stall_unchanged=3, loop_repeats=99))
    assert t.record("A", "tap x", "A") is None
    assert t.record("A", "tap y", "A") is None
    assert t.record("A", "tap z", "A") == "stall"


def test_loop_on_repeated_action_with_no_effect():
    t = StopTracker(Limits(stall_unchanged=99, loop_repeats=2))
    assert t.record("A", "tap x", "B") is None
    assert t.record("A", "tap x", "A") == "loop"


def test_action_limit():
    t = StopTracker(Limits(max_actions=2, stall_unchanged=99, loop_repeats=99))
    t.record("A", "1", "B")
    assert t.record("B", "2", "C") == "action_limit"


def _call(model, inp, out, cached=0):
    return ModelCall(
        call_id="x",
        provider="openai",
        purpose="p",
        model_requested=model,
        model_returned=model,
        started_at=0,
        latency_s=0,
        input_tokens=inp,
        output_tokens=out,
        cached_input_tokens=cached,
    )


def test_costs_use_returned_model_and_unknown_stays_unknown():
    assert round(call_cost(_call("gpt-6.2-sol", 1694, 40)), 6) == 0.003788
    assert round(call_cost(_call("jev-1.14.0", 1_000_000, 50)), 6) == 0.042
    assert call_cost(_call("some-unpriced-model", 10, 10)) is None
