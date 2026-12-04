"""Ferry Building to City Lights. Two horizontal rows, vision above Jev, for each part of the trip.

uv run streamlit run src/mapsagent/replay/app.py
"""

from __future__ import annotations

import base64
import html
import io
import json

import streamlit as st
from PIL import Image, ImageDraw

from mapsagent.replay.story import load_trip
from mapsagent.settings import ROOT

st.set_page_config(page_title="Jev for App Navigation", layout="wide")
st.markdown(
    """
<style>
html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stHeader"],
[data-testid="stToolbar"], [data-testid="stDecoration"], section.main, .block-container {
  background: #000000 !important; color: #ffffff !important;
}
.stApp, .stApp p, .stApp span, .stApp label, .stApp div, .stApp li, .stMarkdown,
[data-testid="stWidgetLabel"] p, [data-testid="stRadio"] label { color: #ffffff !important; }
.block-container { padding-top: 2.2rem; padding-bottom: 4rem; max-width: 1680px; }
.page { font-size: 34px; font-weight: 600; line-height: 1.25; margin: 0 0 .4rem 0; color: #ffffff; }
.title { font-size: 30px; font-weight: 600; line-height: 1.25; margin: 2.2rem 0 .35rem 0; color: #ffffff; }
.ask { font-size: 18px; line-height: 1.5; margin: 0 0 1rem 0; color: #ffffff; }
.lane-h { font-size: 20px; font-weight: 600; margin: 0; color: #ffffff; }
.outcome { font-size: 15px; color: #ffffff; margin: .25rem 0 0 0; }
.stApp div.outcome.pass { color: #3DDC97 !important; font-size: 28px; font-weight: 700; line-height: 1.15; }
.stApp div.outcome.fail { color: #FF3B30 !important; font-size: 28px; font-weight: 700; line-height: 1.15; }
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
.bar.picked .bar-lab span:first-child { font-weight: 600; }
.stApp div.prob-track { position: relative; height: 22px; margin-top: .2rem; border-radius: 4px;
  overflow: hidden; background-color: #000000 !important; }
.stApp div.prob-fill { position: absolute; left: 0; top: 0; bottom: 0; border-radius: 4px;
  min-width: 40px; overflow: hidden; }
.stApp div.prob-bg { position: absolute; inset: 0; }
.stApp div.prob-bg.chosen { background-color: #D55BB7 !important; opacity: 1 !important; }
.stApp div.prob-bg.other { background-color: #3B82F6 !important; opacity: 0.45 !important; }
.stApp span.prob-num { position: relative; z-index: 1; display: block; padding: 1px 6px;
  color: #ffffff !important; font-size: 13px; font-weight: 700; line-height: 20px; }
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
.tname { height: 34px; display: flex; align-items: center; font-size: 16px; font-weight: 600; color: #ffffff; }
.tscroll { overflow-x: auto; flex: 1; min-width: 0; }
.ttrack { display: flex; align-items: flex-end; height: 34px; margin-bottom: 8px; }
.ttrack:last-child { margin-bottom: 0; }
.stApp div.seg { flex: none; height: 34px; box-sizing: border-box; color: #ffffff !important;
  background: transparent !important; border: none; padding: 0 0 0 0; overflow: hidden; display: flex;
  flex-direction: column; justify-content: flex-end; }
.stApp div.seg .num, .stApp div.seg .sec { color: #ffffff !important; font-size: 12px; line-height: 1.15; white-space: nowrap; }
.seg .num { font-weight: 700; }
.stApp div.seg-line { height: 3px; width: 100%; background: #ffffff !important; margin-top: 3px; }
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
            picked = bool(alt.get("picked"))
            tone = "chosen" if picked else "other"
            cls = "bar picked" if picked else "bar"
            width = max(0.0, min(float(alt["probability"]), 1.0)) * 100
            prob = f"{float(alt['probability']):.2f}"
            rows.append(
                f"<div class='{cls}'><div class='bar-lab'><span>{esc(alt['label'])}</span></div>"
                f"<div class='prob-track'>"
                f"<div class='prob-fill' style='width:{width:.1f}%'>"
                f"<div class='prob-bg {tone}'></div>"
                f"<span class='prob-num'>{prob}</span></div></div></div>"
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
    labeled = [("GPT-6.2 Sol", vision_frames), ("Jev", jev_frames)]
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
            shown = _seconds(float(latency))
            if frame.get("box_s") is not None:
                shown = f"{shown} · Box"
            label = f"{frame['index']} · {shown}"
            parts.append(
                f"<div class='seg' style='width:{width:.2f}px;background:transparent !important;color:#ffffff !important'"
                f" title='{esc(label)}'>"
                f"<div class='num' style='color:#ffffff !important'>{esc(frame['index'])}</div>"
                f"<div class='sec' style='color:#ffffff !important'>{esc(shown)}</div>"
                f"<div class='seg-line' style='background-color:#ffffff !important'></div></div>"
            )
        tracks.append(f"<div class='ttrack'>{''.join(parts)}</div>")
    return (
        "<div class='timeline'>"
        f"<div class='tnames'>{''.join(names)}</div>"
        f"<div class='tscroll'>{''.join(tracks)}</div></div>"
    )


def who(name: str, outcome: str) -> str:
    word = outcome.strip().lower()
    if word in {"pass", "passed"}:
        klass = "outcome pass"
    elif word in {"fail", "failed"}:
        klass = "outcome fail"
    else:
        klass = "outcome"
    return f"<div class='who'><div class='lane-h'>{esc(name)}</div><div class='{klass}'>{esc(outcome)}</div></div>"


def _turn_named(trip: dict | None, goal: str) -> dict | None:
    if not trip:
        return None
    for turn in trip["turns"]:
        if turn["instruction"] == goal:
            return turn
    return None


def show_turn(title: str, goal: str, vision: dict | None, jev: dict | None) -> None:
    if title:
        st.markdown(f"<div class='title'>{esc(title)}</div>", unsafe_allow_html=True)
    if goal and title:
        st.markdown(f"<div class='ask'>{esc(goal)}</div>", unsafe_allow_html=True)
    left = _turn_named(vision, goal)
    right = _turn_named(jev, goal)
    if left is None and right is None:
        st.markdown("<div class='note'>This part has not been saved.</div>", unsafe_allow_html=True)
        return
    count = max(len(left["frames"]) if left else 0, len(right["frames"]) if right else 0)
    cells = [
        who("GPT-6.2 Sol", left["outcome"] if left else ""),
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


def _live_choice_bars(step: dict) -> list[dict]:
    probabilities = step.get("probabilities") or {}
    if not probabilities:
        return []
    order = [
        "look at the screen for what the request needs",
        "scroll up",
        "scroll down",
        "done",
        "stuck",
    ]
    labels = order + [name for name in probabilities if name not in order]
    rows = []
    for label in labels:
        if label not in probabilities and label not in order:
            continue
        rows.append(
            {
                "label": label,
                "probability": float(probabilities.get(label, 0.0)),
                "picked": step.get("choice") == label,
            }
        )
    return [{"question": "action", "rows": rows}]


def _live_frame(step: dict, jev: bool) -> dict | None:
    image = ROOT / step["screenshot"]
    if not image.exists():
        return None
    kind = step.get("action") or ""
    box = step.get("box") or None
    rect = None
    if jev and box and box.get("accepted") and box.get("rect_pt"):
        rect = tuple(box["rect_pt"])
    gesture = kind
    if kind == "scroll up":
        gesture = "swipe"
    elif kind == "scroll down":
        gesture = "swipe"
    headline = step.get("choice") if jev else kind
    if not jev and kind == "swipe" and step.get("direction"):
        headline = f"swipe {step['direction']}"
    elif not jev and kind == "type" and step.get("text"):
        headline = f"type {step['text']}"
    frame = {
        "image": image,
        "index": step["step"],
        "headline": headline or kind,
        "kind": gesture,
        "direction": step.get("direction"),
        "x_pt": step.get("x_pt"),
        "y_pt": step.get("y_pt"),
        "box_rect": rect,
        "latency_s": step.get("latency_s"),
        "bars": _live_choice_bars(step) if jev else [],
        "box": None,
    }
    if jev and box:
        frame["box"] = {
            "confidence": box.get("confidence"),
            "visible_probability": box.get("visible"),
            "target_description": "accepted" if box.get("accepted") else "rejected",
        }
        if box.get("latency_s") is not None:
            frame["box_s"] = box["latency_s"]
    return frame


def show_live() -> None:
    path = ROOT / "results" / "no_tree_way_there_live.json"
    st.markdown("<div class='title'>On the phone</div>", unsafe_allow_html=True)
    if not path.exists():
        st.markdown("<div class='note'>The phone frames are not on disk yet.</div>", unsafe_allow_html=True)
        return
    payload = json.loads(path.read_text())
    goal = payload.get("goal") or WAY_THERE
    st.markdown(f"<div class='ask'>{esc(goal)}</div>", unsafe_allow_html=True)
    models = payload.get("models") or {}
    gpt = models.get("gpt-6.2-sol") or {}
    jev_block = models.get("jev") or {}
    gpt_frames = [frame for step in gpt.get("steps") or [] if (frame := _live_frame(step, False))]
    jev_frames = [frame for step in jev_block.get("steps") or [] if (frame := _live_frame(step, True))]
    if not gpt_frames and not jev_frames:
        note = payload.get("error") or "No phone frames were captured."
        st.markdown(f"<div class='note'>{esc(note)}</div>", unsafe_allow_html=True)
        return

    def outcome(block: dict) -> str:
        if block.get("error") and not block.get("steps"):
            return "Did not start"
        appeared = block.get("walking_directions")
        if appeared is True:
            return "Walking directions"
        if appeared is False:
            return "No walking directions"
        return block.get("status") or ""

    count = max(len(gpt_frames), len(jev_frames))
    cells = [who("GPT-6.2 Sol", outcome(gpt)), who("Jev", outcome(jev_block))]
    for index in range(count):
        cells.append(card(gpt_frames[index] if index < len(gpt_frames) else None, False))
        cells.append(card(jev_frames[index] if index < len(jev_frames) else None, True))
    st.markdown(f"<div class='strip'>{''.join(cells)}</div>", unsafe_allow_html=True)
    bar = timeline(gpt_frames, jev_frames)
    if bar:
        st.markdown(bar, unsafe_allow_html=True)


RACE = ROOT / "recordings" / "way-there-side-by-side.mp4"

vision = load_trip(VISION_RUN)
jev = load_trip(JEV_RUN)
GOAL = "User goal: I'm at the Ferry Building in San Francisco. Show me walking directions to City Lights Bookstore."
st.markdown("<div class='page'>Jev for App Navigation</div>", unsafe_allow_html=True)
st.markdown(f"<div class='ask'>{esc(GOAL)}</div>", unsafe_allow_html=True)
view = st.radio("View", ["Play", "Frames"], horizontal=True, label_visibility="visible")
if view == "Play":
    if RACE.exists():
        st.video(RACE.read_bytes())
    else:
        st.markdown("<div class='note'>The filmed race video is not on disk yet.</div>", unsafe_allow_html=True)
    show_live()
else:
    show_turn("", WAY_THERE, vision, jev)
    show_turn("Way back", WAY_BACK, vision, jev)

