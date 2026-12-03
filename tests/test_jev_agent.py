"""Control flow of the Jev agent with STUBBED SDK responses on the FIXTURE device.

These stubs are test inputs that drive specific branches (done gate, low-confidence -> lookup, Box accept/reject).
They are not model outputs and never appear in results.
"""

from typesafe_sdk import SystemOneResponse

from mapsagent.agents.common import Limits
from mapsagent.agents.jev_agent import JevAgent
from mapsagent.agents.loop import run_turn
from mapsagent.device.executor import Executor
from mapsagent.fixtures import SWAP_RECT, FakeDevice
from mapsagent.grader.facts import expectation, grade_turn
from mapsagent.trace.schema import ModelCall
from mapsagent.trace.store import RunStore

CFG = {
    "history_window": 8,
    "max_spans": 120,
    "done_requires_goal_met": 0.8,
    "low_target_probability": 0.35,
    "box_min_visible": 0.5,
    "box_min_confidence": 0.3,
}
TURNS = [
    "I'm at the Ferry Building in San Francisco. Show me walking directions to City Lights Bookstore.",
    "Change of plans. Show me the walk back.",
]


def choice(c, probs):
    return {"type": "choice", "choice": c, "confidence": 1.0, "probabilities": probs}


class StubJev:
    """Returns queued answers; records what it was asked."""

    def __init__(self, script):
        self.script = list(script)
        self.asked = []

    def ask(self, purpose, state, questions, state_for_log=None, images=None):
        self.asked.append((purpose, set(questions), bool(images)))
        answers = self.script.pop(0)(questions)
        resp = SystemOneResponse.model_validate(
            {"model": "stub", "usage": {"input_tokens": 1, "output_tokens": 0}, "answers": answers}
        )
        call = ModelCall(
            call_id=f"c{len(self.asked)}",
            provider="typesafe",
            purpose=purpose,
            model_requested="stub",
            model_returned="stub",
            started_at=0,
            latency_s=0.01,
            images_sent=list(images or []),
        )
        return resp, [call]


def directions_device():
    d = FakeDevice()
    d.maps.screen, d.maps.dest, d.maps.mode = "directions", "City Lights Bookstore", "Walk"
    return d


def step(kind, goal=0.1, target=None, lookup="swap_endpoints", lookup_action="tap"):
    def answers(questions):
        a = {
            "kind": choice(kind, {k: (0.9 if k == kind else 0.1 / 7) for k in ["tap", "done", "visual_lookup"]}),
            "lookup": choice(lookup, {lookup: 1.0}),
            "lookup_action": choice(lookup_action, {lookup_action: 1.0}),
            "goal_met": {"type": "noul", "noul": goal},
        }
        if "target" in questions:
            opts = list(questions["target"].criteria)
            t, p = target or (opts[0], 0.9)
            a["target"] = choice(t, {t: p, **{o: (1 - p) / max(len(opts) - 1, 1) for o in opts if o != t}})
        return a

    return answers


def box_answer(visible=0.9, conf=0.8):
    x, y, w, h = SWAP_RECT
    edges = {"left": x / 393, "right": (x + w) / 393, "top": y / 852, "bottom": (y + h) / 852}
    return lambda q: {
        "target": {"type": "box", "box": edges, "confidence": conf},
        "visible": {"type": "noul", "noul": visible},
    }


def run(tmp_path, device, script, turn_idx=1):
    jev = StubJev(script)
    store = RunStore(tmp_path / "run")
    res, snap = run_turn(JevAgent(jev, CFG), Executor(device, 0, 0), store, TURNS, turn_idx, [], Limits(max_actions=5))
    return res, snap, jev


def test_premature_done_is_rejected_by_goal_met(tmp_path):
    # Outbound route still shown on the return turn: "done" with low goal_met must not end the turn.
    res, _, jev = run(tmp_path, directions_device(), [step("done", goal=0.2), step("done", goal=0.95)])
    assert res.status == "done" and res.actions == 1
    assert len(jev.asked) == 2


def test_unlabeled_swap_found_by_box_and_return_passes_grader(tmp_path):
    script = [step("visual_lookup"), box_answer(), step("done", goal=0.95)]
    res, snap, jev = run(tmp_path, directions_device(), script)
    assert res.status == "done"
    assert [p for p, _, _ in jev.asked] == ["jev_step", "jev_box", "jev_step"]
    # Choice carries the screenshot. Box is still its own later call.
    assert [imgs for _, _, imgs in jev.asked] == [True, True, True]
    g = grade_turn(snap.xml, expectation("dev-ferry-citylights", 2), 2, True)
    assert g.verdict == "pass", g


def test_low_target_probability_becomes_visual_lookup(tmp_path):
    script = [step("tap", target=("e1", 0.2)), box_answer(), step("done", goal=0.95)]
    res, _, jev = run(tmp_path, directions_device(), script)
    assert jev.asked[1][0] == "jev_box"
    assert res.status == "done"


def test_rejected_box_is_a_noop_not_a_tap(tmp_path):
    script = [step("visual_lookup"), box_answer(visible=0.1), step("stuck")]
    res, snap, _ = run(tmp_path, directions_device(), script)
    assert res.status == "stuck" and res.actions == 1
    rows = sorted((c for c in snap.obs.controls if c.rect[1] in (180, 222)), key=lambda c: c.rect[1])
    assert [c.label for c in rows] == ["My Location", "City Lights Bookstore"]  # nothing was swapped


def test_low_probability_box_uses_the_control_text(tmp_path):
    import json

    script = [step("tap", target=("e1", 0.2)), box_answer(), step("stuck")]
    _, _, jev = run(tmp_path, directions_device(), script)
    assert "lookup" not in jev.asked[0][1] and "lookup_action" not in jev.asked[0][1]
    first = json.loads((tmp_path / "run" / "steps.jsonl").read_text().splitlines()[0])
    desc = first["box"]["target_description"]
    assert desc.startswith("label ") and "type " in desc
    assert "drag handle" not in desc and "three horizontal lines" not in desc
    assert first["box"]["accepted"] is True
    assert first["action"]["kind"] == "tap"
    logged = json.loads((tmp_path / "run" / first["model_input"]).read_text())
    assert logged["image_attached"] is True
    assert logged["candidate_ids"]["target"]
