"""Ferry Building to City Lights. Two horizontal rows, vision above Jev, for each part of the trip.

uv run streamlit run src/mapsagent/replay/app.py
"""

from __future__ import annotations

import base64
import html
import io

import streamlit as st
from PIL import Image, ImageDraw

from mapsagent.replay.story import load_trip

st.set_page_config(page_title="Ferry Building to City Lights", layout="wide")
st.markdown(
    """
<style>
html, body, .stApp { font-size: 16px; }
.stApp { background:#0d1117; }
.stApp p, .stApp span, .stApp label, .stApp div, .stApp li { color:#f3f1ec; }
.block-container { padding-top: 2.2rem; padding-bottom: 4rem; max-width: 1680px; }
.page { font-size: 34px; font-weight: 600; line-height: 1.25; margin: 0 0 .4rem 0; }
.title { font-size: 30px; font-weight: 600; line-height: 1.25; margin: 2.2rem 0 .35rem 0; }
.ask { font-size: 18px; line-height: 1.5; margin: 0 0 1rem 0; }
.lane-h { font-size: 20px; font-weight: 600; margin: 0; }
.outcome { font-size: 15px; color: #c9d1d9; margin: .25rem 0 0 0; }
.kicker { color: #c9d1d9; font-size: 15px; letter-spacing: .04em; margin: .15rem 0 .2rem 0; }
.action { font-size: 15px; font-weight: 600; line-height: 1.35; margin: .4rem 0 .35rem 0;
  width: 200px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.chart { margin: 0 0 .55rem 0; width: 200px; }
.bars { margin-top: .15rem; }
.bar { margin-bottom: .45rem; }
.bar-lab { display: flex; justify-content: space-between; gap: .6rem; font-size: 15px; line-height: 1.35; }
.bar-lab span:first-child { overflow-wrap: anywhere; }
.bar-lab span:last-child { color: #c9d1d9; font-variant-numeric: tabular-nums; flex: none; }
.bar-track { height: 8px; background: #21262d; border-radius: 4px; margin-top: .2rem; overflow: hidden; }
.bar-fill { height: 100%; background: #5c6570; border-radius: 4px; }
.bar.picked .bar-fill { background: #79c0ff; }
.bar.picked .bar-lab span:first-child { font-weight: 600; }
.boxline { font-size: 15px; line-height: 1.4; margin: .1rem 0 .2rem 0; width: 200px; }
.boxline b { font-weight: 600; }
.note { color: #c9d1d9; font-size: 16px; line-height: 1.5; margin: 0 0 1rem 0; max-width: 48rem; }
.strip { display: grid; grid-template-rows: auto auto; grid-template-columns: 150px;
  grid-auto-columns: 214px; grid-auto-flow: column; column-gap: 16px; row-gap: 22px;
  overflow-x: auto; align-items: start; padding-bottom: 1.1rem; }
.who { position: sticky; left: 0; z-index: 2; background: #0d1117; align-self: start; padding-top: .4rem; }
img.phone { width: 200px; height: auto; display: block; border-radius: 16px; }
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
VISION_RUN = "20261203T115202-structured_llm-dev-ferry-citylights"
JEV_RUN = "20261203T115438-jev_choice-dev-ferry-citylights"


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


def card(frame: dict | None, jev: bool) -> str:
    if frame is None:
        return "<div class='card'></div>"
    blob = phone_jpeg(
        str(frame["image"]),
        frame.get("x_pt"),
        frame.get("y_pt"),
        frame.get("kind") or "",
        frame.get("direction"),
        frame.get("box_rect"),
    )
    src = base64.b64encode(blob).decode("ascii")
    action = f"{frame['index']}. {frame['headline']}"
    body = f"<img class='phone' width='200' alt='{esc(action)}' src='data:image/jpeg;base64,{src}'>"
    body += f"<div class='action' title='{esc(action)}'>{esc(action)}</div>"
    if jev:
        body += bars_html(frame.get("bars") or [])
        body += box_html(frame.get("box"))
    return f"<div class='card'>{body}</div>"


def who(name: str, outcome: str) -> str:
    return f"<div class='who'><div class='lane-h'>{esc(name)}</div><div class='outcome'>{esc(outcome)}</div></div>"


def _turn_named(trip: dict | None, goal: str) -> dict | None:
    if not trip:
        return None
    for turn in trip["turns"]:
        if turn["instruction"] == goal:
            return turn
    return None


def show_turn(title: str, goal: str, vision: dict | None, jev: dict | None) -> None:
    st.markdown(f"<div class='title'>{esc(title)}</div>", unsafe_allow_html=True)
    st.markdown(f"<div class='ask'>{esc(goal)}</div>", unsafe_allow_html=True)
    left = _turn_named(vision, goal)
    right = _turn_named(jev, goal)
    if left is None and right is None:
        st.markdown("<div class='note'>This part has not been saved.</div>", unsafe_allow_html=True)
        return
    count = max(len(left["frames"]) if left else 0, len(right["frames"]) if right else 0)
    cells = [
        who("Vision LLM", left["outcome"] if left else ""),
        who("Jev", right["outcome"] if right else ""),
    ]
    for index in range(count):
        vframes = left["frames"] if left else []
        jframes = right["frames"] if right else []
        cells.append(card(vframes[index] if index < len(vframes) else None, False))
        cells.append(card(jframes[index] if index < len(jframes) else None, True))
    st.markdown(f"<div class='strip'>{''.join(cells)}</div>", unsafe_allow_html=True)


vision = load_trip(VISION_RUN)
jev = load_trip(JEV_RUN)
st.markdown("<div class='page'>Ferry Building to City Lights</div>", unsafe_allow_html=True)
st.markdown(
    "<div class='note'>Both models were given the goal, the screenshot, and the same control list.</div>",
    unsafe_allow_html=True,
)
show_turn("Way there", WAY_THERE, vision, jev)
show_turn("Way back", WAY_BACK, vision, jev)
