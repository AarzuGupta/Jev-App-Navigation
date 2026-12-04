"""The one executor both agents use. Every action is a coordinate gesture in points, so the device path is
identical for the baseline and for Jev (Jev's accessibility-tree taps land at the rect centre)."""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass

from ..geometry import clamp_point
from ..observe.ax_filter import Observation, filter_tree
from ..trace.schema import Action
from .base import Device


@dataclass
class Snapshot:
    png: bytes
    xml: str
    window: tuple[float, float]
    obs: Observation
    observe_s: float


class Executor:
    def __init__(self, device: Device, settle_poll_s: float = 0.25, settle_max_s: float = 2.0):
        self.device = device
        self.settle_poll_s = settle_poll_s
        self.settle_max_s = settle_max_s
        self.actions = 0

    def observe(self, with_screenshot: bool = True) -> Snapshot:
        t = time.monotonic()
        xml = self.device.page_source()
        png = self.device.screenshot_png() if with_screenshot else b""
        window = self.device.window_size()
        obs = filter_tree(xml, window)
        return Snapshot(png=png, xml=xml, window=window, obs=obs, observe_s=time.monotonic() - t)

    def execute(self, action: Action) -> dict[str, float]:
        """Run one action, then wait for the UI to settle. Returns timings."""
        t = time.monotonic()
        w, h = self.device.window_size()
        if action.kind == "tap":
            x, y = clamp_point(action.x_pt or 0, action.y_pt or 0, w, h)
            self.device.tap(x, y)
        elif action.kind == "long_press":
            x, y = clamp_point(action.x_pt or 0, action.y_pt or 0, w, h)
            self.device.long_press(x, y)
        elif action.kind == "double_tap":
            x, y = clamp_point(action.x_pt or 0, action.y_pt or 0, w, h)
            self.device.double_tap(x, y)
        elif action.kind == "type_text":
            if action.x_pt is not None and action.y_pt is not None:
                self.device.tap(*clamp_point(action.x_pt, action.y_pt, w, h))
                time.sleep(0.3)
            self.device.type_text(action.text or "")
        elif action.kind == "swipe":
            self.device.swipe(action.direction or "up", action.x_pt, action.y_pt)
        elif action.kind == "drag":
            x, y = clamp_point(action.x_pt or 0, action.y_pt or 0, w, h)
            self.device.drag(x, y, action.direction or "up")
        elif action.kind == "dismiss_keyboard":
            self.device.hide_keyboard()
        else:
            return {"act": 0.0, "settle": 0.0}
        self.actions += 1
        act_s = time.monotonic() - t
        return {"act": act_s, "settle": self.settle()}

    def settle(self) -> float:
        """Poll the page source until two consecutive reads match, capped at settle_max_s."""
        t = time.monotonic()
        prev = None
        while time.monotonic() - t < self.settle_max_s:
            time.sleep(self.settle_poll_s)
            h = hashlib.sha1(self.device.page_source().encode()).hexdigest()
            if h == prev:
                break
            prev = h
        return time.monotonic() - t
