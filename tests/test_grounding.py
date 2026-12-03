from pathlib import Path

import yaml
from PIL import Image

from mapsagent.grounding import GROUNDING, _px, is_hit


def test_hit_requires_target_and_not_excluded():
    target, exclude = [0, 0, 100, 50], [[20, 30, 40, 20]]
    assert is_hit((10, 10), target, exclude) is True
    assert is_hit((30, 40), target, exclude) is False  # nested link inside the row
    assert is_hit((150, 10), target, exclude) is False
    assert is_hit(None, target, exclude) is None


def test_annotations_reference_real_frames_and_fit_inside_them():
    ann = yaml.safe_load((GROUNDING / "annotations.v1.yaml").read_text())
    assert {it["kind"] for it in ann["items"]} == {"easy", "ambiguous", "divergence"}
    for it in ann["items"]:
        frame = GROUNDING / it["frame"]
        assert Path(frame).exists()
        w, h = Image.open(frame).size
        x, y, tw, th = _px(it["target_pt"], w / ann["window_pt"][0])
        assert x >= 0 and y >= 0 and x + tw <= w and y + th <= h
