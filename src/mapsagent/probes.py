"""Single-screen probes shared by `doctor --api` (smoke) and `slice` (M1 vertical slice).

Each probe asks one model one question about one frame and returns the prediction in iOS points, plus the
ModelCall records. These are diagnostics with a known target, not part of the agent evaluation.
"""

from __future__ import annotations

import io
import json
from dataclasses import dataclass, field

from PIL import Image, ImageDraw

from .agents import prompts
from .agents.baseline import validate
from .geometry import box_to_rect, image_px_to_pt
from .models.openai_io import OpenAIVision
from .models.typesafe_io import JevClient
from .observe.ax_filter import Control, Observation
from .observe.frames import prepare_for_model
from .trace.schema import ModelCall, Rect
from .trace.store import RunStore


@dataclass
class ProbeResult:
    name: str
    ok: bool
    point_pt: tuple[float, float] | None = None
    rect: Rect | None = None
    detail: dict = field(default_factory=dict)
    calls: list[ModelCall] = field(default_factory=list)
    error: str | None = None


def synthetic_frame() -> tuple[bytes, str, tuple[float, float]]:
    """A PLACEHOLDER phone frame (not Apple Maps) with a known search field, for API smoke tests only."""
    W, H, S = 393, 852, 3
    img = Image.new("RGB", (W * S, H * S), (232, 238, 230))
    d = ImageDraw.Draw(img)
    for i in range(0, W * S, 90):
        d.line((i, 0, i + 400, H * S), fill=(210, 220, 205), width=18)
    d.rounded_rectangle((0, 560 * S, W * S, H * S), radius=40, fill=(250, 250, 250))
    d.rounded_rectangle((16 * S, 600 * S, 377 * S, 644 * S), radius=30, fill=(228, 228, 232))
    d.text((52 * S, 612 * S), "Search Maps", fill=(120, 120, 128), font_size=17 * S)
    d.ellipse((28 * S, 614 * S, 44 * S, 630 * S), outline=(120, 120, 128), width=5)
    d.text((20 * S, 680 * S), "PLACEHOLDER (synthetic, not Apple Maps)", fill=(200, 0, 0), font_size=13 * S)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    xml = (
        f'<XCUIElementTypeApplication type="XCUIElementTypeApplication" name="Placeholder" label="Placeholder" '
        f'enabled="true" visible="true" accessible="false" x="0" y="0" width="{W}" height="{H}">'
        f'<XCUIElementTypeSearchField type="XCUIElementTypeSearchField" name="Search Maps" label="Search Maps" '
        f'value="Search Maps" placeholderValue="Search Maps" enabled="true" visible="true" accessible="true" '
        f'x="16" y="600" width="361" height="44"/>'
        f'<XCUIElementTypeButton type="XCUIElementTypeButton" name="Account" label="Account" enabled="true" '
        f'visible="true" accessible="true" x="333" y="660" width="44" height="44"/>'
        f'<XCUIElementTypeButton type="XCUIElementTypeButton" name="Tracking" label="Tracking" enabled="true" '
        f'visible="true" accessible="true" x="333" y="60" width="44" height="44"/>'
        f"</XCUIElementTypeApplication>"
    )
    return buf.getvalue(), xml, (float(W), float(H))


def find_search_field(obs: Observation) -> Control | None:
    fields = obs.fields
    for c in fields:
        if "search" in f"{c.label} {c.placeholder}".lower():
            return c
    return fields[0] if fields else None


def baseline_probe(
    vision: OpenAIVision,
    store: RunStore,
    png: bytes,
    window,
    question: str,
    max_side: int,
    name: str = "probe_baseline",
) -> ProbeResult:
    sent, w, h = prepare_for_model(png, max_side)
    ref = store.save_sent_image(name, sent, w, h)
    system = prompts.BASELINE_SYSTEM.format(width=w, height=h)
    user = json.dumps({"latest_request": question, "recent_actions": []})
    data, call = vision.ask_json("probe_baseline", system, user, sent, ref, prompts.BASELINE_SCHEMA, "phone_action")
    store.add_call(call)
    r = ProbeResult("baseline", False, calls=[call], detail={"raw": data, "image_sent": [w, h]})
    err = call.error or validate(data, w, h)
    if err:
        r.error = err
        return r
    if data["action"] != "tap":
        r.error = f"expected a tap, got {data['action']}"
        return r
    r.point_pt = image_px_to_pt(data["x"], data["y"], w, h, *window)
    r.detail["image_px"] = [data["x"], data["y"]]
    r.ok = True
    return r


def choice_probe(jev: JevClient, store: RunStore, obs: Observation, question: str) -> ProbeResult:
    from typesafe_sdk import Choice

    criteria = {c.id: c.describe() for c in obs.tappables}
    state = {"latest_request": question, "screen": obs.to_state()}
    resp, calls = jev.ask("probe_choice", state, {"target": Choice(instructions=question, criteria=criteria)})
    for c in calls:
        store.add_call(c)
    r = ProbeResult("jev_choice", False, calls=calls)
    if resp is None:
        r.error = calls[-1].error if calls else "no call"
        return r
    a = resp.answers["target"]
    ctl = obs.by_id(a.choice)
    r.ok = True
    r.point_pt = ctl.center
    r.rect = ctl.ax_rect()
    r.detail = {
        "choice": a.choice,
        "label": ctl.describe(),
        "confidence": a.confidence,
        "probabilities": dict(sorted(a.probabilities.items(), key=lambda kv: -kv[1])),
        "criteria": criteria,
    }
    return r


def box_probe(
    jev: JevClient, store: RunStore, png: bytes, window, description: str, max_side: int, name: str = "probe_box"
) -> ProbeResult:
    from typesafe_sdk import Box, Noul
    from typesafe_sdk import Image as TSImage

    sent, w, h = prepare_for_model(png, max_side)
    ref = store.save_sent_image(name, sent, w, h)
    resp, calls = jev.ask(
        "probe_box",
        {"screen": TSImage(sent)},
        {
            "target": Box(instructions=f"{description} in `screen`"),
            "visible": Noul(instructions=f"Is {description} visible in `screen`?"),
        },
        state_for_log={"screen": {"image": ref.path, "sha256": ref.sha256, "size": [w, h]}},
        images=[ref],
    )
    for c in calls:
        store.add_call(c)
    r = ProbeResult("jev_box", False, calls=calls, detail={"image_sent": [w, h]})
    if resp is None:
        r.error = calls[-1].error if calls else "no call"
        return r
    b = resp.answers["target"]
    edges = b.box.model_dump()
    r.rect = box_to_rect(edges, *window, confidence=b.confidence)
    r.point_pt = r.rect.center
    r.ok = True
    r.detail.update({"box_fractions": edges, "confidence": b.confidence, "visible": resp.answers["visible"].noul})
    return r
