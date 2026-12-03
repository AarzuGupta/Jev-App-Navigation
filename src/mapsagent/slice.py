"""M1 vertical slice and the `doctor --api` smoke test.

slice: one Maps screen -> clean screenshot + matching AX snapshot -> raw vs filtered control -> baseline tap,
Jev Choice, Box probe -> annotated copies -> point-mapping check -> (live only) tap the Box point and verify.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from .observe.ax_filter import filter_tree
from .observe.ax_raw import raw_element_xml
from .observe.frames import png_size
from .probes import ProbeResult, baseline_probe, box_probe, choice_probe, find_search_field, synthetic_frame
from .replay.render import BASE_COLOR, annotate
from .settings import Settings
from .trace.store import RunStore

SLICE_QUESTION = "Which control should be tapped to start searching for a place?"  # Jev Choice
# The baseline gets an instruction: phrased as the question above, it answered `finish` (build_notes.md #4).
SLICE_INSTRUCTION = "Start searching for a place."
BOX_TARGET = "the search field"


def _clients(s: Settings):
    from .models.openai_io import OpenAIVision
    from .models.typesafe_io import JevClient

    vision = jev = None
    errors = {}
    try:
        vision = OpenAIVision(s.baseline_model or "", s.openai_api_key, s.baseline_reasoning_effort)
    except Exception as e:
        errors["openai"] = str(e)
    try:
        jev = JevClient("jev-1.14.0", s.typesafe_api_key)
    except Exception as e:
        errors["typesafe"] = str(e)
    return vision, jev, errors


def _call_summary(r: ProbeResult) -> dict:
    return {
        "ok": r.ok,
        "error": r.error,
        "point_pt": [round(v, 1) for v in r.point_pt] if r.point_pt else None,
        "calls": [
            {
                "model_requested": c.model_requested,
                "model_returned": c.model_returned,
                "latency_s": round(c.latency_s, 3),
                "input_tokens": c.input_tokens,
                "output_tokens": c.output_tokens,
                "images_sent": len(c.images_sent),
                "error": c.error,
            }
            for c in r.calls
        ],
        **{k: v for k, v in r.detail.items() if k != "criteria"},
    }


def run_smoke(s: Settings, image: Path | None = None) -> int:
    """Exactly one baseline call, one Jev Choice call, one Jev Box call. Costs money (a fraction of a cent)."""
    store = RunStore(s.runs_dir / f"smoke-{time.strftime('%Y%m%dT%H%M%S')}")
    if image and image.exists():
        png = image.read_bytes()
        xml_path = image.with_suffix(".xml")
        xml = xml_path.read_text() if xml_path.exists() else None
        win = None
        source = f"saved frame {image} (offline)"
    else:
        png, xml, win = synthetic_frame()
        source = "PLACEHOLDER synthetic frame (not Apple Maps)"
    obs = filter_tree(xml, win) if xml else None
    if win is None:
        win = obs.window if obs else (png_size(png)[0] / 3, png_size(png)[1] / 3)
    store.save_frame("smoke_input", png)
    vision, jev, errs = _clients(s)
    report: dict = {"input": source, "window_pt": win, "checks": {}}
    q = "Tap the search field."
    if vision:
        report["checks"]["openai_vision"] = _call_summary(baseline_probe(vision, store, png, win, q, s.image_max_side))
    else:
        report["checks"]["openai_vision"] = {"ok": False, "error": errs["openai"]}
    if jev and obs:
        report["checks"]["jev_choice"] = _call_summary(
            choice_probe(jev, store, obs, "Which control is the search field?")
        )
    else:
        report["checks"]["jev_choice"] = {"ok": False, "error": errs.get("typesafe", "no accessibility XML for frame")}
    if jev:
        report["checks"]["jev_box"] = _call_summary(box_probe(jev, store, png, win, BOX_TARGET, s.image_max_side))
    else:
        report["checks"]["jev_box"] = {"ok": False, "error": errs["typesafe"]}
    store.save_json(".", "smoke_report", report)
    print(json.dumps(report, indent=2, default=str))
    failed = [k for k, v in report["checks"].items() if not v.get("ok")]
    print(f"\nsmoke: {3 - len(failed)}/3 calls ok; failed checks: {', '.join(failed) or 'none'} -> {store.root}")
    return 1 if failed else 0


def run_slice(s: Settings, frames: Path | None = None, tap: bool = True) -> int:
    store = RunStore(s.runs_dir / f"slice-{time.strftime('%Y%m%dT%H%M%S')}")
    device = None
    if frames:
        mode = "offline-fixture" if (frames / "FIXTURE").exists() else "offline"
        png = (frames / "screenshot.png").read_bytes()
        xml = (frames / "source.xml").read_text()
        win = tuple(json.loads((frames / "window.json").read_text())["window_pt"])
    else:
        from .device.session import AppiumDevice

        mode = "live"
        device = AppiumDevice(s.appium_url, s.simulator_udid)
        device.activate()
        time.sleep(1.5)
        xml = device.page_source()
        png = device.screenshot_png()
        win = device.window_size()
    store.save_frame("slice_pre", png)
    store.save_ax("slice_pre", xml)
    (store.root / "window.json").write_text(json.dumps({"window_pt": win}))
    pw, ph = png_size(png)
    px_per_pt = pw / win[0]
    obs = filter_tree(xml, win)
    store.save_json("obs", "slice_observation", obs.to_json())
    target = find_search_field(obs)
    report: dict = {
        "mode": mode,
        "screenshot_px": [pw, ph],
        "window_pt": win,
        "px_per_pt": round(px_per_pt, 4),
        "filter_stats": obs.stats,
    }
    if target is None:
        report["error"] = "no search field in the filtered observation: is Maps on its Home screen?"
        store.save_json(".", "slice_report", report)
        print(json.dumps(report, indent=2))
        return 1
    ty = target.rect[1]
    raw = raw_element_xml(xml, lambda a: a.get("label") == target.label and abs(float(a.get("y", -1)) - ty) < 0.5)
    report["target"] = {
        "raw_xml": raw,
        "filtered_option": target.describe(),
        "filtered_state": target.to_state(),
        "ax_rect_pt": target.rect,
    }
    print("RAW accessibility element:\n ", raw)
    print("FILTERED, as Jev sees it:\n ", json.dumps(target.to_state()), "\n  option text:", target.describe())

    vision, jev, errs = _clients(s)
    results: dict[str, ProbeResult] = {}
    if vision:
        results["baseline"] = baseline_probe(vision, store, png, win, SLICE_INSTRUCTION, s.image_max_side)
    if jev:
        results["jev_choice"] = choice_probe(jev, store, obs, SLICE_QUESTION)
        results["jev_box"] = box_probe(jev, store, png, win, BOX_TARGET, s.image_max_side)
    report["client_errors"] = errs

    ax_rect = target.ax_rect()
    checks = {}
    for k, r in results.items():
        inside = bool(r.point_pt and ax_rect.contains(*r.point_pt))
        checks[k] = {**_call_summary(r), "inside_target_ax_rect": inside}
        img = annotate(
            png,
            px_per_pt,
            rects=[ax_rect] + ([r.rect] if r.rect is not None and r.rect.source == "box" else []),
            tap_pt=r.point_pt,
            tap_color=BASE_COLOR if k == "baseline" else (255, 214, 10),
            caption=f"{k}: {'inside' if inside else 'OUTSIDE'} target ({mode})",
        )
        img.save(store.root / f"slice_{k}.png")
    report["checks"] = checks

    if device is not None and tap and "jev_box" in results and results["jev_box"].point_pt:
        x, y = results["jev_box"].point_pt
        device.tap(x, y)
        time.sleep(1.2)
        after = filter_tree(device.page_source(), win)
        store.save_frame("slice_post_tap", device.screenshot_png())
        report["tap_verification"] = {
            "tapped_pt": [round(x, 1), round(y, 1)],
            "keyboard_visible_after": after.keyboard_visible,
        }
        device.hide_keyboard()
    if device is not None:
        device.quit()
    store.save_json(".", "slice_report", report)
    print(json.dumps({k: v for k, v in report.items() if k != "target"}, indent=2, default=str))
    print(f"\nslice ({mode}) -> {store.root}")
    return 0 if checks and all(c["ok"] for c in checks.values()) else 1
