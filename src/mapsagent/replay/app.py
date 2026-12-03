"""Ferry Building to City Lights. Each column is that model's own saved trip, step by step.

uv run streamlit run src/mapsagent/replay/app.py
"""

from __future__ import annotations

import html
import io

import streamlit as st
from PIL import Image, ImageDraw

from mapsagent.replay.story import column_line, latest_shared_run, load_trip

st.set_page_config(page_title="Ferry Building to City Lights", layout="wide")
st.markdown(
    """
<style>
html, body, .stApp { font-size: 16px; }
.stApp { background:#0d1117; }
.stApp p, .stApp span, .stApp label, .stApp div, .stApp li { color:#f3f1ec; }
.block-container { padding-top: 2.2rem; padding-bottom: 4rem; max-width: 980px; }
.page { font-size: 34px; font-weight: 600; line-height: 1.25; margin: 0 0 .4rem 0; }
.title { font-size: 30px; font-weight: 600; line-height: 1.25; margin: 2.4rem 0 .35rem 0; }
.ask { font-size: 18px; line-height: 1.5; margin: 0 0 1.2rem 0; }
.lane-h { font-size: 22px; font-weight: 600; margin: 0 0 .15rem 0; }
.lane-sub { color: #c9d1d9; font-size: 16px; line-height: 1.45; margin: 0 0 .15rem 0; }
.outcome { font-size: 16px; font-weight: 600; margin: 0 0 1rem 0; }
.kicker { color: #c9d1d9; font-size: 15px; letter-spacing: .04em; margin: 1.15rem 0 .25rem 0; }
.action { font-size: 17px; font-weight: 600; line-height: 1.4; margin: .15rem 0 .55rem 0;
  max-width: 220px; overflow-wrap: anywhere; }
.chart { margin: 0 0 .7rem 0; max-width: 220px; }
.bars { margin-top: .15rem; }
.bar { margin-bottom: .45rem; }
.bar-lab { display: flex; justify-content: space-between; gap: .6rem; font-size: 15px; line-height: 1.35; }
.bar-lab span:first-child { overflow-wrap: anywhere; }
.bar-lab span:last-child { color: #c9d1d9; font-variant-numeric: tabular-nums; flex: none; }
.bar-track { height: 8px; background: #21262d; border-radius: 4px; margin-top: .2rem; overflow: hidden; }
.bar-fill { height: 100%; background: #5c6570; border-radius: 4px; }
.bar.picked .bar-fill { background: #79c0ff; }
.bar.picked .bar-lab span:first-child { font-weight: 600; }
.boxline { font-size: 15px; line-height: 1.4; margin: .1rem 0 .2rem 0; max-width: 220px; }
.boxline b { font-weight: 600; }
.note { color: #c9d1d9; font-size: 16px; line-height: 1.5; margin: 0 0 1rem 0; max-width: 40rem; }
.pair { font-size: 17px; font-weight: 600; margin: 1.3rem 0 .2rem 0; }
.judge { font-size: 15px; color: #c9d1d9; margin: .2rem 0 .4rem 0; max-width: 220px; }
[data-testid="stImage"] { width: 200px !important; }
[data-testid="stImage"] img { width: 200px !important; max-width: 200px !important; height: auto !important; }
</style>
""",
    unsafe_allow_html=True,
)

POINT = (255, 214, 10)
BOX_COLOR = (121, 192, 255)
PHONE = 200
QUESTIONS = {"kind": "Kind", "target": "Control", "field": "Field", "text": "Words", "action": "Choice"}
WAY_THERE = "I'm at the Ferry Building in San Francisco. Show me walking directions to City Lights Bookstore."
WAY_BACK = "Change of plans. Show me the walk back."


def esc(value) -> str:
    return html.escape(str(value))


@st.cache_data(show_spinner=False)
def phone_jpeg(
    path: str,
    x_pt: float | None,
    y_pt: float | None,
    kind: str,
    direction: str | None,
    box: tuple[float, float, float, float] | None,
    point_px: tuple[float, float] | None = None,
) -> bytes:
    img = Image.open(path).convert("RGB")
    draw = ImageDraw.Draw(img, "RGBA")
    scale = img.width / 393.0
    if point_px is not None:
        _dot(draw, point_px[0], point_px[1], img.width / 400.0)
    elif x_pt is not None and y_pt is not None:
        cx, cy = x_pt * scale, y_pt * scale
        if kind == "swipe":
            _arrow(draw, cx, cy, direction != "down", scale)
        else:
            _dot(draw, cx, cy, scale)
    if box is not None:
        x, y, w, h = box
        stroke = max(int(4 * scale), 4)
        draw.rectangle((x * scale, y * scale, (x + w) * scale, (y + h) * scale), outline=BOX_COLOR, width=stroke)
    img.thumbnail((PHONE * 2, PHONE * 5), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=86)
    return buf.getvalue()


