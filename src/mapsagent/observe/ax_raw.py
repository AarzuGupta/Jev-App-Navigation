"""Parse XCUITest/WebDriverAgent page source XML into a flat node list with parent links.

WDA attributes vary by version; everything except `type` and the frame is optional here.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field


@dataclass
class AxNode:
    idx: int
    type: str  # e.g. "Button" (XCUIElementType prefix removed)
    name: str
    label: str
    value: str
    placeholder: str
    enabled: bool
    visible: bool
    accessible: bool
    selected: bool | None  # None when WDA did not report it
    focused: bool | None
    hittable: bool | None
    traits: str
    x: float
    y: float
    w: float
    h: float
    depth: int
    parent: int | None
    children: list[int] = field(default_factory=list)
    raw_attrs: dict[str, str] = field(default_factory=dict)

    @property
    def text(self) -> str:
        """Best human label for the node."""
        return (self.label or self.name or "").strip()

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.w / 2, self.y + self.h / 2)


def _bool(v: str | None) -> bool | None:
    if v is None:
        return None
    return v.lower() == "true"


def _num(v: str | None) -> float:
    try:
        return float(v) if v is not None else 0.0
    except ValueError:
        return 0.0


def parse(xml: str) -> list[AxNode]:
    root = ET.fromstring(xml)
    nodes: list[AxNode] = []

    def walk(el: ET.Element, depth: int, parent: int | None) -> None:
        a = el.attrib
        t = a.get("type", el.tag).removeprefix("XCUIElementType")
        if el.tag == "AppiumAUT":  # wrapper element in some WDA versions
            for child in el:
                walk(child, depth, parent)
            return
        node = AxNode(
            idx=len(nodes),
            type=t,
            name=a.get("name", "") or "",
            label=a.get("label", "") or "",
            value=a.get("value", "") or "",
            placeholder=a.get("placeholderValue", "") or "",
            enabled=_bool(a.get("enabled")) is not False,
            visible=_bool(a.get("visible")) is not False,
            accessible=bool(_bool(a.get("accessible"))),
            selected=_bool(a.get("selected")),
            focused=_bool(a.get("focused")),
            hittable=_bool(a.get("hittable")),
            traits=a.get("traits", "") or "",
            x=_num(a.get("x")),
            y=_num(a.get("y")),
            w=_num(a.get("width")),
            h=_num(a.get("height")),
            depth=depth,
            parent=parent,
            raw_attrs=dict(a),
        )
        nodes.append(node)
        if parent is not None:
            nodes[parent].children.append(node.idx)
        for child in el:
            walk(child, depth + 1, node.idx)

    walk(root, 0, None)
    return nodes


def raw_element_xml(xml: str, predicate) -> str | None:
    """The first raw XML element (without children) matching predicate(attrs) — for showing 'raw vs filtered'."""
    root = ET.fromstring(xml)
    for el in root.iter():
        if predicate(el.attrib):
            shallow = ET.Element(el.tag, el.attrib)
            return ET.tostring(shallow, encoding="unicode")
    return None
