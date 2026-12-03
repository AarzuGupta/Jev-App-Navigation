from pathlib import Path

from mapsagent.agents.candidates import build
from mapsagent.agents.spans import extract_spans
from mapsagent.observe.ax_filter import filter_tree

T1 = "I'm at the Ferry Building in San Francisco. Show me walking directions to City Lights Bookstore."
T2 = "Change of plans. Show me the walk back."
XML = (Path(__file__).parent / "fixtures" / "maps_like_source.xml").read_text()


def phrases(turns):
    return [p for p, _ in extract_spans(turns)]


def test_spans_contain_place_names_without_request_words():
    ps = phrases([T1])
    assert "Ferry Building" in ps and "City Lights Bookstore" in ps and "San Francisco" in ps
    assert not any(p.lower().startswith(("the ", "show", "to ")) for p in ps)


def test_return_turn_keeps_earlier_places_and_adds_none_of_its_own():
    assert phrases([T1, T2]) == phrases([T1])  # "Change of plans. Show me the walk back." is all request words


def test_spans_are_generic_across_place_pairs():
    ps = phrases(["I'm at Oracle Park in San Francisco. Show me walking directions to Salesforce Park."])
    assert "Oracle Park" in ps and "Salesforce Park" in ps


def test_only_executable_kinds_offered():
    obs = filter_tree(XML)
    sq = build([T1], 0, obs, [], [])
    assert {"tap", "type_text", "dismiss_keyboard", "done", "stuck"} <= set(sq.kind_options)
    assert "visual_lookup" not in sq.kind_options
    obs2 = filter_tree(XML.replace('type="XCUIElementTypeKeyboard"', 'type="XCUIElementTypeOther"'))
    assert "dismiss_keyboard" not in build([T1], 0, obs2, [], []).kind_options


def test_target_options_are_observation_ids_and_state_has_no_expected_answer():
    obs = filter_tree(XML)
    sq = build([T1, T2], 1, obs, ["tap 'Directions'"], ["tap 'Directions'"])
    assert set(sq.target_options) == {c.id for c in obs.tappables}
    assert sq.state["latest_request"] == T2
    assert set(sq.questions) == {"kind", "target", "field", "text", "goal_met"}
    assert "expect" not in str(sq.state).lower()