def _dot(draw: ImageDraw.ImageDraw, cx: float, cy: float, scale: float) -> None:
    rad = 12 * scale
    ring = (cx - rad * 1.7, cy - rad * 1.7, cx + rad * 1.7, cy + rad * 1.7)
    draw.ellipse(ring, outline=POINT, width=max(int(3 * scale), 3))
    draw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=(*POINT, 235))


def _arrow(draw: ImageDraw.ImageDraw, cx: float, cy: float, up: bool, scale: float) -> None:
    length = 78 * scale
    wing = 16 * scale
    end = cy - length if up else cy + length
    draw.line((cx, cy, cx, end), fill=POINT, width=max(int(5 * scale), 4))
    sign = 1 if up else -1
    draw.polygon([(cx, end), (cx - wing, end + sign * wing), (cx + wing, end + sign * wing)], fill=POINT)


def bars_html(groups: list[dict]) -> str:
    blocks = []
    for group in groups:
        rows = []
        for alt in group["rows"]:
            if "Coit Tower" in alt["label"]:
                continue
            width = max(0.0, min(float(alt["probability"]), 1.0)) * 100
            cls = "bar picked" if alt.get("picked") else "bar"
            rows.append(
                f"<div class='{cls}'><div class='bar-lab'><span>{esc(alt['label'])}</span>"
                f"<span>{float(alt['probability']):.2f}</span></div>"
                f"<div class='bar-track'><div class='bar-fill' style='width:{width:.1f}%'></div></div></div>"
            )
        if not rows:
            continue
        title = QUESTIONS.get(group["question"], group["question"])
        rows_html = "".join(rows)
        chart = f"<div class='chart'><div class='kicker'>{esc(title)}</div><div class='bars'>{rows_html}</div></div>"
        blocks.append(chart)
    return "".join(blocks)


def box_html(box: dict | None) -> str:
    if not box:
        return ""
    parts = []
    if box.get("confidence") is not None:
        parts.append(f"confidence {float(box['confidence']):.2f}")
    if box.get("visible_probability") is not None:
        parts.append(f"visible {float(box['visible_probability']):.2f}")
    detail = esc(" · ".join(parts))
    return f"<div class='boxline'><b>Box</b> {detail}</div>"


def show_frame(frame: dict) -> None:
    note = f"<div class='kicker'>{esc(frame['note'])}</div>" if frame.get("note") else ""
    st.markdown(f"{note}<div class='kicker'>Step {frame['index']}</div>", unsafe_allow_html=True)
    blob = phone_jpeg(
        str(frame["image"]),
        frame.get("x_pt"),
        frame.get("y_pt"),
        frame.get("kind") or "",
        frame.get("direction"),
        frame.get("box_rect"),
    )
    st.image(blob, width=PHONE)
    body = f"<div class='action'>{esc(frame['headline'])}</div>"
    body += bars_html(frame.get("bars") or [])
    body += box_html(frame.get("box"))
    st.markdown(body, unsafe_allow_html=True)


def show_column(trip: dict | None, received: str) -> None:
    if not trip:
        st.markdown("<div class='lane-h'>Missing run</div>", unsafe_allow_html=True)
        return
    st.markdown(
        f"<div class='lane-h'>{esc(_who(trip))}</div><div class='lane-sub'>{esc(received)}</div>",
        unsafe_allow_html=True,
    )


def _who(trip: dict) -> str:
    agent = trip.get("agent") or ""
    name = "Jev" if agent.startswith("jev") else "Vision LLM"
    model = trip.get("model") or ""
    return f"{name} · {model}" if model else name


def show_turn(title: str, goal: str, vision: dict | None, jev: dict | None) -> None:
    st.markdown(f"<div class='title'>{esc(title)}</div>", unsafe_allow_html=True)
    st.markdown(f"<div class='ask'>{esc(goal)}</div>", unsafe_allow_html=True)
    left, right = st.columns(2, gap="large", vertical_alignment="top")
    pairs = ((left, vision), (right, jev))
    for column, trip in pairs:
        with column:
            turn = _turn_named(trip, goal)
            show_column(trip, column_line(None if trip is None else trip.get("agent")))
            if turn:
                st.markdown(f"<div class='outcome'>{esc(turn['outcome'])}</div>", unsafe_allow_html=True)
                for frame in turn["frames"]:
                    show_frame(frame)


def _turn_named(trip: dict | None, goal: str) -> dict | None:
    if not trip:
        return None
    for turn in trip["turns"]:
        if turn["instruction"] == goal:
            return turn
    return None


vision = load_trip(latest_shared_run("structured_llm") or "")
jev = load_trip(latest_shared_run("jev_choice") or "")
st.markdown("<div class='page'>Ferry Building to City Lights</div>", unsafe_allow_html=True)
st.markdown(
    "<div class='note'>Both were given the screenshot and the tree.</div>",
    unsafe_allow_html=True,
)
show_turn("Way there", WAY_THERE, vision, jev)
show_turn("Way back", WAY_BACK, vision, jev)
