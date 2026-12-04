"""FIXTURES ONLY. A tiny fake Maps device and scripted (non-model) agents for offline tests and replay-UI work.

Nothing here is a measurement. Fixture runs have meta.mode == "fixture", every frame carries a FIXTURE
watermark, and the scripted agents produce no probabilities, confidences, or Box predictions.
The XML mimics the shape of XCUITest page source; it is NOT captured from Apple Maps.
"""

from __future__ import annotations

import io
import time
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import quoteattr

from PIL import Image, ImageDraw

from .trace.schema import Action

W, H, SCALE = 393.0, 852.0, 2
CATALOG = [
    "City Lights Bookstore",
    "City Lights Cafe",
    "Ferry Building",
    "Ferry Building Farmers Market",
    "Coit Tower",
    "Pier 39",
]
SWAP_RECT = (340.0, 196.0, 36.0, 36.0)  # unlabeled icon: invisible to the accessibility filter
MODES = ["Drive", "Walk", "Transit", "Cycle"]


@dataclass
class FakeMaps:
    screen: str = "home"
    query: str = ""
    place: str = ""
    origin: str = "My Location"
    dest: str = ""
    mode: str = "Drive"
    elements: list = field(default_factory=list)

    # ---- rendering ---------------------------------------------------------
    def _el(self, t, label, x, y, w, h, value="", selected=None, placeholder=""):
        self.elements.append((t, label, x, y, w, h, value, selected, placeholder))

    def build(self):
        self.elements = []
        if self.screen == "home":
            self._el("SearchField", "Search Maps", 16, 600, 361, 44, placeholder="Search Maps", value="Search Maps")
        elif self.screen == "search":
            self._el("SearchField", "Search Maps", 16, 60, 361, 44, value=self.query, placeholder="Search Maps")
            q = self.query.lower().split()
            hits = [p for p in CATALOG if q and all(w in p.lower() for w in q)][:4]
            for i, p in enumerate(hits):
                self._el("Cell", p, 0, 120 + 60 * i, W, 56)
            self._el("Keyboard", "", 0, 560, W, 292)
            self._el("Button", "search", 290, 800, 100, 44)
        elif self.screen == "place":
            self._el("StaticText", self.place, 16, 520, 300, 30)
            self._el("Button", "Close", 340, 520, 36, 36)
            self._el("Button", "Directions", 16, 600, 170, 50)
        elif self.screen == "directions":
            for i, m in enumerate(MODES):
                self._el("Button", m, 16 + 90 * i, 120, 80, 40, selected=(m == self.mode))
            self._el("Button", self.origin, 16, 180, 310, 36)
            self._el("Button", self.dest, 16, 222, 310, 36)
            self._el("Button", "", *SWAP_RECT)
            self._el("StaticText", "17 min" if self.mode == "Walk" else "6 min", 16, 300, 120, 30)
            self._el("StaticText", "1.0 mi", 140, 300, 80, 30)
            self._el("Button", "GO", 300, 296, 70, 40)
            self._el("Button", "Close", 340, 70, 36, 36)

    def xml(self) -> str:
        self.build()
        parts = [
            f'<XCUIElementTypeApplication type="XCUIElementTypeApplication" name="Maps" label="Maps" '
            f'enabled="true" visible="true" accessible="false" x="0" y="0" width="{W:.0f}" height="{H:.0f}">'
        ]
        for t, label, x, y, w, h, value, selected, ph in self.elements:
            attrs = (
                f'type="XCUIElementType{t}" name={quoteattr(label)} label={quoteattr(label)} '
                f'value={quoteattr(value)} enabled="true" visible="true" accessible="true" '
                f'x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}"'
            )
            if selected is not None:
                attrs += f' selected="{str(selected).lower()}"'
            if ph:
                attrs += f" placeholderValue={quoteattr(ph)}"
            parts.append(f"<XCUIElementType{t} {attrs}/>")
        parts.append("</XCUIElementTypeApplication>")
        return "".join(parts)

    def png(self) -> bytes:
        self.build()
        img = Image.new("RGB", (int(W * SCALE), int(H * SCALE)), (226, 234, 222))
        d = ImageDraw.Draw(img)
        s = SCALE
        if self.screen == "directions":
            d.line(
                [(120 * s, 700 * s), (180 * s, 560 * s), (260 * s, 520 * s), (300 * s, 420 * s)],
                fill=(40, 120, 255),
                width=int(8 * s),
            )
        for t, label, x, y, w, h, value, selected, _ in self.elements:
            box = (x * s, y * s, (x + w) * s, (y + h) * s)
            fill = {"Keyboard": (200, 203, 210), "Cell": (250, 250, 250), "SearchField": (236, 236, 240)}.get(
                t, (255, 255, 255) if t == "Button" else None
            )
            if selected:
                fill = (40, 120, 255)
            if fill:
                d.rounded_rectangle(box, radius=10 * s, fill=fill)
            text = value or label
            if t == "Button" and not label and (x, y, w, h) == SWAP_RECT:
                d.text((box[0] + 8 * s, box[1] + 4 * s), "⇅", fill=(40, 120, 255), font_size=22 * s)
            elif text:
                d.text(
                    (box[0] + 8 * s, box[1] + 8 * s),
                    text,
                    fill=(255, 255, 255) if selected else (20, 20, 20),
                    font_size=15 * s,
                )
        d.text((10 * s, 10 * s), "FIXTURE - not Apple Maps", fill=(220, 0, 0), font_size=18 * s)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return buf.getvalue()

    # ---- input ---------------------------------------------------------------
    def tap(self, x: float, y: float) -> None:
        self.build()
        hit = None
        for t, label, ex, ey, ew, eh, *_ in reversed(self.elements):
            if ex <= x <= ex + ew and ey <= y <= ey + eh and t != "Keyboard":
                hit = (t, label, (ex, ey, ew, eh))
                break
        if hit is None:
            return
        t, label, rect = hit
        if self.screen == "home" and t == "SearchField":
            self.screen = "search"
        elif self.screen == "search" and t == "Cell":
            self.screen, self.place = "place", label
        elif self.screen == "place" and label == "Directions":
            self.screen, self.dest, self.origin, self.mode = "directions", self.place, "My Location", "Drive"
        elif self.screen in {"place", "directions"} and label == "Close":
            self.screen = "home"
        elif self.screen == "directions" and label in MODES:
            self.mode = label
        elif self.screen == "directions" and rect == SWAP_RECT:
            self.origin, self.dest = self.dest, self.origin

    def type(self, text: str) -> None:
        if self.screen == "search":
            self.query = text


