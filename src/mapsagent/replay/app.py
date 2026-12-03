"""Same-input replay. Reads saved traces only; never calls a model.

uv run streamlit run src/mapsagent/replay/app.py

Two same-input comparisons, both on Ferry Building → City Lights Bookstore:
- Screenshot vs screenshot: vision LLM vs Jev Box, the identical image and target description.
- Structured vs structured: structured LLM vs Jev Choice, both given controls as text.
"""

from __future__ import annotations

import html
import io
import json
import time
from pathlib import Path

import streamlit as st
from PIL import Image, ImageDraw

from mapsagent.metrics.report import call_cost
from mapsagent.replay.render import _font
from mapsagent.settings import ROOT, load_settings
from mapsagent.trace.schema import Rect, Step
from mapsagent.trace.store import LoadedRun

st.set_page_config(page_title="Same input, two models", layout="wide")
st.markdown(
    """
<style>
html, body, .stApp { font-size: 17px; }
.stApp { background:#0d1117; }
.stApp p, .stApp span, .stApp label, .stApp div, .stApp li { color:#f2f2f2; }
section[data-testid="stSidebar"] { background:#161b22; }
section[data-testid="stSidebar"] * { color:#f2f2f2 !important; font-size:16px; }
section[data-testid="stSidebar"] h3 { font-size:15px !important; letter-spacing:.1em; text-transform:uppercase;
  color:#c9d1d9 !important; margin-top:1.2rem; }
.block-container { padding-top: 2rem; max-width: 1560px; }
.eyebrow { color:#c9d1d9; font-size:15px; letter-spacing:.12em; text-transform:uppercase; margin:.2rem 0 .4rem 0; }
.title { font-size:28px; font-weight:600; margin:0 0 .3rem 0; }
.sub { color:#c9d1d9; font-size:16px; margin-bottom:1rem; line-height:1.5; }
.prompt { font-size:21px; line-height:1.5; margin:.2rem 0 .6rem 0; }
.prompt b { color:#c9d1d9; font-weight:500; margin-right:.6rem; }
.lane-h { font-size:23px; font-weight:600; margin:0; }
.lane-sub { color:#c9d1d9; font-size:16px; margin:.25rem 0 .7rem 0; line-height:1.5; }
.verdict { display:inline-block; padding:.2rem .7rem; border-radius:6px; font-size:15px; margin:0 .4rem .4rem 0;
  border:1px solid #484f58; }
.verdict.pass { border-color:#2ea043; } .verdict.fail { border-color:#da3633; }
.step-no { color:#79c0ff; font-size:15px; letter-spacing:.1em; text-transform:uppercase; margin-bottom:.4rem; }
.action { font-size:21px; font-weight:600; line-height:1.4; margin-bottom:1rem; overflow-wrap:anywhere; }
.fact { margin-bottom:.9rem; }
.fact .k { color:#c9d1d9; font-size:15px; margin-bottom:.15rem; }
.fact .v { font-size:17px; line-height:1.5; overflow-wrap:anywhere; }
.alt { font-size:16px; line-height:1.5; overflow-wrap:anywhere; }
.callout { border-left:3px solid #79c0ff; background:#161b22; padding:.9rem 1.1rem; border-radius:4px;
  margin:.6rem 0 1rem 0; font-size:17px; line-height:1.55; }
.note { color:#c9d1d9; font-size:15px; margin:.3rem 0 .8rem 0; }
.ctl { font-family: ui-monospace, Menlo, monospace; font-size:15px; line-height:1.6; overflow-wrap:anywhere; }
.hit { color:#7ee2a8; font-weight:600; } .miss { color:#ffa198; font-weight:600; }
.bars { margin-top:.35rem; }
.bar { margin-bottom:.55rem; }
.bar-lab { display:flex; justify-content:space-between; gap:.7rem; font-size:15px; line-height:1.35; }
.bar-lab span:first-child { overflow-wrap:anywhere; }
.bar-lab span:last-child { color:#c9d1d9; font-variant-numeric:tabular-nums; flex:none; }
.bar-track { height:8px; background:#21262d; border-radius:4px; margin-top:.22rem; overflow:hidden; }
.bar-fill { height:100%; width:0; background:#484f58; border-radius:4px; }
.bar.picked .bar-fill { background:#79c0ff; }
.bar.picked .bar-lab span:first-child { color:#79c0ff; font-weight:600; }
hr { border-color:#30363d; margin: 1.4rem 0; }
</style>
""",
    unsafe_allow_html=True,
)

