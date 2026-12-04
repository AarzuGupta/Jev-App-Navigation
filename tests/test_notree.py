from mapsagent.notree import FORBIDDEN, GOAL, LOOK, OPTIONS, box_should_run, sent_texts


def test_the_fixed_options_come_from_the_sentence():
    assert GOAL == "Change of plans. Show me the walk back."
    assert OPTIONS == [
        "look at the screen for what the request needs",
        "scroll up",
        "scroll down",
        "done",
        "stuck",
    ]
    assert OPTIONS[0] == LOOK


def test_sent_text_has_no_handle_caption():
    blob = "\n".join(sent_texts(720, 1568)).lower()
    assert not any(phrase in blob for phrase in FORBIDDEN)


def test_box_runs_only_when_choice_looks_at_the_screen():
    assert box_should_run(LOOK)
    assert not box_should_run("scroll up")
    assert not box_should_run("scroll down")
    assert not box_should_run("done")
    assert not box_should_run("stuck")
    assert not box_should_run(None)
