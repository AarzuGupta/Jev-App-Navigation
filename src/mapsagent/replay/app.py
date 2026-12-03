"""One walkthrough. Both models saw the same goal, the same screenshot, and the same control list.

uv run streamlit run src/mapsagent/replay/app.py
"""

from __future__ import annotations

import html
import io
import json
from pathlib import Path

import streamlit as st
from PIL import Image, ImageDraw

from mapsagent.replay.render import _font
from mapsagent.settings import ROOT

st.set_page_config(page_title="Same input, two models", layout="wide")
st.markdown(
    """
<style>
html, body, .stApp { font-size: 17px; }
.stApp { background:#0d1117; }
.stApp p, .stApp span, .stApp label, .stApp div, .stApp li { color:#f3f1ec; }
.block-container { padding-top: 2.4rem; padding-bottom: 4rem; max-width: 1680px; }
.kicker { color:#c9d1d9; font-size:15px; letter-spacing:.08em; text-transform:uppercase; margin:0 0 .45rem 0; }
.title { font-size:34px; font-weight:600; line-height:1.25; margin:2.2rem 0 .5rem 0; color:#f3f1ec; }
.page { font-size:34px; font-weight:600; line-height:1.25; margin:0 0 .5rem 0; color:#f3f1ec; }
.task { font-size:18px; line-height:1.55; margin:0 0 1.2rem 0; max-width:48rem; color:#f3f1ec; }
.ask { font-size:24px; font-weight:600; line-height:1.4; margin:0 0 1.6rem 0; color:#f3f1ec; }
.lane-h { font-size:22px; font-weight:600; margin:0 0 .2rem 0; color:#f3f1ec; }
.lane-sub { color:#c9d1d9; font-size:16px; margin:0 0 .8rem 0; line-height:1.5; }
.action { font-size:22px; font-weight:600; line-height:1.4; margin:0 0 1.15rem 0; overflow-wrap:anywhere; }
.fact { margin:0 0 1.05rem 0; }
.fact .k { color:#c9d1d9; font-size:15px; margin-bottom:.2rem; }
.fact .v { font-size:17px; line-height:1.5; overflow-wrap:anywhere; }
.note { color:#c9d1d9; font-size:15px; line-height:1.45; margin:.55rem 0 0 0; }
.hit { color:#7ee2a8; font-weight:600; } .miss { color:#ffa198; font-weight:600; }
.chart { margin:0 0 1.3rem 0; }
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
.callout { border-left:3px solid #79c0ff; background:#161b22; padding:1rem 1.2rem; border-radius:4px;
  font-size:17px; line-height:1.55; }
</style>
""",
    unsafe_allow_html=True,
)

POINT = (255, 214, 10)
CHOSEN = (88, 166, 255)
QUESTIONS = {"kind": "Kind of action", "target": "Control to tap", "field": "Field", "text": "Words"}


def esc(value) -> str:
    return html.escape(str(value))


def fact(label: str, value: str, raw: bool = False) -> str:
    shown = value if raw else esc(value)
    return f"<div class='fact'><div class='k'>{esc(label)}</div><div class='v'>{shown}</div></div>"


def png(img: Image.Image) -> bytes:
    img = img.copy()
    img.thumbnail((560, 1220))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    return buf.getvalue()


WAY_THERE = "I'm at the Ferry Building in San Francisco. Show me walking directions to City Lights Bookstore."
WAY_BACK = "Change of plans. Show me the walk back."


def load_sections() -> dict[str, dict]:
    root = ROOT / "walkthrough" / "results"
    files = sorted(root.glob("*/results.json")) if root.exists() else []
    found: dict[str, dict] = {}
    for path in files:
        data = json.loads(path.read_text())
        key = data.get("section")
        if key not in {"way_there", "way_back"}:
            key = "way_back" if data.get("goal") == WAY_BACK else "way_there" if data.get("goal") == WAY_THERE else ""
        if key:
            found[key] = data
    return found


def draw(frame: Path, row: dict) -> Image.Image:
    img = Image.open(frame).convert("RGB")
    d = ImageDraw.Draw(img, "RGBA")
    scale = img.width / 400
    point = row.get("point_px")
    if point:
        cx, cy, rad = point[0], point[1], 10 * scale
        d.ellipse((cx - rad * 1.9, cy - rad * 1.9, cx + rad * 1.9, cy + rad * 1.9), outline=POINT, width=4)
        d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=(*POINT, 235))
    box = row.get("box") if isinstance(row.get("box"), dict) else None
    if box and box.get("box_px"):
        x, y, w, h = box["box_px"]
        font = _font(int(16 * scale))
        d.rectangle((x, y, x + w, y + h), outline=CHOSEN, width=max(int(3 * scale), 3))
        d.text((x, max(0, y - 22 * scale)), "Box", fill=CHOSEN, font=font)
    return img