OUTLINE, BOX, POINT, SKIPPED = (88, 166, 255), (255, 123, 213), (255, 214, 10), (160, 168, 178)
NAMES = {
    "baseline": "Screenshot LLM",
    "structured_llm": "OpenAI · structured LLM",
    "jev_choice": "Jev Choice",
    "jev": "Jev v1",
}
# One saved text run each. The Jev run is the turn-1 pass; its turn 2 failed.
STRUCTURED = (
    (
        "20261203T005501-structured_llm-dev-ferry-citylights",
        "Given the screen as a list of controls, no image",
        "OpenAI · structured LLM",
    ),
    (
        "20261203T023146-jev-dev-ferry-citylights",
        "Given the screen as a list of controls, no image",
        "Jev Choice",
    ),
)
RUNS_DIR = load_settings().runs_dir
AFTER_DRAG = RUNS_DIR / "20261203T024025-baseline-dev-ferry-citylights" / "frames" / "t2_s01_post.png"


def esc(s) -> str:
    return html.escape(str(s))


def fact(k: str, v: str, raw: bool = False) -> str:
    return f"<div class='fact'><div class='k'>{esc(k)}</div><div class='v'>{v if raw else esc(v)}</div></div>"


def png(img: Image.Image) -> bytes:
    img = img.copy()
    img.thumbnail((560, 1220))  # display copy only; annotations are drawn at full resolution first
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    return buf.getvalue()


@st.cache_resource
def load(p: str) -> LoadedRun:
    return LoadedRun(Path(p))


with st.sidebar:
    st.markdown("### Comparison")
    comparison = st.radio(
        "Comparison",
        [
            "Screenshot vs screenshot: vision LLM vs Jev Box",
            "Structured vs structured: OpenAI vs Jev Choice",
        ],
        label_visibility="collapsed",
    )
    st.markdown("### Layout")
    layout = st.radio("Layout", ["All frames", "Step through"], label_visibility="collapsed")


# ====================================================================== text vs text
def acted_rects(step: Step) -> list[tuple[Rect, str, tuple]]:
    return [
        (r, "Box result" if r.source == "box" else "acted-on control", BOX if r.source == "box" else OUTLINE)
        for r in step.rects
    ]


def skipped_target(run: LoadedRun, step: Step):
    if step.action.kind not in {"swipe", "stuck", "noop"} or not step.observation:
        return None
    tgt = next((c for c in step.choices if c.question == "target"), None)
    if tgt is None or tgt.probability is None:
        return None
    obs = json.loads((run.root / step.observation).read_text())
    c = next((c for c in obs["controls"] if c["id"] == tgt.choice), None)
    if c is None:
        return None
    x, y, w, h = c["rect"]
    return Rect(x=x, y=y, w=w, h=h, source="ax", label=f"ranked first ({tgt.probability:.2f}), not tapped")


def draw_marks(img: Image.Image, k: float, marks, point=None, direction=None) -> Image.Image:
    s = img.width / 400
    d = ImageDraw.Draw(img, "RGBA")
    font = _font(int(16 * s))
    for r, tag, color in marks:
        box = (r.x * k, r.y * k, (r.x + r.w) * k, (r.y + r.h) * k)
        d.rectangle(box, outline=color, width=max(int(3 * s), 3))
        ty = box[1] - 24 * s if box[1] > 34 * s else box[3] + 4 * s
        bb = d.textbbox((box[0], ty), tag, font=font)
        d.rectangle((bb[0] - 5, bb[1] - 4, bb[2] + 5, bb[3] + 4), fill=(13, 17, 23, 225))
        d.text((box[0], ty), tag, fill=color, font=font)
    if point is not None:
        cx, cy, rad = point[0] * k, point[1] * k, 10 * s
        if direction:
            ey = cy + (-1 if direction == "up" else 1) * 110 * k
            d.line((cx, cy, cx, ey), fill=POINT, width=max(int(4 * s), 4))
            tip = 14 * s * (1 if direction == "up" else -1)
            d.polygon([(cx - 12 * s, ey + tip), (cx + 12 * s, ey + tip), (cx, ey)], fill=POINT)
        d.ellipse(
            (cx - rad * 1.9, cy - rad * 1.9, cx + rad * 1.9, cy + rad * 1.9), outline=POINT, width=max(int(3 * s), 3)
        )
        d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=(*POINT, 235))
    return img


