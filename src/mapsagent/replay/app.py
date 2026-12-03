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
.stApp p, .stApp span, .stApp label, .stApp div, .stApp li { color:#f3f1ec; }
section[data-testid="stSidebar"] { background:#161b22; }
section[data-testid="stSidebar"] * { color:#f3f1ec !important; font-size:16px; }
section[data-testid="stSidebar"] h3 { font-size:15px !important; letter-spacing:.08em; text-transform:uppercase;
  color:#c9d1d9 !important; margin-top:1.4rem; }
.block-container { padding-top: 2.4rem; padding-bottom: 4rem; max-width: 1680px; }
.eyebrow { color:#c9d1d9; font-size:15px; letter-spacing:.08em; text-transform:uppercase; margin:0 0 .7rem 0; }
.title { font-size:32px; font-weight:600; line-height:1.25; margin:0 0 .6rem 0; color:#f3f1ec; }
.task { font-size:18px; line-height:1.55; margin:0 0 .4rem 0; max-width:48rem; color:#f3f1ec; }
.detail { color:#c9d1d9; font-size:17px; line-height:1.55; margin:.35rem 0 0 0; max-width:46rem; }
.turn { margin:2.8rem 0 1.2rem; padding-top:1.6rem; border-top:1px solid #2d333b; }
.kicker { color:#c9d1d9; font-size:15px; letter-spacing:.08em; text-transform:uppercase; margin:0 0 .45rem 0; }
.ask { font-size:24px; font-weight:600; line-height:1.4; margin:0; color:#f3f1ec; overflow-wrap:anywhere; }
.lane-h { font-size:22px; font-weight:600; margin:1.3rem 0 .25rem 0; color:#f3f1ec; }
.lane-sub { color:#c9d1d9; font-size:16px; margin:0 0 .9rem 0; line-height:1.5; }
.verdict { display:inline-block; padding:.25rem .75rem; border-radius:6px; font-size:15px; margin:.35rem .4rem 0 0;
  border:1px solid #484f58; }
.verdict.pass { border-color:#2ea043; } .verdict.fail { border-color:#da3633; }
.step-no { color:#c9d1d9; font-size:15px; letter-spacing:.08em; text-transform:uppercase; margin-bottom:.4rem; }
.action { font-size:22px; font-weight:600; line-height:1.4; margin:0 0 1.15rem 0; overflow-wrap:anywhere;
  color:#f3f1ec; }
.action.hit { color:#7ee2a8; } .action.miss { color:#ffa198; }
.fact { margin:0 0 1.05rem 0; }
.fact .k { color:#c9d1d9; font-size:15px; margin-bottom:.2rem; }
.fact .v { font-size:17px; line-height:1.5; overflow-wrap:anywhere; }
.callout { border-left:3px solid #79c0ff; background:#161b22; padding:1rem 1.2rem; border-radius:4px;
  margin:1rem 0 1.4rem 0; font-size:17px; line-height:1.55; }
.note { color:#c9d1d9; font-size:15px; line-height:1.45; margin:.55rem 0 0 0; }
.ctl { font-family: ui-monospace, Menlo, monospace; font-size:15px; line-height:1.65; overflow-wrap:anywhere; }
.hit { color:#7ee2a8; font-weight:600; } .miss { color:#ffa198; font-weight:600; }
.chart { margin:0 0 1.4rem 0; }
.bars { margin-top:.1rem; }
.bar { margin-bottom:.85rem; }
.bar-lab { display:flex; justify-content:space-between; align-items:baseline; gap:1rem;
  font-size:16px; line-height:1.45; }
.bar-lab span:first-child { overflow-wrap:anywhere; }
.bar-lab span:last-child { color:#c9d1d9; font-variant-numeric:tabular-nums; flex:none; }
.bar-track { height:10px; background:#21262d; border-radius:5px; margin-top:.35rem; overflow:hidden; }
.bar-fill { height:100%; width:0; background:#5c6570; border-radius:5px; }
.bar.picked .bar-fill { background:#79c0ff; }
.bar.picked .bar-lab span:first-child { color:#f3f1ec; font-weight:600; }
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


def hbars(rows: list[tuple[str, float, bool]]) -> str:
    """Horizontal bars. `picked` marks the option the model actually chose."""
    parts = []
    for label, value, picked in rows:
        width = max(0.0, min(float(value), 1.0)) * 100
        cls = "bar picked" if picked else "bar"
        parts.append(
            f"<div class='{cls}'>"
            f"<div class='bar-lab'><span>{esc(label)}</span><span>{value:.2f}</span></div>"
            f"<div class='bar-track'><div class='bar-fill' style='width:{width:.1f}%'></div></div>"
            "</div>"
        )
    return "<div class='bars'>" + "".join(parts) + "</div>"


def choice_charts(step: Step) -> str:
    """Kind and target distributions only, and only when the trace saved them."""
    titles = {"kind": "Kind of action", "target": "Control to tap"}
    blocks = []
    for ch in step.choices:
        title = titles.get(ch.question)
        if title is None or ch.probability is None or not ch.top:
            continue
        rows = [
            (alt.label, float(alt.probability), alt.option == ch.choice)
            for alt in ch.top
            if alt.probability is not None
        ]
        if not rows:
            continue
        blocks.append(f"<div class='chart'><div class='eyebrow'>{esc(title)}</div>{hbars(rows)}</div>")
    return "".join(blocks)


def box_charts(result: dict) -> str:
    """Jev Box scores the API actually returned. Missing fields are left out."""
    rows = []
    if result.get("confidence") is not None:
        rows.append(("Box confidence", float(result["confidence"]), True))
    if result.get("visible_probability") is not None:
        rows.append(("Visible", float(result["visible_probability"]), True))
    if not rows:
        return ""
    return f"<div class='chart'><div class='eyebrow'>Scores</div>{hbars(rows)}</div>"


def decision_stack(headline: str, rows: list[tuple], tone: str = "") -> str:
    cls = f"action {tone}" if tone else "action"
    body = f"<div class='{cls}'>{esc(headline)}</div>"
    for item in rows:
        raw = bool(item[2]) if len(item) > 2 else False
        body += fact(item[0], item[1], raw=raw)
    return body


def show_row(img: Image.Image, note: str, stack: str, bars: str) -> None:
    if bars:
        phone, text, chart = st.columns([0.95, 1.2, 1.55], gap="large", vertical_alignment="top")
        chart.markdown(bars, unsafe_allow_html=True)
    else:
        phone, text = st.columns([1, 1.45], gap="large", vertical_alignment="top")
    phone.image(png(img), width="stretch")
    if note:
        phone.markdown(f"<div class='note'>{note}</div>", unsafe_allow_html=True)
    text.markdown(stack, unsafe_allow_html=True)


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
    rows: list[tuple] = []
    if step.reason and step.reason.strip():
        rows.append(("Reason", step.reason))
    rows.append(("Latency", f"{step.timings.get('infer', 0):.2f} s"))
    rows.append(("Estimated cost", money(calls_of(run, step.call_ids))))
    verdict = turn_grade(run, turn)
    if verdict == "pass":
        rows.append(("Turn result", "<span class='hit'>Pass</span>", True))
    elif verdict == "fail":
        rows.append(("Turn result", "<span class='miss'>Fail</span>", True))
    bars = choice_charts(step) if run.meta.agent == "jev" else ""
    show_row(
        draw_step(run, step),
        "Screen for reference. This image was not sent to the model.",
        decision_stack(step.action.label, rows),
        bars,
    )
    summary, lines = model_text(run, step)
    with st.expander("Text the model was given"):
        st.markdown(f"<div class='detail'>{esc(summary)}</div>", unsafe_allow_html=True)
        if lines:
            st.markdown("<div class='ctl'>" + "<br>".join(esc(x) for x in lines) + "</div>", unsafe_allow_html=True)
    if verdict == "fail":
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

    st.markdown("<div class='title'>Structured vs structured</div>", unsafe_allow_html=True)
    st.markdown(
        "<div class='task'>Both models chose the next step from a list of on-screen controls, with no screenshot, "
        "on the walk from the Ferry Building to City Lights Bookstore.</div>",
        unsafe_allow_html=True,
    )
    turns = [1, 2]
    if layout == "Step through":
        turns = [turns[player("structured_turns", len(turns) - 1, noun="Turn")]]
    for turn in turns:
        instruction = next((t.instruction for run, _, _ in loaded for t in run.turns if t.turn == turn), "")
        st.markdown(
            f"<div class='turn'><div class='kicker'>Turn {turn}</div><div class='ask'>{esc(instruction)}</div></div>",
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
USER_TURN = "Change of plans. Show me the walk back."


def ferry_board() -> dict | None:
    """Ferry grounding cards. The reorder card uses the newest user-turn call when one exists."""
    root = ROOT / "grounding" / "results"
    if not root.exists():
        return None
    base = None
    reorder = None
    models: dict = {}
    for path in sorted(root.glob("*/results.json")):
        data = json.loads(path.read_text())
        items = [it for it in data.get("items", []) if int(it.get("repeat", 1)) == 1]
        text = " ".join((it.get("description") or "") + " " + (it.get("prompt") or "") for it in items)
        ids = {it["id"] for it in items}
        if "City Lights" in text and "Coit Tower" not in text and len(ids) >= 4:
            base = items
            models = dict(data.get("models") or {})
        for it in items:
            if it.get("id") == "reorder_handle" and it.get("prompt") == USER_TURN:
                reorder = it
                models.update(data.get("models") or {})
    if not base:
        return None
    if reorder is not None:
        base = [reorder if it["id"] == "reorder_handle" else it for it in base]
    return {"models": models, "items": base}


TARGET_NAMES = {
    "search_field": "Search field",
    "walk_button": "Walk button",
    "result_row": "Search result",
    "guides_close": "Guides close",
    "reorder_handle": "Reorder handle",
}
TARGET_KINDS = {"easy": "Easy", "ambiguous": "Ambiguous", "divergence": "Divergence"}


def marked_frame(frame: str, result: dict) -> Image.Image:
    img = Image.open(ROOT / frame).convert("RGB")
    marks = []
    if result.get("box_px"):
        bx, by, bw, bh = result["box_px"]
        marks.append((Rect(x=bx, y=by, w=bw, h=bh, source="box"), "Box result", BOX))
    point = tuple(result["point_px"]) if result.get("point_px") else None
    direction = result.get("direction") if result.get("action") == "swipe" and point else None
    return draw_marks(img, 1.0, marks, point, direction)


def grounding_stack(result: dict) -> tuple[str, str]:
    action = result.get("action")
    if action == "swipe":
        headline, tone = f"Swipe {result.get('direction') or ''}".strip(), ""
    elif action == "tap":
        headline, tone = "Tap", ""
    elif action == "type":
        headline, tone = "Type", ""
    elif action == "finish":
        headline, tone = "Finish", ""
    elif action == "stuck":
        headline, tone = "Stuck", ""
    elif result.get("hit") is True:
        headline, tone = "Hit", "hit"
    elif result.get("hit") is False:
        headline, tone = "Miss", "miss"
    else:
        headline, tone = "No answer", ""
    rows: list[tuple] = []
    if result.get("reason"):
        rows.append(("Reason", result["reason"]))
    if action and result.get("hit") is True:
        rows.append(("Result", "Hit"))
    elif action and result.get("hit") is False:
        rows.append(("Result", "Miss"))
    if result.get("text") and action == "type":
        rows.append(("Text", result["text"]))
    if result.get("point_px"):
        x, y = result["point_px"]
        rows.append(("Predicted point", f"{x:.0f}, {y:.0f}"))
    rows.append(("Latency", f"{result['latency_s']:.2f} s"))
    cost = result.get("cost_usd")
    rows.append(("Estimated cost", f"${cost:.5f}" if cost is not None else "unknown"))
    if result.get("confidence") is not None and "accepted_by_agent_thresholds" in result:
        rows.append(("Agent would tap it", "Yes" if result.get("accepted_by_agent_thresholds") else "No"))
    if result.get("error"):
        rows.append(("Error", result["error"]))
    return decision_stack(headline, rows, tone), tone


def screenshot_vs_screenshot() -> None:
    st.markdown("<div class='title'>Screenshot vs screenshot</div>", unsafe_allow_html=True)
    st.markdown(
        "<div class='task'>Both models were given the same Ferry Building screenshot. "
        "The words on each card are the words they received.</div>",
        unsafe_allow_html=True,
    )
    data = ferry_board()
    if data is None:
        st.markdown(
            "<div class='callout'>The Ferry Building grounding test has not been run yet, "
            "so there is nothing to show.</div>",
            unsafe_allow_html=True,
        )
        return
    items = data["items"]
    if not items:
        st.markdown(
            "<div class='callout'>This grounding run has no single example to show.</div>",
            unsafe_allow_html=True,
        )
        return
    if layout == "Step through":
        i = player("gr_ferry", len(items) - 1)
        items = [items[i]]
    for it in items:
        words = it.get("prompt") or it.get("description") or ""
        if it.get("prompt"):
            kicker, ask, detail = "Prompt", words, ""
        else:
            kicker = TARGET_KINDS.get(it["kind"], str(it["kind"]))
            ask = TARGET_NAMES.get(it["id"], str(it["id"]).replace("_", " "))
            detail = words
        st.markdown(
            f"<div class='turn'><div class='kicker'>{esc(kicker)}</div>"
            f"<div class='ask'>{esc(ask)}</div>"
            + (f"<div class='detail'>{esc(detail)}</div>" if detail else "")
            + "</div>",
            unsafe_allow_html=True,
        )
        vision = it["results"]["vision_llm"]
        jev = it["results"]["jev_box"]
        left, right = st.columns([2.15, 3.4], gap="large", vertical_alignment="top")
        with left:
            st.markdown(
                f"<div class='lane-h'>Vision LLM</div><div class='lane-sub'>{esc(data['models']['vision_llm'])}</div>",
                unsafe_allow_html=True,
            )
            stack, _tone = grounding_stack(vision)
            show_row(
                marked_frame(it["frame"], vision),
                "This screenshot was sent to the model.",
                stack,
                "",
            )
        with right:
            st.markdown(
                f"<div class='lane-h'>Jev Box</div><div class='lane-sub'>{esc(data['models']['jev_box'])}</div>",
                unsafe_allow_html=True,
            )
            stack, _tone = grounding_stack(jev)
            show_row(
                marked_frame(it["frame"], jev),
                "This screenshot was sent to the model.",
                stack,
                box_charts(jev),
            )
        if it["id"] == "reorder_handle" and AFTER_DRAG.exists():
            st.markdown(
                "<div class='turn'><div class='kicker'>Journey outcome</div>"
                "<div class='ask'>The screen after the saved journey swipe</div>"
                "<div class='detail'>On the Ferry Building journey the vision model swiped, and the next "
                "screen has City Lights Bookstore above My Location.</div></div>",
                unsafe_allow_html=True,
            )
            show_row(
                Image.open(AFTER_DRAG).convert("RGB"),
                "Next screen on the vision model's journey.",
                "<div class='action'>City Lights Bookstore is above My Location.</div>",
                "",
            )


if comparison.startswith("Screenshot"):
    screenshot_vs_screenshot()
else:
    structured_vs_structured()

if st.session_state.pop("_play_pending", False):
    time.sleep(1.6)
    st.rerun()
