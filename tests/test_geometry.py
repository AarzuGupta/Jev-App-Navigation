import io

from PIL import Image

from mapsagent.geometry import box_to_rect, image_px_to_pt
from mapsagent.observe.frames import prepare_for_model


def test_baseline_pixels_in_downscaled_image_map_to_points():
    # 393x852pt @3x = 1179x2556px, downscaled to fit 1568 -> 723x1568
    png = io.BytesIO()
    Image.new("RGB", (1179, 2556)).save(png, "PNG")
    _sent, w, h = prepare_for_model(png.getvalue(), 1568)
    assert (w, h) == (723, 1568)
    x, y = image_px_to_pt(200, 1146, w, h, 393, 852)
    assert round(x, 1) == 108.7 and round(y, 1) == 622.7


def test_box_fractions_map_to_points_independent_of_image_size():
    r = box_to_rect({"left": 0.04, "right": 0.96, "top": 0.70, "bottom": 0.76}, 393, 852, confidence=0.9)
    assert r.source == "box" and r.confidence == 0.9
    cx, cy = r.center
    assert round(cx, 1) == 196.5 and round(cy, 1) == 622.0
    assert r.contains(cx, cy)


def test_too_small_image_rejected():
    png = io.BytesIO()
    Image.new("RGB", (200, 400)).save(png, "PNG")
    try:
        prepare_for_model(png.getvalue(), 1568)
    except ValueError:
        return
    raise AssertionError("expected rejection below 280px")