def draw_step(run: LoadedRun, step: Step) -> Image.Image:
    img = Image.open(run.root / step.pre_frame).convert("RGB")
    k = img.width / (run.meta.device.get("window_pt") or [393, 852])[0]
    marks = acted_rects(step)
    sk = skipped_target(run, step)
    if sk is not None:
        marks.append((sk, sk.label, SKIPPED))
    a = step.action
    pt = (a.x_pt, a.y_pt) if a.x_pt is not None and a.kind in {"tap", "swipe"} else None
    return draw_marks(img, k, marks, pt, a.direction if a.kind == "swipe" else None)


def calls_of(run: LoadedRun, ids) -> list:
    ids = set(ids)
    return [c for c in run.calls if c.call_id in ids]


def money(calls) -> str:
    costs = [call_cost(c) for c in calls]
    return "unknown" if any(x is None for x in costs) else f"${sum(costs):.4f}"


def model_text(run: LoadedRun, step: Step) -> tuple[str, list[str]]:
    """(one-line summary, full list) of the text this model was given for this decision."""
    if not step.model_input:
        return "not saved", []
    data = json.loads((run.root / step.model_input).read_text())
    if "candidates" in data:
        lines = [f"{c['id']}  {c['description']}" for c in data["candidates"]]
        return f"{len(lines)} candidate actions (identical list for OpenAI and Jev Choice)", lines
    if "user_text" in data:
        try:
            user = json.loads(data["user_text"])
        except json.JSONDecodeError:
            return "the screenshot and a text prompt", [data["user_text"]]
        lines = [f"turn {t.get('turn')}: {t.get('user')}" for t in user.get("conversation", [])]
        if user.get("latest_request"):
            lines.append(f"latest request: {user['latest_request']}")
        lines.extend(f"recent action: {a}" for a in user.get("recent_actions", []))
        return "the screenshot, the conversation, and recent actions", lines
    ctrls = data["state"]["screen"]["controls_in_reading_order"]
    lines = []
    for c in ctrls:
        extra = "".join(f", {k} {c[k]!r}" for k in ("value", "placeholder", "selected") if k in c)
        lines.append(f"{c['id']}  {c['role']} {c['label']!r}{extra}")
    return f"{len(lines)} on-screen controls, answered through several Choice questions (eval.v1 format)", lines


def prob_bars(ch) -> str:
    """Horizontal bars for a saved Choice distribution. The chosen option is the bright bar."""
    rows = []
    for alt in ch.top:
        width = max(0.0, min(float(alt.probability), 1.0)) * 100
        picked = alt.option == ch.choice
        cls = "bar picked" if picked else "bar"
        rows.append(
            f"<div class='{cls}'>"
            f"<div class='bar-lab'><span>{esc(alt.label)}</span><span>{alt.probability:.2f}</span></div>"
            f"<div class='bar-track'><div class='bar-fill' style='width:{width:.1f}%'></div></div>"
            "</div>"
        )
    return "<div class='bars'>" + "".join(rows) + "</div>"


