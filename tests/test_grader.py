"""Grader positive/negative examples: synthetic XML (header comment in each) plus real captures in real/."""

from pathlib import Path

import pytest

from mapsagent.grader.facts import expectation, grade_turn

FIX = Path(__file__).parent / "fixtures" / "grader"
J = "dev-ferry-citylights"


def grade(name: str, turn: int, done: bool = True):
    return grade_turn((FIX / f"{name}.xml").read_text(), expectation(J, turn), turn, done)


def test_correct_outbound_passes():
    g = grade("correct_outbound", 1)
    assert g.verdict == "pass", g
    assert not g.false_finish


def test_unchanged_outbound_after_return_fails_endpoints():
    g = grade("unchanged_outbound_after_return", 2)
    assert g.origin.verdict == "fail" and g.destination.verdict == "fail"
    assert g.walking.verdict == "pass" and g.route_displayed.verdict == "pass"
    assert g.verdict == "fail" and g.false_finish


def test_correct_return_passes_with_my_location_as_destination():
    assert grade("correct_return", 2).verdict == "pass"


def test_wrong_mode_fails_walking_only():
    g = grade("wrong_mode", 1)
    assert g.walking.verdict == "fail"
    assert g.origin.verdict == "pass" and g.destination.verdict == "pass"
    assert g.verdict == "fail"


def test_no_active_route_fails():
    g = grade("no_active_route", 1, done=False)
    assert g.route_displayed.verdict == "fail"
    assert g.verdict == "fail" and not g.false_finish


def test_my_location_alias_only_for_simulated_place():
    exp1 = expectation(J, 1)
    assert "My Location" in exp1.origin_aliases and "My Location" not in exp1.destination_aliases
    exp2 = expectation(J, 2)
    assert "My Location" in exp2.destination_aliases and "My Location" not in exp2.origin_aliases


@pytest.mark.parametrize("journey", ["ho-unionsq-yerbabuena", "ho-dragongate-coittower"])
def test_heldout_expectations_resolve(journey):
    assert expectation(journey, 1).mode == "walk"


# Real captures: iOS 18.6 simulator, Apple Maps, from runs/20261202T212958-jev-dev-ferry-citylights (live run).
REAL = FIX / "real"


def grade_real(name: str, turn: int, done: bool = True):
    return grade_turn((REAL / f"{name}.xml").read_text(), expectation(J, turn), turn, done)


def test_real_walk_route_passes_outbound():
    g = grade_real("ios18_outbound_walk_route", 1)
    assert g.verdict == "pass", g


def test_real_walk_route_fails_as_return():
    g = grade_real("ios18_outbound_walk_route", 2)
    assert g.origin.verdict == "fail" and g.destination.verdict == "fail"
    assert g.verdict == "fail" and g.false_finish


def test_real_navigation_screen_is_not_the_directions_screen():
    g = grade_real("ios18_navigation_started", 1)
    assert g.verdict == "fail" and g.false_finish
