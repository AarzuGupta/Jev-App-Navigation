"""Same-input replay. Reads saved traces only; never calls a model.

uv run streamlit run src/mapsagent/replay/app.py

Two comparisons, each pairing models that received the SAME input:
- Text vs text: structured LLM (OpenAI, text only) vs Jev, same journey, both given controls as text.
- Screenshot vs screenshot: vision LLM vs Jev Box on the identical image and target description (grounding test).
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
from mapsagent.trace.store import LoadedRun, find_runs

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
hr { border-color:#30363d; margin: 1.4rem 0; }
</style>
""",
    unsafe_allow_html=True,
)

OUTLINE, BOX, POINT, SKIPPED, TARGET = (88, 166, 255), (255, 123, 213), (255, 214, 10), (160, 168, 178), (46, 160, 67)
NAMES = {
    "structured_llm": "OpenAI · structured LLM",
    "jev_choice": "Jev Choice",
    "jev": "Jev v1",
}
RUNS_DIR = load_settings().runs_dir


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


def meta(p: Path) -> dict:
    return json.loads((p / "meta.json").read_text())


with st.sidebar:
    st.markdown("### Comparison")
    comparison = st.radio(
        "Comparison",
        ["Text vs text: OpenAI vs Jev", "Screenshot vs screenshot: vision LLM vs Jev Box"],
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
    ctrls = data["state"]["screen"]["controls_in_reading_order"]
    lines = []
    for c in ctrls:
        extra = "".join(f", {k} {c[k]!r}" for k in ("value", "placeholder", "selected") if k in c)
        lines.append(f"{c['id']}  {c['role']} {c['label']!r}{extra}")
    return f"{len(lines)} on-screen controls, answered through several Choice questions (eval.v1 format)", lines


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


def verdicts(run: LoadedRun) -> str:
    if not run.grade:
        done = ", ".join(f"turn {t.turn} {t.status}" for t in run.turns) or "no turns recorded"
        return f"<span class='verdict'>Not graded ({esc(done)})</span>"
    return "".join(
        f"<span class='verdict {t.verdict}'>Turn {t.turn} verified: {t.verdict}</span>" for t in run.grade.turns
    )


def lane_header(run: LoadedRun) -> None:
    model = ", ".join(sorted({c.model_returned for c in run.calls if c.model_returned})) or "n/a"
    st.markdown(
        f"<div class='lane-h'>{esc(NAMES.get(run.meta.agent, run.meta.agent))}</div>"
        f"<div class='lane-sub'>{esc(model)}<br>Given the screen as text only, no image</div>{verdicts(run)}",
        unsafe_allow_html=True,
    )


def render_decision(run: LoadedRun, step: Step) -> None:
    summary, lines = model_text(run, step)
    f_col, t_col = st.columns([1, 1], gap="medium")
    f_col.image(png(draw_step(run, step)), width="stretch")
    f_col.markdown(
        "<div class='note'>Screen for reference. This image was not sent to the model.</div>", unsafe_allow_html=True
    )
    with t_col:
        st.markdown("<div class='eyebrow'>Input</div>" + fact("Given", summary), unsafe_allow_html=True)
        with st.expander("Show the full text it was given"):
            st.markdown("<div class='ctl'>" + "<br>".join(esc(x) for x in lines) + "</div>", unsafe_allow_html=True)
        st.markdown(
            "<div class='eyebrow' style='margin-top:1rem'>Output</div>" + output_facts(run, step),
            unsafe_allow_html=True,
        )
    c = divergence(run, step)
    if c:
        st.markdown(c, unsafe_allow_html=True)


def text_vs_text() -> None:
    runs = [p for p in find_runs(RUNS_DIR) if meta(p)["mode"] == "live" and (p / "steps.jsonl").exists()]
    left_all = [p for p in runs if meta(p)["agent"] == "structured_llm"]
    right_all = [p for p in runs if meta(p)["agent"] in {"jev_choice", "jev"}]
    journeys = sorted({meta(p)["journey_id"] for p in left_all} & {meta(p)["journey_id"] for p in right_all})
    if not journeys:
        st.markdown(
            "<div class='title'>No journey has both a structured-LLM run and a Jev run yet.</div>",
            unsafe_allow_html=True,
        )
        return

    def label(p: Path) -> str:
        m = meta(p)
        if (p / "grade.json").exists():
            turns = json.loads((p / "grade.json").read_text())["turns"]
            g = ", ".join(f"T{t['turn']} {t['verdict']}" for t in turns)
        else:
            g = "not graded"
        who = {"structured_llm": "OpenAI", "jev_choice": "Jev Choice", "jev": "Jev v1"}.get(m["agent"], m["agent"])
        return f"{who} · {p.name[9:11]}:{p.name[11:13]} · {g}"

    with st.sidebar:
        st.markdown("### Journey")
        journey = st.selectbox("Journey", journeys, label_visibility="collapsed")
        lefts = [p for p in left_all if meta(p)["journey_id"] == journey][::-1]
        rights = sorted(
            (p for p in right_all if meta(p)["journey_id"] == journey),
            key=lambda p: (meta(p)["agent"] != "jev_choice", p.name),
        )
        st.markdown("### Left")
        left_p = st.selectbox("Left", lefts, format_func=label, label_visibility="collapsed")
        st.markdown("### Right")
        right_p = st.selectbox("Right", rights, format_func=label, label_visibility="collapsed")
    lanes = [load(str(left_p)), load(str(right_p))]

    st.markdown("<div class='title'>Text vs text: same controls, two models</div>", unsafe_allow_html=True)
    same = lanes[1].meta.agent == "jev_choice"
    st.markdown(
        "<div class='sub'>Both models were given the screen as text, with no image. "
        + (
            "Jev Choice received the identical candidate list the OpenAI model received."
            if same
            else "This Jev v1 run used the eval.v1 format: the same filtered controls, but asked as several Choice "
            "questions rather than one candidate list."
        )
        + "</div>",
        unsafe_allow_html=True,
    )
    st.markdown(f"<div class='eyebrow'>Journey: {esc(journey)}</div>", unsafe_allow_html=True)
    for tr in lanes[0].turns:
        st.markdown(f"<div class='prompt'><b>Turn {tr.turn}</b>“{esc(tr.instruction)}”</div>", unsafe_allow_html=True)
    st.markdown("<hr>", unsafe_allow_html=True)

    last = max(len(r.steps) for r in lanes) - 1
    if layout == "Step through":
        i = player(f"tt_{left_p.name}_{right_p.name}", last)
        cols = st.columns(2, gap="large")
        for col, run in zip(cols, lanes, strict=True):
            with col:
                lane_header(run)
                if i < len(run.steps):
                    render_decision(run, run.steps[i])
                else:
                    st.markdown(
                        f"<div class='sub'>This run ended after {len(run.steps)} decisions.</div>",
                        unsafe_allow_html=True,
                    )
        return
    head = st.columns(2, gap="large")
    for col, run in zip(head, lanes, strict=True):
        with col:
            lane_header(run)
    for k in range(last + 1):
        st.markdown("<hr>", unsafe_allow_html=True)
        row = st.columns(2, gap="large")
        for col, run in zip(row, lanes, strict=True):
            with col:
                if k < len(run.steps):
                    render_decision(run, run.steps[k])
                elif k == len(run.steps):
                    st.markdown(
                        f"<div class='sub'>This run ended after {len(run.steps)} decisions.</div>",
                        unsafe_allow_html=True,
                    )


def player(key: str, last: int) -> int:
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
        f"<div class='step-no' style='padding-top:.5rem'>Decision {st.session_state[key] + 1} of {last + 1}</div>",
        unsafe_allow_html=True,
    )
    if playing and st.session_state[key] < last:
        st.session_state[f"{key}_adv"] = True
        st.session_state["_play_pending"] = True
    return st.session_state[key]