def output_facts(run: LoadedRun, step: Step) -> str:
    out = [f"<div class='step-no'>Turn {step.turn} · decision {step.index}</div>"]
    out.append(f"<div class='action'>{esc(step.action.label)}</div>")
    if run.meta.agent == "structured_llm":
        out.append(fact("Probability", "None returned (the OpenAI API gives no probability)"))
    shown = {"type_text": {"kind", "field", "text", "action"}}.get(step.action.kind, {"kind", "target", "action"})
    names = {
        "kind": "Kind of action",
        "target": "Control to tap",
        "field": "Field",
        "text": "Words",
        "action": "Chosen candidate",
    }
    for ch in step.choices:
        if ch.question not in shown:
            continue
        if ch.probability is not None and ch.question in {"kind", "target"} and ch.top:
            out.append(fact(names[ch.question], prob_bars(ch), raw=True))
            if ch.confidence is not None:
                out.append(fact("Confidence", f"{ch.confidence:.2f}"))
            continue
        if ch.probability is None:
            out.append(fact(names[ch.question], ch.choice_label))
            continue
        out.append(fact(names[ch.question], ch.choice_label))
        out.append(fact("Probability", f"{ch.probability:.2f}"))
        out.append(fact("Confidence", f"{ch.confidence:.2f}"))
        if len(ch.top) > 1:
            alts = "".join(f"<div class='alt'>{a.probability:.2f} — {esc(a.label)}</div>" for a in ch.top[1:3])
            out.append(fact("Next alternatives", alts, raw=True))
    if step.box:
        out.append(
            fact(
                "Visual lookup (Box)",
                f"{step.box.target_description}: {'accepted' if step.box.accepted else 'rejected'}",
            )
        )
    first = min(s.t_start for s in run.steps if s.turn == step.turn)
    this = calls_of(run, step.call_ids)
    upto = calls_of(run, [c for s in run.steps if (s.turn, s.index) <= (step.turn, step.index) for c in s.call_ids])
    out.append(fact("Model time for this decision", f"{step.timings.get('infer', 0):.2f} s"))
    out.append(fact("Elapsed in this turn", f"{step.t_end - first:.1f} s"))
    out.append(fact("Estimated cost of this decision", money(this)))
    out.append(fact("Estimated cost so far", money(upto)))
    out.append(fact("Model calls so far", str(len(upto))))
    out.append(fact("Images sent so far", str(sum(len(c.images_sent) for c in upto))))
    return "".join(out)


def divergence(run: LoadedRun, step: Step) -> str | None:
    if step.action.kind not in {"swipe", "stuck", "noop"}:
        return None
    tgt = next((c for c in step.choices if c.question == "target"), None)
    kind = next((c for c in step.choices if c.question == "kind"), None)
    if not tgt or not kind or tgt.probability is None:
        return None
    return (
        f"<div class='callout'>Jev's control question ranked <b>{esc(tgt.choice_label)}</b> first at "
        f"{tgt.probability:.2f}, but its kind question chose <b>{esc(kind.choice)}</b> ({kind.probability:.2f}), "
        "so nothing was tapped.</div>"
    )


def turn_grade(run: LoadedRun, turn: int) -> str | None:
    if not run.grade:
        return None
    graded = next((t for t in run.grade.turns if t.turn == turn), None)
    return graded.verdict if graded else None


def example_step(run: LoadedRun, turn: int) -> Step | None:
    """One decision that stands for this turn. A pass is never invented."""
    steps = [s for s in run.steps if s.turn == turn]
    if not steps:
        return None
    if run.meta.agent == "baseline" and turn == 2:
        swipe = next((s for s in steps if s.action.kind == "swipe"), None)
        if swipe is not None:
            return swipe
    if turn_grade(run, turn) == "pass":
        done = next((s for s in reversed(steps) if s.action.kind == "finish"), None)
        return done or steps[-1]
    return steps[-1]


def example_header(run: LoadedRun, blurb: str, turn: int, title: str | None = None) -> None:
    model = ", ".join(sorted({c.model_returned for c in run.calls if c.model_returned})) or "n/a"
    verdict = turn_grade(run, turn)
    badge = f"<span class='verdict {verdict}'>Turn {turn} verified: {esc(verdict)}</span>" if verdict else ""
    name = title or NAMES.get(run.meta.agent, run.meta.agent)
    st.markdown(
        f"<div class='lane-h'>{esc(name)}</div><div class='lane-sub'>{esc(model)}<br>{esc(blurb)}</div>{badge}",
        unsafe_allow_html=True,
    )