class FakeDevice:
    """Implements the Device protocol over FakeMaps."""

    def __init__(self):
        self.maps = FakeMaps()

    def screenshot_png(self) -> bytes:
        return self.maps.png()

    def page_source(self) -> str:
        return self.maps.xml()

    def window_size(self):
        return (W, H)

    def tap(self, x, y):
        self.maps.tap(x, y)

    def long_press(self, x, y, duration=1.0):
        pass

    def double_tap(self, x, y):
        pass

    def type_text(self, text):
        self.maps.type(text)

    def swipe(self, direction, x=None, y=None):
        pass

    def drag(self, x, y, direction, distance=120.0):
        pass

    def hide_keyboard(self):
        pass

    def portrait(self):
        pass

    def activate(self):
        pass

    def info(self):
        return {"fixture": True, "window_pt": (W, H)}


class ScriptedAgent:
    """Follows a fixed script against labels. NOT a model: exists to exercise the loop, grader and replay."""

    def __init__(self, name: str, script: list[list[tuple]]):
        self.name = name
        self.script = script

    def decide(self, snap, ctx, store):
        from .agents.loop import Decision

        steps = self.script[ctx.turn_idx]
        i = len([h for h in ctx.history if h.startswith(f"[t{ctx.turn_idx + 1}]")])
        dec = Decision(action=Action(kind="finish", label="finish"), flags=["FIXTURE"])
        if i >= len(steps):
            return dec
        op, arg = steps[i]
        obs = snap.obs
        if op == "tap_label":
            c = next(c for c in obs.controls if c.label == arg or arg in c.label)
            x, y = c.center
            if self.name == "jev":
                dec.rects.append(c.ax_rect())
            dec.action = Action(
                kind="tap",
                x_pt=x,
                y_pt=y,
                target_id=c.id if self.name == "jev" else None,
                label=f"[t{ctx.turn_idx + 1}] tap '{c.label}'",
            )
        elif op == "tap_xy":
            dec.action = Action(kind="tap", x_pt=arg[0], y_pt=arg[1], label=f"[t{ctx.turn_idx + 1}] tap {arg}")
        elif op == "type":
            dec.action = Action(kind="type_text", text=arg, label=f"[t{ctx.turn_idx + 1}] type '{arg}'")
        return dec


def make_fixture_runs(out: Path) -> list[Path]:
    from .agents.common import Limits
    from .agents.loop import run_turn
    from .device.executor import Executor
    from .grader.review import grade_run
    from .harness import config_hashes
    from .trace.schema import RunMeta
    from .trace.store import RunStore

    journey = {
        "id": "dev-ferry-citylights",
        "split": "development",
        "turns": [
            "I'm at the Ferry Building in San Francisco. Show me walking directions to City Lights Bookstore.",
            "Change of plans. Show me the walk back.",
        ],
    }
    swap = (SWAP_RECT[0] + SWAP_RECT[2] / 2, SWAP_RECT[1] + SWAP_RECT[3] / 2)
    outbound = [
        ("tap_label", "Search Maps"),
        ("type", "City Lights Bookstore"),
        ("tap_label", "City Lights Bookstore"),
        ("tap_label", "Directions"),
        ("tap_label", "Walk"),
    ]
    scripts = {
        "jev": [outbound, [("tap_xy", swap)]],
        "baseline": [outbound, []],  # declares finish without reversing: exercises the false-finish path
    }
    made = []
    for name, script in scripts.items():
        run_id = f"FIXTURE-{time.strftime('%Y%m%dT%H%M%S')}-{name}"
        store = RunStore(out / run_id)
        dev = FakeDevice()
        store.write_meta(
            RunMeta(
                run_id=run_id,
                agent=name,
                journey_id=journey["id"],
                split=journey["split"],
                mode="fixture",
                started_at=time.time(),
                models={name: "FIXTURE (scripted, no model)"},
                config_versions={"eval": "eval.v1"},
                config_hashes=config_hashes(),
                notes=["FIXTURE: scripted agent on a fake device. Not a measurement."],
            )
        )
        ex = Executor(dev, settle_poll_s=0.0, settle_max_s=0.0)
        agent = ScriptedAgent(name, script)
        history: list[str] = []
        turns = []
        snap = None
        for t in range(2):
            res, snap = run_turn(agent, ex, store, journey["turns"], t, history, Limits(), snap)
            turns.append(res)
        store.write_turns(turns)
        grade_run(store.root)
        made.append(store.root)
    return made
