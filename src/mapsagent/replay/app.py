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
html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stHeader"],
[data-testid="stToolbar"], [data-testid="stDecoration"], section.main, .block-container {
  background: #000000 !important; color: #ffffff !important;
}
.stApp, .stApp p, .stApp span, .stApp label, .stApp div, .stApp li, .stMarkdown { color: #ffffff; }
.block-container { padding-top: 2.2rem; padding-bottom: 4rem; max-width: 1680px; }
.page { font-size: 34px; font-weight: 600; line-height: 1.25; margin: 0 0 .4rem 0; color: #ffffff; }
.title { font-size: 30px; font-weight: 600; line-height: 1.25; margin: 2.2rem 0 .35rem 0; color: #ffffff; }
.ask { font-size: 18px; line-height: 1.5; margin: 0 0 1rem 0; color: #ffffff; }
.lane-h { font-size: 20px; font-weight: 600; margin: 0; color: #ffffff; }
.outcome { font-size: 15px; color: #ffffff; margin: .25rem 0 0 0; }
.kicker { color: #ffffff; font-size: 15px; letter-spacing: .04em; margin: .15rem 0 .2rem 0; }
.action { font-size: 15px; font-weight: 600; line-height: 1.35; margin: .4rem 0 .35rem 0; color: #ffffff;
  width: 200px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.chart { margin: 0 0 .55rem 0; width: 200px; }
.bars { margin-top: .15rem; }
.bar { margin-bottom: .45rem; }
.bar-lab { display: flex; justify-content: space-between; gap: .6rem; font-size: 15px;
  line-height: 1.35; color: #ffffff; }
.bar-lab span { color: #ffffff; }
.bar-lab span:first-child { overflow-wrap: anywhere; }
.bar-lab span:last-child { font-variant-numeric: tabular-nums; flex: none; }
.bar-track { height: 8px; background: #333333; border-radius: 4px; margin-top: .2rem; overflow: hidden; }
.bar-fill { height: 100%; background: #9a9a9a; border-radius: 4px; }
.bar.picked .bar-fill { background: #ffffff; }
.bar.picked .bar-lab span:first-child { font-weight: 600; }
.boxline { font-size: 15px; line-height: 1.4; margin: .35rem 0 .2rem 0; width: 200px; color: #ffffff;
  white-space: normal; overflow-wrap: anywhere; }
.boxline b { font-weight: 700; }
.boxscore { color: #ffffff; font-variant-numeric: tabular-nums; margin-top: .15rem; }
.note { color: #ffffff; font-size: 16px; line-height: 1.5; margin: 0 0 1rem 0; max-width: 48rem; }
.strip { display: grid; grid-template-rows: auto auto; grid-template-columns: 150px;
  grid-auto-columns: 214px; grid-auto-flow: column; column-gap: 16px; row-gap: 22px;
  overflow-x: auto; align-items: start; padding-bottom: 1.1rem; }
.who { position: sticky; left: 0; z-index: 2; background: #000000; align-self: start; padding-top: .4rem; }
img.phone { width: 200px; height: auto; display: block; border-radius: 16px; }
.timeline { display: flex; gap: 16px; align-items: stretch; margin: .2rem 0 1.4rem 0; }
.tnames { width: 150px; flex: none; display: flex; flex-direction: column; gap: 8px; }
.tname { height: 52px; display: flex; align-items: center; font-size: 16px; font-weight: 600; color: #ffffff; }
.tscroll { overflow-x: auto; flex: 1; min-width: 0; }
.ttrack { display: flex; height: 52px; margin-bottom: 8px; }
.ttrack:last-child { margin-bottom: 0; }
.seg { flex: none; height: 52px; box-sizing: border-box; background: #ffffff; color: #000000;
  border-right: 2px solid #000000; padding: 4px 6px; overflow: hidden; display: flex;
  flex-direction: column; justify-content: center; }
.seg .num, .seg .sec { color: #000000; font-size: 13px; line-height: 1.2; white-space: nowrap; }
.seg .num { font-weight: 700; }
.seg-meter { display: flex; height: 6px; margin-top: 3px; background: #ffffff; }
.seg-meter i { display: block; height: 100%; background: #000000; }
.seg-meter i.box { background: #1a6cff; }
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
JEV_RUN = "20261203T124713-jev-dev-ferry-citylights"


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
    description = esc(box.get("target_description") or "")
    scores = esc(" · ".join(parts))
    score = f"<div class='boxscore'>{scores}</div>" if scores else ""
    return f"<div class='boxline'><b>Box</b> {description}{score}</div>"


def card(frame: dict | None, jev: bool) -> str:
    if frame is None:
        return "<div class='card'></div>"
    x_pt, y_pt = frame.get("x_pt"), frame.get("y_pt")
    kind = frame.get("kind") or ""
    box = frame.get("box_rect")
    if box is not None:
        x_pt = box[0] + box[2] / 2
        y_pt = box[1] + box[3] / 2
        if kind != "swipe":
            kind = "tap"
    blob = phone_jpeg(
        str(frame["image"]),
        x_pt,
        y_pt,
        kind,
        frame.get("direction"),
        box,
    )
    src = base64.b64encode(blob).decode("ascii")
    action = f"{frame['index']}. {frame['headline']}"
    body = f"<img class='phone' width='200' alt='{esc(action)}' src='data:image/jpeg;base64,{src}'>"
    body += f"<div class='action' title='{esc(action)}'>{esc(action)}</div>"
    if jev:
        body += bars_html(frame.get("bars") or [])
        body += box_html(frame.get("box"))
    return f"<div class='card'>{body}</div>"


def _seconds(value: float) -> str:
    return f"{value:.2f}s"


def timeline(vision_frames: list[dict], jev_frames: list[dict]) -> str:
    """Two tracks on one scale. Segment width is that step's recorded model-call time."""
    labeled = [("Vision LLM", vision_frames), ("Jev", jev_frames)]
    recorded = [
        float(frame["latency_s"])
        for _, frames in labeled
        for frame in frames
        if frame.get("latency_s") is not None
    ]
    if not recorded:
        return ""
    smallest = min(recorded)
    scale = (78.0 / smallest) if smallest > 0 else 78.0
    names = []
    tracks = []
    for name, frames in labeled:
        names.append(f"<div class='tname'>{esc(name)}</div>")
        parts = []
        for frame in frames:
            latency = frame.get("latency_s")
            if latency is None:
                continue
            width = float(latency) * scale
            box_s = frame.get("box_s")
            label = f"{frame['index']} · {_seconds(float(latency))}"
            meter = ""
            if box_s is not None and float(latency) > 0:
                label = f"{label} · Box"
                share = max(0.0, min(float(box_s) / float(latency), 1.0)) * 100
                meter = (
                    "<div class='seg-meter'>"
                    f"<i style='width:{100 - share:.2f}%'></i>"
                    f"<i class='box' style='width:{share:.2f}%'></i></div>"
                )
            parts.append(
                f"<div class='seg' style='width:{width:.2f}px' title='{esc(label)}'>"
                f"<div class='num'>{esc(frame['index'])}</div>"
                f"<div class='sec'>{esc(label.split(' · ', 1)[1])}</div>{meter}</div>"
            )
        tracks.append(f"<div class='ttrack'>{''.join(parts)}</div>")
    return (
        "<div class='timeline'>"
        f"<div class='tnames'>{''.join(names)}</div>"
        f"<div class='tscroll'>{''.join(tracks)}</div></div>"
    )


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
    vframes = left["frames"] if left else []
    jframes = right["frames"] if right else []
    bar = timeline(vframes, jframes)
    if bar:
        st.markdown(bar, unsafe_allow_html=True)


vision = load_trip(VISION_RUN)
jev = load_trip(JEV_RUN)
st.markdown("<div class='page'>Ferry Building to City Lights</div>", unsafe_allow_html=True)
st.markdown(
    "<div class='note'>Jev may call Box when a chosen tap is below 0.35.</div>",
    unsafe_allow_html=True,
)
show_turn("Way there", WAY_THERE, vision, jev)
show_turn("Way back", WAY_BACK, vision, jev)
