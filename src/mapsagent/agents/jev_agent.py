"""Workflow B: Jev decides from the accessibility tree, and the current screenshot is on the Choice call.

Per step, ONE request asks: kind (Choice), target (Choice over control ids), field + text (Choice over
fields / phrases from the user's words), lookup (Choice over a generic UI catalog), goal_met (Noul).
That request includes the step screenshot. A visual lookup is still a SECOND request (Box + Noul).
Code then acts:
- done is accepted only when goal_met clears a threshold (guards premature finish)
- a tap whose target probability is low becomes a visual lookup instead
- a visual lookup is a SECOND request (Box + Noul on the screenshot), counted separately
"""

from __future__ import annotations

from ..device.executor import Snapshot
from ..models.typesafe_io import JevClient
from ..observe.frames import prepare_for_model
from ..trace.schema import Action, Alternative, ChoiceSummary
from ..trace.store import RunStore
from . import candidates, prompts
from .lookup import box_lookup
from .loop import Decision, TurnContext


def summarize(qid: str, ans, sq: candidates.StepQuestions, top_k: int = 3) -> ChoiceSummary:
    probs = sorted(ans.probabilities.items(), key=lambda kv: -kv[1])
    return ChoiceSummary(
        question=qid,
        choice=ans.choice,
        choice_label=sq.label_for(qid, ans.choice),
        probability=ans.probabilities.get(ans.choice, 0.0),
        confidence=ans.confidence,
        top=[Alternative(option=k, label=sq.label_for(qid, k), probability=v) for k, v in probs[:top_k]],
    )


class JevAgent:
    name = "jev"

    def __init__(self, jev: JevClient, cfg: dict, max_side: int = 1568):
        self.jev = jev
        self.cfg = cfg
        self.max_side = max_side

    def decide(self, snap: Snapshot, ctx: TurnContext, store: RunStore) -> Decision:
        obs = snap.obs
        tried = ctx.tracker.tried_on(obs.signature)
        sq = candidates.build(
            ctx.turns,
            ctx.turn_idx,
            obs,
            ctx.history,
            tried,
            history_window=self.cfg["history_window"],
            max_spans=self.cfg["max_spans"],
        )
        obs_path = store.save_json("obs", f"{ctx.name}_observation", obs.to_json())
        sent, width, height = prepare_for_model(snap.png, self.max_side)
        ref = store.save_sent_image(f"{ctx.name}_choice", sent, width, height)
        from typesafe_sdk import Image as JevImage

        state_log = {
            **sq.state,
            "screenshot": {"image": ref.path, "sha256": ref.sha256, "size": [width, height]},
            "image_attached": True,
        }
        input_path = store.save_json(
            "obs",
            f"{ctx.name}_jev_input",
            {
                "state": state_log,
                "image_attached": True,
                "questions": {k: q.model_dump(mode="json", exclude_none=True) for k, q in sq.questions.items()},
            },
        )
        dec = Decision(action=Action(kind="noop", label="noop"), observation_path=obs_path, model_input_path=input_path)
        dec.flags.append("image_attached")
        resp, calls = self.jev.ask(
            "jev_step",
            {**sq.state, "screenshot": JevImage(sent)},
            sq.questions,
            state_for_log=state_log,
            images=[ref],
        )
        for c in calls:
            store.add_call(c)
            dec.call_ids.append(c.call_id)
            dec.infer_s += c.latency_s
        if resp is None:
            dec.error = f"jev_step failed: {calls[-1].error if calls else 'no call'}"
            dec.action = Action(kind="stuck", label="model error")
            return dec

        A = resp.answers
        for qid in ("kind", "target", "field", "text", "lookup", "lookup_action"):
            if qid in A:
                dec.choices.append(summarize(qid, A[qid], sq))
        goal_met = A["goal_met"].noul
        dec.flags.append(f"goal_met={goal_met:.2f}")

        kind_probs = dict(A["kind"].probabilities)
        kind = A["kind"].choice
        if kind == "done" and goal_met < self.cfg["done_requires_goal_met"]:
            dec.flags.append("done_rejected_by_goal_met")
            kind = max((k for k in kind_probs if k != "done"), key=lambda k: kind_probs[k])
        if kind == "tap" and "target" in A:
            t = A["target"]
            if t.probabilities.get(t.choice, 0.0) < self.cfg["low_target_probability"]:
                dec.flags.append("low_target_probability->visual_lookup")
                kind = "visual_lookup"

        win_w, win_h = snap.window
        if kind == "done":
            dec.action = Action(kind="finish", label="done")
        elif kind == "stuck":
            dec.action = Action(kind="stuck", label="stuck")
        elif kind == "tap":
            c = obs.by_id(A["target"].choice)
            x, y = obs.tap_point(c)
            dec.rects.append(c.ax_rect())
            dec.action = Action(kind="tap", x_pt=x, y_pt=y, target_id=c.id, label=f"tap {c.short()}")
        elif kind == "type_text":
            f = obs.by_id(A["field"].choice)
            phrase = sq.text_values[A["text"].choice]
            x, y = f.center
            dec.rects.append(f.ax_rect())
            dec.action = Action(
                kind="type_text",
                x_pt=x,
                y_pt=y,
                text=phrase,
                target_id=f.id,
                label=f"type '{phrase}' into {f.short()}",
            )
        elif kind in {"scroll_up", "scroll_down"}:
            d = "up" if kind == "scroll_up" else "down"
            dec.action = Action(
                kind="swipe", direction=d, x_pt=win_w / 2, y_pt=win_h * (0.7 if d == "up" else 0.4), label=kind
            )
        elif kind == "dismiss_keyboard":
            dec.action = Action(kind="dismiss_keyboard", label="dismiss keyboard")
        elif kind == "visual_lookup":
            key = A["lookup"].choice
            desc = prompts.LOOKUP_CATALOG[key]
            res = box_lookup(
                self.jev,
                store,
                snap.png,
                snap.window,
                key,
                desc,
                f"{ctx.name}_box",
                self.cfg["box_min_visible"],
                self.cfg["box_min_confidence"],
                self.max_side,
            )
            for c in res.calls:
                store.add_call(c)
                dec.call_ids.append(c.call_id)
            dec.infer_s += res.infer_s
            if res.summary is None:
                dec.error = f"jev_box failed: {res.error}"
                dec.action = Action(kind="stuck", label="box error")
                return dec
            dec.box = res.summary
            dec.rects.append(res.summary.rect_pt)
            if res.summary.accepted:
                x, y = res.summary.rect_pt.center
                how = A["lookup_action"].choice if "lookup_action" in A else "tap"
                if how == "tap":
                    dec.action = Action(kind="tap", x_pt=x, y_pt=y, label=f"visual lookup: tap {key}")
                else:
                    d = "up" if how == "drag_up" else "down"
                    dec.action = Action(
                        kind="swipe", direction=d, x_pt=x, y_pt=y, label=f"visual lookup: drag {key} {d}"
                    )
            else:
                dec.flags.append("lookup_rejected")
                dec.action = Action(kind="noop", label=f"visual lookup: {key} not found")
        return dec