def render_example(run: LoadedRun, step: Step, blurb: str, turn: int, title: str | None = None) -> None:
    example_header(run, blurb, turn, title)
    st.image(png(draw_step(run, step)), width="stretch")
    st.markdown(
        "<div class='note'>Screen for reference. This image was not sent to the model.</div>",
        unsafe_allow_html=True,
    )
    summary, lines = model_text(run, step)
    st.markdown("<div class='eyebrow'>Input</div>" + fact("Given", summary), unsafe_allow_html=True)
    with st.expander("Show the full text it was given"):
        st.markdown("<div class='ctl'>" + "<br>".join(esc(x) for x in lines) + "</div>", unsafe_allow_html=True)
    body = "<div class='eyebrow' style='margin-top:1rem'>Output</div>" + output_facts(run, step)
    if step.reason:
        body += fact("Reason", step.reason)
    st.markdown(body, unsafe_allow_html=True)
    if turn_grade(run, turn) == "fail":
        stopped = next((t for t in run.turns if t.turn == turn and t.status == "action_limit"), None)
        detail = " It stopped at the action limit." if stopped else ""
        st.markdown(f"<div class='callout'>This turn failed.{detail}</div>", unsafe_allow_html=True)
    callout = divergence(run, step)
    if callout:
        st.markdown(callout, unsafe_allow_html=True)


def structured_vs_structured() -> None:
    loaded: list[tuple[LoadedRun, str, str]] = []
    missing = []
    for name, blurb, title in STRUCTURED:
        path = RUNS_DIR / name
        if not (path / "steps.jsonl").exists():
            missing.append(name)
            continue
        loaded.append((load(str(path)), blurb, title))
    if missing:
        st.markdown(
            "<div class='callout'>A saved run this view needs is missing: " + esc(", ".join(missing)) + "</div>",
            unsafe_allow_html=True,
        )
    if not loaded:
        return

    st.markdown("<div class='title'>Structured vs structured: same kind of control list</div>", unsafe_allow_html=True)
    st.markdown(
        "<div class='sub'>One turn 1 and one turn 2 on the Ferry Building to City Lights route. "
        "Both models were given the screen as text. The phone image is a reference; it was not sent.</div>",
        unsafe_allow_html=True,
    )
    turns = [1, 2]
    if layout == "Step through":
        turns = [turns[player("structured_turns", len(turns) - 1, noun="Turn")]]
    for turn in turns:
        instruction = next((t.instruction for run, _, _ in loaded for t in run.turns if t.turn == turn), "")
        st.markdown("<hr>", unsafe_allow_html=True)
        st.markdown(
            f"<div class='prompt'><b>Turn {turn}</b>“{esc(instruction)}”</div>",
            unsafe_allow_html=True,
        )
        cols = st.columns(len(loaded), gap="large")
        for col, (run, blurb, title) in zip(cols, loaded, strict=True):
            with col:
                step = example_step(run, turn)
                if step is None:
                    example_header(run, blurb, turn, title)
                    st.markdown(
                        f"<div class='sub'>This run has no turn {turn}.</div>",
                        unsafe_allow_html=True,
                    )
                else:
                    render_example(run, step, blurb, turn, title)


def player(key: str, last: int, noun: str = "Decision") -> int:
    if key not in st.session_state:
        st.session_state[key] = 0
    if st.session_state.pop(f"{key}_adv", False):
        st.session_state[key] = min(st.session_state[key] + 1, last)

    def move(d: int) -> None:
        st.session_state[key] = min(max(st.session_state[key] + d, 0), last)

    b1, b2, b3, b4 = st.columns([1, 1, 1, 4])
    b1.button("Back", on_click=move, args=(-1,), width="stretch")
    b2.button("Forward", on_click=move, args=(1,), width="stretch")
    playing = b3.toggle("Play", value=False)
    b4.markdown(
        f"<div class='step-no' style='padding-top:.5rem'>{noun} {st.session_state[key] + 1} of {last + 1}</div>",
        unsafe_allow_html=True,
    )
    if playing and st.session_state[key] < last:
        st.session_state[f"{key}_adv"] = True
        st.session_state["_play_pending"] = True
    return st.session_state[key]


# ====================================================================== screenshot vs screenshot
def ferry_grounding() -> Path | None:
    """Newest grounding results whose targets are the City Lights route, not another journey."""
    root = ROOT / "grounding" / "results"
    if not root.exists():
        return None
    found = []
    for path in sorted(root.glob("*/results.json")):
        data = json.loads(path.read_text())
        descriptions = " ".join(it.get("description", "") for it in data.get("items", []))
        if "City Lights" in descriptions and "Coit Tower" not in descriptions:
            found.append(path)
    return found[-1] if found else None


