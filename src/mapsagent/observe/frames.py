"""Prepare screenshots for transmission within TypeSafe's image limits (280-1568 px per side)."""

from __future__ import annotations

import io

from PIL import Image

MIN_SIDE = 280


def prepare_for_model(png: bytes, max_side: int = 1568) -> tuple[bytes, int, int]:
    """Downscale so the longest side <= max_side; returns (png_bytes, width, height)."""
    with Image.open(io.BytesIO(png)) as im:
        img = im.convert("RGB")
    img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    w, h = img.size
    if min(w, h) < MIN_SIDE:
        raise ValueError(f"image {w}x{h} is below the {MIN_SIDE}px minimum side")
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue(), w, h


def png_size(png: bytes) -> tuple[int, int]:
    with Image.open(io.BytesIO(png)) as im:
        return im.size
