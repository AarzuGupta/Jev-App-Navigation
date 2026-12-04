"""Conditions B (structured LLM) and C (Jev Choice) with STUBBED model responses on the FIXTURE device.

The stubs are test inputs that choose specific candidates; they are not model outputs and never appear in results.
"""

import json

from typesafe_sdk import SystemOneResponse

from mapsagent.agents.common import Limits
from mapsagent.agents.loop import run_turn
from mapsagent.agents.structured import JevChooser, OpenAIChooser, StructuredAgent, build_candidates
from mapsagent.device.executor import Executor
from mapsagent.fixtures import SWAP_RECT, FakeDevice
from mapsagent.trace.schema import ModelCall
from mapsagent.trace.store import RunStore

CFG = {"history_window": 8, "max_spans": 120, "box_min_visible": 0.5, "box_min_confidence": 0.3}
TURNS = [
    "I'm at the Ferry Building in San Francisco. Show me walking directions to City Lights Bookstore.",
    "Change of plans. Show me the walk back.",
]


def call(provider, purpose, images=None):
    return ModelCall(
        call_id=f"{purpose}-{id(images)}",
        provider=provider,
        purpose=purpose,
        model_requested="stub",
        model_returned="stub",
        started_at=0,
        latency_s=0.01,
        images_sent=list(images or []),
    )


class StubLLM:
    """Stands in for OpenAIVision; `pick(ids, descriptions)` returns the candidate id to answer with."""

    def __init__(self, pick):
        self.pick = pick
        self.asked = []

    def ask_json(self, purpose, system, user_text, image_png, image_ref, schema, schema_name, attempt=1):
        self.asked.append({"system": system, "user": json.loads(user_text), "schema": schema, "image": image_png})
        ids = schema["properties"]["candidate"]["enum"]
        descs = {c["id"]: c["action"] for c in json.loads(user_text)["candidates"]}
        return {"candidate": self.pick(ids, descs)}, call("openai", purpose)


class StubJev:
    def __init__(self, pick, box=None):
        self.pick = pick
        self.box = box
        self.asked = []

    def ask(self, purpose, state, questions, state_for_log=None, images=None):
        self.asked.append({"purpose": purpose, "state": state, "questions": questions, "images": bool(images)})
        if purpose == "jev_box":
            answers = self.box
        else:
            crit = questions["action"].criteria
            c = self.pick(list(crit), crit)
            answers = {
                "action": {
                    "type": "choice",
                    "choice": c,
                    "confidence": 1.0,
                    "probabilities": {k: (0.9 if k == c else 0.1 / (len(crit) - 1)) for k in crit},
                }
            }
        resp = SystemOneResponse.model_validate(
            {"model": "stub", "usage": {"input_tokens": 1, "output_tokens": 0}, "answers": answers}
        )
        return resp, [call("typesafe", purpose, images)]


def by_desc(text):
    return lambda ids, descs: next(i for i in ids if text in descs[i])


def directions_device():
    d = FakeDevice()
    d.maps.screen, d.maps.dest, d.maps.mode = "directions", "City Lights Bookstore", "Walk"
    return d


def test_b_and_c_receive_identical_candidate_lists():
    from mapsagent.observe.frames import prepare_for_model
    from mapsagent.trace.schema import ImageRef

    snap = Executor(directions_device(), 0, 0).observe()
    cs = build_candidates(TURNS, 1, snap.obs, snap.window, ["tap button 'Walk'"], [])
    sent, width, height = prepare_for_model(snap.png, 1568)
    cs.image_png = sent
    cs.image_ref = ImageRef(path="sent/screen.png", sha256="abc", width=width, height=height)
    llm, jev = StubLLM(by_desc("done:")), StubJev(by_desc("done:"))
    b, c = OpenAIChooser(llm).choose(cs), JevChooser(jev).choose(cs)

    sent_b, sent_c = llm.asked[0], jev.asked[0]
    crit = sent_c["questions"]["action"].criteria
    assert sent_b["schema"]["properties"]["candidate"]["enum"] == list(crit) == [x.id for x in cs.candidates]
    assert [x["action"] for x in sent_b["user"]["candidates"]] == list(crit.values())
    assert set(cs.state) == {"goal", "history", "controls"}
    assert cs.state["goal"] == TURNS[1]
    assert sent_b["user"]["state"] == {k: sent_c["state"][k] for k in ("goal", "history", "controls")}
    assert sent_b["system"] == sent_c["questions"]["action"].instructions
    assert sent_b["image"] == sent and sent_c["images"]
    assert "screenshot" in sent_c["state"]
    blob = json.dumps(sent_b["user"]) + json.dumps(cs.state)
    assert "drag handle" not in blob and "three horizontal lines" not in blob
    assert {"done", "stuck"} <= {x.action.kind if x.action.kind != "finish" else "done" for x in cs.candidates}
    assert b.choice == c.choice and b.probabilities is None and c.probabilities


