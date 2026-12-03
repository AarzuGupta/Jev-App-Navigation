"""Coordinate conventions, in one place.

- Device actions and accessibility rects use iOS POINTS (Appium `get_window_size()`).
- Screenshots are in device PIXELS (e.g. 3x on a Pro iPhone).
- The baseline answers in pixels of the (possibly downscaled) image it was SENT.
- TypeSafe Box answers fractions (0-1) of the image sent, origin top-left: {top, bottom, left, right}.
"""

from __future__ import annotations

from .trace.schema import Rect


def image_px_to_pt(x: float, y: float, img_w: int, img_h: int, win_w: float, win_h: float) -> tuple[float, float]:
    return (x * win_w / img_w, y * win_h / img_h)


def box_to_rect(box: dict[str, float], win_w: float, win_h: float, confidence: float | None = None) -> Rect:
    left, right = box["left"] * win_w, box["right"] * win_w
    top, bottom = box["top"] * win_h, box["bottom"] * win_h
    return Rect(x=left, y=top, w=right - left, h=bottom - top, source="box", confidence=confidence)


def rect_to_px(rect: Rect, px_per_pt: float) -> tuple[int, int, int, int]:
    return (
        round(rect.x * px_per_pt),
        round(rect.y * px_per_pt),
        round((rect.x + rect.w) * px_per_pt),
        round((rect.y + rect.h) * px_per_pt),
    )


def clamp_point(x: float, y: float, win_w: float, win_h: float) -> tuple[float, float]:
    return (min(max(x, 0.0), win_w - 1), min(max(y, 0.0), win_h - 1))
