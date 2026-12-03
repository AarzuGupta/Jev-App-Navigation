"""Bring Maps to an equivalent Home state before every run and record evidence that it is.

Runs OUTSIDE the timed agent loop. Onboarding and location permission are handled once, beforehand
(`mapsagent prepare`). Recents: Maps keeps recent routes on the Home card (e.g. "City Lights Bookstore, From
My Location"), which would leak one run's result into the next. The reset swipe-deletes every Recents cell
through the UI, then `start_evidence` re-checks; if any journey place still shows, the run is refused.
"""

from __future__ import annotations

import time

from ..observe.ax_filter import filter_tree
from . import simctl


def reset_maps(device, udid: str, sim_location: dict, settle_s: float = 3.0) -> dict:
    simctl.terminate(udid)
    simctl.set_location(udid, sim_location["lat"], sim_location["lon"])
    simctl.status_bar_override(udid)
    simctl.set_appearance(udid, "light")
    device.portrait()
    device.activate()
    time.sleep(settle_s)
    cleared = device.clear_recents() if hasattr(device, "clear_recents") else []
    unpinned = device.clear_library_pins() if hasattr(device, "clear_library_pins") else []
    if cleared or unpinned:
        simctl.terminate(udid)
        device.activate()
        time.sleep(settle_s)
    xml = device.page_source()
    png = device.screenshot_png()
    obs = filter_tree(xml, device.window_size())
    return {"xml": xml, "png": png, "obs": obs, "recents_cleared": cleared, "library_unpinned": unpinned}


def start_evidence(obs, recents_terms: list[str]) -> dict:
    """Evidence for an equivalent start. `recents_terms` come from the harness (place names of ALL journeys),
    never from the agent loop; the check is that none of them already appear on the Home screen."""
    # Map annotations (POI pins, XCUIElementTypeOther) carry nearby place names and are not app state.
    labels = " | ".join(f"{c.label} {c.value}" for c in obs.controls if c.node_type != "Other")
    labels = labels.lower()
    leaked = sorted({t for t in recents_terms if t.lower() in labels})
    has_search = any(c.role in {"search_field", "text_field"} for c in obs.controls)
    return {
        "home_signature": obs.signature,
        "controls": len(obs.controls),
        "search_field_visible": has_search,
        "keyboard_visible": obs.keyboard_visible,
        "recents_leak": leaked,
        "equivalent": has_search and not leaked and not obs.keyboard_visible,
    }