def screenshot_vs_screenshot() -> None:
    st.markdown(
        "<div class='title'>Screenshot vs screenshot: same image, same description</div>", unsafe_allow_html=True
    )
    st.markdown(
        "<div class='sub'>The vision LLM and Jev Box received the identical Ferry Building screenshot and the "
        "identical target description. Each panel draws that model's predicted point. "
        "Jev Box also draws its own box.</div>",
        unsafe_allow_html=True,
    )
    chosen = ferry_grounding()
    if chosen is None:
        st.markdown(
            "<div class='callout'>The Ferry Building grounding test has not been run yet, "
            "so there is nothing to show.</div>",
            unsafe_allow_html=True,
        )
        return
    data = json.loads(chosen.read_text())
    items = [it for it in data["items"] if int(it.get("repeat", 1)) == 1]
    if not items:
        st.markdown(
            "<div class='callout'>This grounding run has no single example to show.</div>",
            unsafe_allow_html=True,
        )
        return
    if layout == "Step through":
        i = player(f"gr_{chosen.parent.name}", len(items) - 1)
        items = [items[i]]
    for it in items:
        st.markdown("<hr>", unsafe_allow_html=True)
        st.markdown(
            f"<div class='eyebrow'>{esc(it['id'])} · {esc(it['kind'])}</div>",
            unsafe_allow_html=True,
        )
        st.markdown(fact("Target description given to both models", it["description"]), unsafe_allow_html=True)
        cols = st.columns(2, gap="large")
        for col, who in zip(cols, ("vision_llm", "jev_box"), strict=True):
            r = it["results"][who]
            with col:
                img = Image.open(ROOT / it["frame"]).convert("RGB")
                marks = []
                if r.get("box_px"):
                    bx, by, bw, bh = r["box_px"]
                    marks.append((Rect(x=bx, y=by, w=bw, h=bh, source="box"), "Box result", BOX))
                draw_marks(img, 1.0, marks, tuple(r["point_px"]) if r.get("point_px") else None)
                name = (
                    "Vision LLM · " + data["models"]["vision_llm"]
                    if who == "vision_llm"
                    else "Jev Box · " + data["models"]["jev_box"]
                )
                st.markdown(f"<div class='lane-h'>{esc(name)}</div>", unsafe_allow_html=True)
                f_col, t_col = st.columns([1, 1], gap="medium")
                f_col.image(png(img), width="stretch")
                hit = r.get("hit")
                verdict = (
                    "<span class='hit'>Hit</span>"
                    if hit
                    else ("<span class='miss'>Miss</span>" if hit is False else "No answer")
                )
                facts_html = fact("Result", verdict, raw=True)
                if r.get("point_px"):
                    facts_html += fact(
                        "Predicted point (screenshot pixels)", f"{r['point_px'][0]:.0f}, {r['point_px'][1]:.0f}"
                    )
                if who == "jev_box" and r.get("confidence") is not None:
                    facts_html += fact("Box confidence", f"{r['confidence']:.2f}")
                    facts_html += fact("Visible (Noul)", f"{r['visible_probability']:.2f}")
                    facts_html += fact(
                        "Agent would tap it",
                        "yes" if r.get("accepted_by_agent_thresholds") else "no (below the agent's thresholds)",
                    )
                if who == "vision_llm":
                    facts_html += fact("Confidence", "None returned")
                facts_html += fact("Latency", f"{r['latency_s']:.2f} s")
                facts_html += fact(
                    "Estimated cost", f"${r['cost_usd']:.5f}" if r.get("cost_usd") is not None else "unknown"
                )
                if r.get("error"):
                    facts_html += fact("Error", r["error"])
                t_col.markdown(facts_html, unsafe_allow_html=True)
        if it["id"] == "reorder_handle" and AFTER_DRAG.exists():
            st.markdown(
                "<div class='eyebrow'>After the vision model dragged this handle</div>",
                unsafe_allow_html=True,
            )
            st.markdown(
                "<div class='sub'>On the journey, the vision model swiped the handle. "
                "This is the next screen: City Lights Bookstore is above My Location.</div>",
                unsafe_allow_html=True,
            )
            st.image(png(Image.open(AFTER_DRAG).convert("RGB")), width=360)


if comparison.startswith("Screenshot"):
    screenshot_vs_screenshot()
else:
    structured_vs_structured()

if st.session_state.pop("_play_pending", False):
    time.sleep(1.6)
    st.rerun()
