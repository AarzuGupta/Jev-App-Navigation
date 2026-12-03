"""Draw actions and rectangles on COPIES of captured frames. Accessibility rects and Box rects look different."""

from __future__ import annotations

import io

from PIL import Image, ImageDraw, ImageFont

from ..trace.schema import Rect

AX_COLOR = (64, 200, 255)  # accessibility-tree rect: solid cyan
BOX_COLOR = (255, 64, 200)  # Box-predicted rect: dashed magenta
TAP_COLOR = (255, 214, 10)  # tap point: yellow dot
BASE_COLOR = (255, 140, 0)  # baseline tap: orange dot


def _font(size: int):
    for name in ("/System/Library/Fonts/SFNS.ttf", "/System/Library/Fonts/Helvetica.ttc", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _dashed_rect(d: ImageDraw.ImageDraw, box, color, width: int, dash: int) -> None:
    x0, y0, x1, y1 = box
    for ax, ay, bx, by in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
        length = max(abs(bx - ax), abs(by - ay))
        steps = max(int(length // (2 * dash)), 1)
        for i in range(steps + 1):
            t0 = (2 * i * dash) / length if length else 0
            t1 = min((2 * i + 1) * dash / length, 1) if length else 0
            if t0 >= 1:
                break
            d.line(
                (ax + (bx - ax) * t0, ay + (by - ay) * t0, ax + (bx - ax) * t1, ay + (by - ay) * t1),
                fill=color,
                width=width,
            )


def annotate(
    png: bytes,
    px_per_pt: float,
    rects: list[Rect] | None = None,
    tap_pt: tuple[float, float] | None = None,
    tap_color=TAP_COLOR,
    caption: str | None = None,
) -> Image.Image:
    img = Image.open(io.BytesIO(png)).convert("RGB")
    d = ImageDraw.Draw(img, "RGBA")
    s = img.width / 400  # line scale relative to a ~400pt-wide phone
    font = _font(int(13 * s))
    for r in rects or []:
        box = (r.x * px_per_pt, r.y * px_per_pt, (r.x + r.w) * px_per_pt, (r.y + r.h) * px_per_pt)
        if r.source == "ax":
            d.rectangle(box, outline=AX_COLOR, width=max(int(2 * s), 2))
            tag = "AX rect"
            color = AX_COLOR
        else:
            _dashed_rect(d, box, BOX_COLOR, max(int(2.5 * s), 2), int(8 * s))
            tag = f"Box conf {r.confidence:.2f}" if r.confidence is not None else "Box"
            color = BOX_COLOR
        tx, ty = box[0], max(box[1] - 18 * s, 0)
        d.rectangle(d.textbbox((tx, ty), tag, font=font), fill=(0, 0, 0, 170))
        d.text((tx, ty), tag, fill=color, font=font)
    if tap_pt is not None:
        cx, cy = tap_pt[0] * px_per_pt, tap_pt[1] * px_per_pt
        rad = 11 * s
        d.ellipse(
            (cx - rad * 1.8, cy - rad * 1.8, cx + rad * 1.8, cy + rad * 1.8),
            outline=tap_color,
            width=max(int(2 * s), 2),
        )
        d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=(*tap_color, 230))
    if caption:
        f2 = _font(int(15 * s))
        bb = d.textbbox((10 * s, img.height - 40 * s), caption, font=f2)
        d.rectangle((bb[0] - 6, bb[1] - 6, bb[2] + 6, bb[3] + 6), fill=(0, 0, 0, 190))
        d.text((10 * s, img.height - 40 * s), caption, fill=(255, 255, 255), font=f2)
    return img


def to_png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()
