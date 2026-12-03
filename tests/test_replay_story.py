from mapsagent.replay.story import step_model_latency


def test_step_latency_is_the_sum_of_recorded_calls():
    step = {"call_ids": ["a", "missing"]}
    calls = {"a": {"purpose": "structured_step", "latency_s": 2.5}}
    timing = step_model_latency(step, calls)
    assert timing == {"latency_s": 2.5, "box_s": None}


def test_box_time_is_included_and_marked():
    step = {"call_ids": ["choice", "box"]}
    calls = {
        "choice": {"purpose": "jev_step", "latency_s": 0.25},
        "box": {"purpose": "jev_box", "latency_s": 0.5},
    }
    timing = step_model_latency(step, calls)
    assert timing["latency_s"] == 0.75
    assert timing["box_s"] == 0.5


def test_missing_latency_is_not_invented():
    assert step_model_latency({"call_ids": ["gone"]}, {}) is None
    assert step_model_latency({"call_ids": ["a"]}, {"a": {"purpose": "jev_step"}}) is None
