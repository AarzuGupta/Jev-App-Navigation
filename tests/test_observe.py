from pathlib import Path

from mapsagent.observe.ax_filter import filter_tree

XML = (Path(__file__).parent / "fixtures" / "maps_like_source.xml").read_text()


def test_filter_keeps_controls_and_drops_noise():
    obs = filter_tree(XML)
    labels = [c.label for c in obs.controls]
    assert "Hidden" not in labels and "Offscreen" not in labels
    assert "q" not in labels and "w" not in labels  # keyboard keys
    assert "search" in labels  # keyboard return button kept
    assert obs.keyboard_visible
    assert obs.stats["dropped"]["keyboard_key"] == 2
    assert obs.stats["dropped"]["not_visible"] == 1


def test_cells_fold_subtitles_so_similar_names_stay_distinct():
    obs = filter_tree(XML)
    cells = [c for c in obs.controls if c.role == "cell"]
    assert [c.label for c in cells] == [
        "City Lights Booksellers — Bookstore · 261 Columbus Ave",
        "City Lights Cafe — Cafe · Oakland",
    ]
    assert not any(c.role == "text" and c.label.startswith("City Lights") for c in obs.controls)


def test_duplicate_labels_get_row_context_and_nested_repeat_is_dropped():
    obs = filter_tree(XML)
    dirs = [c for c in obs.controls if c.label == "Directions"]
    assert len(dirs) == 2  # the StaticText inside the second button is folded away
    assert dirs[0].beside == ["Pier 39"] and dirs[1].beside == ["Coit Tower"]


def test_search_field_value_and_ids_in_reading_order():
    obs = filter_tree(XML)
    f = obs.fields[0]
    assert f.value == "city lights" and f.placeholder == "Search Maps"
    assert [c.id for c in obs.controls] == [f"e{i}" for i in range(1, len(obs.controls) + 1)]
    assert obs.controls[0] is f


def test_unlabeled_icon_is_not_a_candidate():
    obs = filter_tree(XML)
    assert all(c.label for c in obs.controls if c.role == "button")
    assert obs.stats["dropped"]["no_label"] >= 1


def test_signature_is_stable_and_changes_with_content():
    a = filter_tree(XML).signature
    assert a == filter_tree(XML).signature
    assert a != filter_tree(XML.replace("city lights", "coit")).signature


def test_real_route_rows_keep_from_to_role():
    # Real iOS 18.6 capture: filled waypoint fields name their role only through the placeholder.
    xml = (Path(__file__).parent / "fixtures/grader/real/ios18_outbound_walk_route.xml").read_text()
    obs = filter_tree(xml, (393, 852))
    rows = {c.value: c.describe() for c in obs.controls if c.role == "text_field"}
    assert "placeholder 'From'" in rows["My Location"]
    assert "placeholder 'To'" in rows["City Lights Bookstore"]


def test_tap_point_avoids_nested_link_in_real_search_result():
    # Real iOS 18.6 capture: the result cell's centre lies on its nested "Featured in 4 Guides" button.
    xml = (Path(__file__).parent / "fixtures/grader/real/ios18_search_result.xml").read_text()
    obs = filter_tree(xml, (393, 852))
    cell = next(c for c in obs.tappables if c.label.startswith("City Lights Bookstore, 0.7 mi"))
    x, y = obs.tap_point(cell)
    assert cell.ax_rect().contains(x, y)
    for o in obs.tappables:
        if o.label in {"Featured in 4 Guides", "Look Around", "Directions"}:
            assert not o.ax_rect().contains(x, y), o.label