def test_route_rows_offer_press_drag_and_swipe_from_the_accessibility_label():
    from pathlib import Path

    from mapsagent.observe.ax_filter import filter_tree

    xml = (Path(__file__).parent / "fixtures/grader/real/ios18_outbound_walk_route.xml").read_text()
    obs = filter_tree(xml, (393, 852))
    cs = build_candidates(TURNS, 1, obs, (393.0, 852.0), ["tap (120, 503)pt"], [])
    descs = [c.description for c in cs.candidates]
    for phrase in (
        "drag My Location up",
        "drag My Location down",
        "drag City Lights Bookstore up",
        "drag City Lights Bookstore down",
        "swipe My Location left",
        "swipe My Location right",
        "swipe City Lights Bookstore left",
        "swipe City Lights Bookstore right",
        "long press My Location",
        "long press City Lights Bookstore",
        "double tap My Location",
        "double tap City Lights Bookstore",
        "scroll up: drag the card or list upward to reveal more of it or expand it",
        "done: the screen already shows exactly what the user's latest request asks for",
        "stuck: no candidate can make progress toward the request",
    ):
        assert phrase in descs
    taps = [c for c in cs.candidates if c.action.kind == "tap"]
    assert len([c for c in cs.candidates if c.action.kind == "long_press"]) == len(taps)
    assert len([c for c in cs.candidates if c.action.kind == "double_tap"]) == len(taps)
    assert not any(c.lookup for c in cs.candidates)
    blob = " ".join(descs).lower()
    for phrase in ("drag handle", "reorder handle", "three horizontal lines", "three lines", "right end of"):
        assert phrase not in blob
    dragged = next(c for c in cs.candidates if c.description == "drag City Lights Bookstore up")
    field = next(c for c in obs.controls if c.role == "text_field" and c.value == "City Lights Bookstore")
    row = next(c for c in obs.controls if c.ax_name == "RoutePlanningWaypointCell" and c.access_label == "City Lights Bookstore")
    assert row.ax_rect().contains(dragged.action.x_pt, dragged.action.y_pt)
    assert not field.ax_rect().contains(dragged.action.x_pt, dragged.action.y_pt)


def test_no_visual_lookup_candidates_unless_followup():
    snap = Executor(directions_device(), 0, 0).observe()
    plain = build_candidates(TURNS, 1, snap.obs, snap.window, [], [])
    boxed = build_candidates(TURNS, 1, snap.obs, snap.window, [], [], visual_lookup=True)
    assert not any(x.lookup for x in plain.candidates)
    assert any(x.lookup == ("start_row_handle", "drag_up") for x in boxed.candidates)


def run(tmp_path, agent, turn_idx=1):
    store = RunStore(tmp_path / "run")
    res, snap = run_turn(agent, Executor(directions_device(), 0, 0), store, TURNS, turn_idx, [], Limits(max_actions=5))
    steps = [json.loads(line) for line in (tmp_path / "run" / "steps.jsonl").read_text().splitlines()]
    return res, snap, steps


def test_b_tap_is_executed_at_the_candidate_point(tmp_path):
    picks = iter([by_desc("tap button 'Walk'"), by_desc("done:")])
    llm = StubLLM(lambda ids, d: next(picks)(ids, d))
    res, _, steps = run(tmp_path, StructuredAgent("structured_llm", OpenAIChooser(llm), CFG))
    assert res.status == "done" and res.actions == 1
    assert steps[0]["action"]["kind"] == "tap" and steps[0]["action"]["label"] == "tap button 'Walk'"
    assert steps[0]["choices"][0]["probability"] is None  # OpenAI returns no probabilities


def test_invalid_b_output_is_retried_then_errors(tmp_path):
    llm = StubLLM(lambda ids, d: "not-an-id")
    res, _, _steps = run(tmp_path, StructuredAgent("structured_llm", OpenAIChooser(llm, max_retries=1), CFG))
    assert res.status == "error" and len(llm.asked) == 2


def test_c_box_followup_drags_the_found_handle(tmp_path):
    x, y, w, h = SWAP_RECT
    edges = {"left": x / 393, "right": (x + w) / 393, "top": y / 852, "bottom": (y + h) / 852}
    box = {"target": {"type": "box", "box": edges, "confidence": 0.8}, "visible": {"type": "noul", "noul": 0.9}}
    picks = iter([by_desc("then press and drag it downward"), by_desc("stuck:")])
    jev = StubJev(lambda ids, d: next(picks)(ids, d), box=box)
    agent = StructuredAgent("jev_choice_box", JevChooser(jev), CFG, box_jev=jev)
    _res, _, steps = run(tmp_path, agent)
    assert [a["purpose"] for a in jev.asked] == ["jev_choice_step", "jev_box", "jev_choice_step"]
    a = steps[0]["action"]
    assert a["kind"] == "swipe" and a["direction"] == "down"
    assert abs(a["x_pt"] - (x + w / 2)) < 1 and abs(a["y_pt"] - (y + h / 2)) < 1
