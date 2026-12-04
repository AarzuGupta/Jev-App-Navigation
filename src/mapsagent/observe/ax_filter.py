"""Turn the raw iOS accessibility tree into a compact observation of visible controls.

Rules (generic; nothing here knows about any route or place):
- keep visible, on-screen, >= 4 pt controls of interactive roles, plus StaticText as context
- fold a cell's child texts into the cell's label when the cell has none (keeps "City Lights Booksellers"
  distinguishable from "City Lights Bookstore Annex" by their subtitles)
- drop children that only repeat their kept parent's label
- drop keyboard keys, keep keyboard buttons (Return/Search)
- give each control an id valid for THIS observation only, in reading order
- label duplicates with the controls beside them, and every control with its nearest labelled container
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import asdict, dataclass, field

from ..trace.schema import Rect
from .ax_raw import AxNode, parse

ROLE_MAP = {
    "Button": "button",
    "Cell": "cell",
    "TextField": "text_field",
    "SearchField": "search_field",
    "SegmentedControl": "segmented_control",
    "Switch": "switch",
    "Link": "link",
    "Tab": "tab",
    "StaticText": "text",
    "Image": "image",
    "Other": "other",
}
TAPPABLE = {"button", "cell", "text_field", "search_field", "switch", "link", "tab", "other", "image"}
FIELDS = {"text_field", "search_field"}
CONTAINER_SKIP = {"Application", "Window"}
MIN_SIZE = 4.0


@dataclass
class Control:
    id: str
    role: str
    label: str
    value: str = ""
    placeholder: str = ""
    selected: bool | None = None
    tappable: bool = True
    region: str = ""
    context: str = ""
    beside: list[str] = field(default_factory=list)
    rect: tuple[float, float, float, float] = (0, 0, 0, 0)  # x, y, w, h in points (accessibility tree)
    node_type: str = ""
    ax_name: str = ""  # element name, which may be an identifier rather than the accessibility label
    access_label: str = ""  # accessibility label attribute; empty when the element has none

    def ax_rect(self) -> Rect:
        x, y, w, h = self.rect
        return Rect(x=x, y=y, w=w, h=h, source="ax", label=self.label)

    @property
    def center(self) -> tuple[float, float]:
        x, y, w, h = self.rect
        return (x + w / 2, y + h / 2)

    def short(self) -> str:
        """Identity without position, used in action history: role, label, placeholder, value."""
        parts = [f"{self.role} '{self.label}'" if self.label else self.role]
        # A filled field's placeholder can name its role (Maps route rows: "From" / "To"), so keep both.
        if self.placeholder and self.placeholder not in {self.value, self.label}:
            parts.append(f"placeholder '{self.placeholder}'")
        if self.value:
            parts.append(f"value '{self.value}'")
        return " ".join(parts)

    def describe(self) -> str:
        """One-line description used as a Choice option."""
        parts = [self.short()]
        if self.selected:
            parts.append("selected")
        where = [self.region]
        if self.context:
            where.append(f"in '{self.context}'")
        if self.beside:
            where.append("beside " + ", ".join(repr(b) for b in self.beside))
        return f"{' '.join(parts)} ({'; '.join(w for w in where if w)})"

    def to_state(self) -> dict:
        d: dict = {"id": self.id, "role": self.role, "label": self.label, "where": self.region}
        if self.value:
            d["value"] = self.value
        if self.placeholder and self.placeholder not in {self.value, self.label}:
            d["placeholder"] = self.placeholder
        if self.selected and self.role in {"button", "segmented_control", "tab", "cell", "switch"}:
            d["selected"] = True
        if self.context:
            d["in"] = self.context
        if self.beside:
            d["beside"] = self.beside
        if not self.tappable:
            d["static"] = True
        return d


@dataclass
class Observation:
    controls: list[Control]
    window: tuple[float, float]
    keyboard_visible: bool
    stats: dict
    signature: str

    def by_id(self, cid: str) -> Control | None:
        return next((c for c in self.controls if c.id == cid), None)

    def tap_point(self, c: Control) -> tuple[float, float]:
        """A point inside `c` that is not inside a smaller tappable control nested in it (the centre of a
        container cell can land on a nested link, e.g. a search result's 'Featured in 4 Guides')."""
        x, y, w, h = c.rect
        nested = [
            o.ax_rect()
            for o in self.tappables
            if o.id != c.id
            and o.rect[2] * o.rect[3] < w * h
            and x <= o.rect[0]
            and y <= o.rect[1]
            and o.rect[0] + o.rect[2] <= x + w
            and o.rect[1] + o.rect[3] <= y + h
        ]
        cx, cy = c.center
        if not any(r.contains(cx, cy) for r in nested):
            return cx, cy
        candidates = [(x + w * fx, y + h * fy) for fy in (0.5, 0.25, 0.75, 0.1, 0.9) for fx in (0.5, 0.25, 0.75)]
        return next(((px, py) for px, py in candidates if not any(r.contains(px, py) for r in nested)), (cx, cy))

    @property
    def tappables(self) -> list[Control]:
        return [c for c in self.controls if c.tappable]

    @property
    def fields(self) -> list[Control]:
        return [c for c in self.controls if c.role in FIELDS]

    def to_state(self) -> dict:
        return {
            "keyboard_visible": self.keyboard_visible,
            "controls_in_reading_order": [c.to_state() for c in self.controls],
        }

    def to_json(self) -> dict:
        return {
            "window": self.window,
            "keyboard_visible": self.keyboard_visible,
            "stats": self.stats,
            "signature": self.signature,
            "controls": [asdict(c) for c in self.controls],
        }


def _region(cx: float, cy: float, w: float, h: float) -> str:
    v = "top" if cy < h / 3 else ("bottom" if cy > 2 * h / 3 else "middle")
    hz = "left" if cx < w / 3 else ("right" if cx > 2 * w / 3 else "center")
    return f"{v}-{hz}"


def _ancestors(nodes: list[AxNode], n: AxNode):
    p = n.parent
    while p is not None:
        yield nodes[p]
        p = nodes[p].parent


def _contains(a: AxNode, b: AxNode, slack: float = 1.0) -> bool:
    return (
        a.x - slack <= b.x and a.y - slack <= b.y and b.x + b.w <= a.x + a.w + slack and b.y + b.h <= a.y + a.h + slack
    )


def filter_tree(xml: str, window: tuple[float, float] | None = None) -> Observation:
    nodes = parse(xml)
    if window is None:
        app = next((n for n in nodes if n.type == "Application"), nodes[0])
        window = (app.w, app.h)
    win_w, win_h = window
    dropped: Counter[str] = Counter()
    in_keyboard = set()
    for n in nodes:
        if n.type == "Keyboard" or any(a.type == "Keyboard" for a in _ancestors(nodes, n)):
            in_keyboard.add(n.idx)
    keyboard_visible = any(n.type == "Keyboard" and n.visible and n.h > 0 for n in nodes)

    kept: list[AxNode] = []
    for n in nodes:
        if n.idx in in_keyboard and n.type != "Button":
            dropped["keyboard_key"] += n.type == "Key"
            continue
        role = ROLE_MAP.get(n.type)
        if role is None:
            dropped["role_not_kept"] += 1
            continue
        # WDA reported a Maps place card's on-screen buttons as visible="false" while a tip overlapped the card
        # (build_notes.md #15); accessible buttons are kept and still go through the on-screen test below.
        if not n.visible and not (n.accessible and role == "button"):
            dropped["not_visible"] += 1
            continue
        if n.w < MIN_SIZE or n.h < MIN_SIZE:
            dropped["too_small"] += 1
            continue
        if n.x >= win_w or n.y >= win_h or n.x + n.w <= 0 or n.y + n.h <= 0:
            dropped["off_screen"] += 1
            continue
        if role in {"other", "image"} and not (n.accessible and n.text):
            dropped["unlabeled_container"] += 1
            continue
        if role not in FIELDS and role != "cell" and not (n.text or n.value):
            dropped["no_label"] += 1
            continue
        kept.append(n)

    kept_ids = {n.idx for n in kept}
    labels: dict[int, str] = {n.idx: n.text for n in kept}

    # Fold child texts into unlabeled cells/buttons.
    absorbed: set[int] = set()
    for n in kept:
        if ROLE_MAP[n.type] in {"cell", "button"} and not labels[n.idx]:
            texts = [k for k in kept if k.type == "StaticText" and any(a.idx == n.idx for a in _ancestors(nodes, k))]
            if texts:
                labels[n.idx] = " — ".join(t.text for t in texts[:3])
                absorbed.update(t.idx for t in texts)
    dropped["folded_into_parent"] += len(absorbed)

    # Drop descendants that repeat a kept ancestor's label.
    repeat: set[int] = set()
    for n in kept:
        if n.idx in absorbed:
            continue
        for a in _ancestors(nodes, n):
            if (
                a.idx in kept_ids
                and a.idx not in absorbed
                and labels.get(a.idx)
                and (labels[a.idx] == labels[n.idx] or (n.type == "StaticText" and n.text in labels[a.idx]))
            ):
                repeat.add(n.idx)
                break
    dropped["repeats_parent_label"] += len(repeat)

    final = [n for n in kept if n.idx not in absorbed and n.idx not in repeat]
    final.sort(key=lambda n: (round(n.y / 4), n.x))

    controls: list[Control] = []
    for i, n in enumerate(final, start=1):
        role = ROLE_MAP[n.type]
        value = n.value.strip()
        placeholder = n.placeholder.strip()
        if role in FIELDS and value and value == placeholder:
            value = ""  # iOS reports the placeholder as the value of an empty field
        if role in {"button", "cell"} and value in {"0", "1"} and n.selected is None:
            selected = value == "1"
            value = ""
        else:
            selected = n.selected
        if role == "text" and value == n.text:
            value = ""
        context = ""
        for a in _ancestors(nodes, n):
            if a.type in CONTAINER_SKIP:
                break
            t = labels.get(a.idx) or a.text
            if t and t != labels[n.idx]:
                context = t[:48]
                break
        cx, cy = n.center
        controls.append(
            Control(
                id=f"e{i}",
                role=role,
                label=labels[n.idx][:120],
                value=value[:120],
                placeholder=placeholder[:80],
                selected=selected,
                tappable=role in TAPPABLE or (role == "text" and bool(n.hittable)),
                region=_region(cx, cy, win_w, win_h),
                context=context,
                rect=(n.x, n.y, n.w, n.h),
                node_type=n.type,
                ax_name=n.name[:120],
                access_label=(n.label or "")[:120],
            )
        )

    # Disambiguate duplicate labels by their row neighbours.
    counts = Counter(c.label for c in controls if c.label)
    for c in controls:
        if counts[c.label] > 1:
            cy, half = c.center[1], max(c.rect[3] / 2, 4)
            mates = [
                o.label
                for o in sorted(controls, key=lambda o: o.rect[0])
                if o is not c and o.label and o.label != c.label and abs(o.center[1] - cy) < half
            ]
            c.beside = mates[:3]

    sig_src = json.dumps(
        [(c.role, c.label, c.value, c.selected, round(c.rect[0] / 8), round(c.rect[1] / 8)) for c in controls]
        + [keyboard_visible]
    )
    stats = {
        "raw_nodes": len(nodes),
        "kept": len(controls),
        "tappable": sum(c.tappable for c in controls),
        "dropped": dict(dropped),
    }
    return Observation(
        controls=controls,
        window=(win_w, win_h),
        keyboard_visible=keyboard_visible,
        stats=stats,
        signature=hashlib.sha1(sig_src.encode()).hexdigest()[:12],
    )