# ====================================================================== screenshot vs screenshot
def screenshot_vs_screenshot() -> None:
    st.markdown(
        "<div class='title'>Screenshot vs screenshot: same image, same description</div>", unsafe_allow_html=True
    )
    st.markdown(
        "<div class='sub'>The vision LLM and Jev Box received the identical image and the identical target "
        "description. The green outline is the target's tappable bounds, annotated before either model ran. "
        "Results are separate from journey completion.</div>",
        unsafe_allow_html=True,
    )
    res_dirs = (
        sorted((ROOT / "grounding" / "results").glob("*/results.json"))
        if (ROOT / "grounding" / "results").exists()
        else []
    )
    if not res_dirs:
        st.markdown(
            "<div class='callout'>The grounding test has not been run yet, so there is nothing to show.</div>",
            unsafe_allow_html=True,
        )
        return
    with st.sidebar:
        st.markdown("### Grounding run")
        chosen = st.selectbox(
            "Grounding run", res_dirs[::-1], format_func=lambda p: p.parent.name, label_visibility="collapsed"
        )
    data = json.loads(chosen.read_text())
    st.markdown(fact("Summary", data.get("summary_text", "")), unsafe_allow_html=True)
    if data.get("cost_note"):
        st.markdown(fact("About cost", data["cost_note"]), unsafe_allow_html=True)
    items = data["items"]
    if layout == "Step through":
        i = player(f"gr_{chosen.parent.name}", len(items) - 1)
        items = [items[i]]
    for it in items:
        st.markdown("<hr>", unsafe_allow_html=True)
        st.markdown(
            f"<div class='eyebrow'>{esc(it['id'])} · {esc(it['kind'])} · repeat {it.get('repeat', 1)}</div>",
            unsafe_allow_html=True,
        )
        st.markdown(fact("Target description given to both models", it["description"]), unsafe_allow_html=True)
        cols = st.columns(2, gap="large")
        for col, who in zip(cols, ("vision_llm", "jev_box"), strict=True):
            r = it["results"][who]
            with col:
                img = Image.open(ROOT / it["frame"]).convert("RGB")
                tx, ty, tw, th = it["target_px"]
                marks = [(Rect(x=tx, y=ty, w=tw, h=th, source="ax"), "target (annotated)", TARGET)]
                for ex, ey, ew, eh in it.get("exclude_px", []):
                    marks.append((Rect(x=ex, y=ey, w=ew, h=eh, source="ax"), "excluded", (240, 80, 80)))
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
                facts_html += fact("Tokens in / out", f"{r.get('input_tokens')} / {r.get('output_tokens')}")
                facts_html += fact("Called first", "yes" if it.get("called_first") == who else "no")
                if r.get("error"):
                    facts_html += fact("Error", r["error"])
                t_col.markdown(facts_html, unsafe_allow_html=True)


if comparison.startswith("Text"):
    text_vs_text()
else:
    screenshot_vs_screenshot()

if st.session_state.pop("_play_pending", False):
    time.sleep(1.6)
    st.rerun()
