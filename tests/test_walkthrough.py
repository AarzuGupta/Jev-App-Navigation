from mapsagent.walkthrough import judge, judge_way_there

K = 3.0


def test_drag_on_the_handle_counts_as_reversing():
    point = (340 * K, 530 * K)
    assert judge("scroll_up", None, None, point, K)["correct"] is True


def test_a_tap_on_the_handle_does_not_count():
    point = (340 * K, 530 * K)
    assert judge("tap", None, None, point, K)["correct"] is False


def test_typing_city_lights_into_the_start_field_counts():
    got = judge("type", "From", "City Lights Bookstore", None, K)
    assert got["correct"] is True


def test_typing_the_current_place_into_the_destination_counts():
    assert judge("type", "To", "My Location", None, K)["correct"] is True
    assert judge("type", "To", "Ferry Building", None, K)["correct"] is True


def test_way_there_counts_typing_the_place_or_tapping_walk():
    assert judge_way_there("type", "search_field 'Apple Maps'", "City Lights Bookstore")["correct"] is True
    assert judge_way_there("tap", "button 'City Lights Bookstore'", None)["correct"] is True
    assert judge_way_there("tap", "button 'Walk'", None)["correct"] is True
    assert judge_way_there("tap", "search_field 'Apple Maps'", None)["correct"] is False
    assert judge_way_there("done", None, None)["correct"] is False


def test_leaving_the_stops_as_they_are_does_not_count():
    assert judge("type", "From", "My Location", None, K)["correct"] is False
    assert judge("type", "To", "City Lights Bookstore", None, K)["correct"] is False
    assert judge("done", None, None, None, K)["correct"] is False
    assert judge("scroll_up", None, None, None, K)["correct"] is False