def bars(choices: list[dict]) -> str:
    blocks = []
    for ch in choices:
        top = [alt for alt in ch.get("top") or [] if alt.get("probability") is not None]
        if not top:
            continue
        rows = []
        for alt in top:
            width = max(0.0, min(float(alt["probability"]), 1.0)) * 100
            picked = alt.get("option") == ch.get("choice")
            cls = "bar picked" if picked else "bar"
            label = str(alt.get("label") or alt.get("option") or "")
            if "Coit Tower" in label:
                continue
            rows.append(
                f"<div class='{cls}'>"
                f"<div class='bar-lab'><span>{esc(label)}</span>"
                f"<span>{float(alt['probability']):.2f}</span></div>"
                f"<div class='bar-track'><div class='bar-fill' style='width:{width:.1f}%'></div></div>"
                "</div>"
            )
        title = QUESTIONS.get(ch.get("question", ""), ch.get("question", ""))
        blocks.append(
            f"<div class='chart'><div class='kicker'>{esc(title)}</div><div class='bars'>{''.join(rows)}</div></div>"
        )
    return "".join(blocks)


def decision(row: dict, way_back: bool) -> str:
    action = row.get("action") or {}
    body = f"<div class='action'>{esc(action.get('label') or 'No action')}</div>"
    body += fact("Latency", f"{row['latency_s']:.2f} s")
    cost = row.get("cost_usd")
    body += fact("Estimated cost", f"${cost:.5f}" if cost is not None else "unknown")
    judgment = row.get("judgment") or {}
    if way_back:
        word = "Would reverse the route" if judgment.get("correct") else "Would not reverse the route"
    else:
        if judgment.get("correct"):
            word = "Moves toward walking directions"
        else:
            word = "Does not move toward walking directions"
    tone = "hit" if judgment.get("correct") else "miss"
    body += fact("Judgment", f"<span class='{tone}'>{esc(word)}</span>", raw=True)
    if row.get("error"):
        body += fact("Error", row["error"])
    return body


def box_step(row: dict) -> str:
    box = row.get("box") if isinstance(row.get("box"), dict) else None
    if not box:
        return "<div class='kicker'>2. Box</div><div class='action'>Box was not called</div>"
    body = "<div class='kicker'>2. Box</div>"
    if box.get("confidence") is not None:
        body += fact("Box confidence", f"{float(box['confidence']):.2f}")
    if box.get("visible_probability") is not None:
        body += fact("Visible", f"{float(box['visible_probability']):.2f}")
    return body


def column(name: str, model: str, frame: Path, row: dict, way_back: bool, jev: bool) -> None:
    st.markdown(
        f"<div class='lane-h'>{esc(name)}</div><div class='lane-sub'>{esc(model)}</div>",
        unsafe_allow_html=True,
    )
    st.image(png(draw(frame, row if not jev else {**row, "box": None})), width="stretch")
    if jev:
        st.markdown("<div class='kicker'>1. Choice</div>", unsafe_allow_html=True)
        chart = bars(row.get("choices") or [])
        if chart:
            st.markdown(chart, unsafe_allow_html=True)
        st.markdown(decision(row, way_back), unsafe_allow_html=True)
        st.markdown(box_step(row), unsafe_allow_html=True)
        if isinstance(row.get("box"), dict) and row["box"].get("box_px"):
            st.image(png(draw(frame, row)), width="stretch")
    else:
        st.markdown(decision(row, way_back), unsafe_allow_html=True)


def section(title: str, data: dict | None, way_back: bool) -> None:
    st.markdown(f"<div class='title'>{esc(title)}</div>", unsafe_allow_html=True)
    if not data:
        st.markdown("<div class='callout'>This part has not been run yet.</div>", unsafe_allow_html=True)
        return
    st.markdown(f"<div class='ask'>{esc(data['goal'])}</div>", unsafe_allow_html=True)
    frame = ROOT / data["frame"]
    left, right = st.columns(2, gap="large", vertical_alignment="top")
    with left:
        column("Vision LLM", data["models"]["vision"], frame, data["vision"], way_back, False)
    with right:
        column("Jev", data["models"]["jev"], frame, data["jev"], way_back, True)


sections = load_sections()
st.markdown("<div class='page'>Ferry Building to City Lights</div>", unsafe_allow_html=True)
st.markdown(
    "<div class='task'>Each section gives both models the same goal, the same screenshot, and the same control list. "
    "The judgment was applied after they answered.</div>",
    unsafe_allow_html=True,
)
section("Way there", sections.get("way_there"), False)
section("Way back", sections.get("way_back"), True)
