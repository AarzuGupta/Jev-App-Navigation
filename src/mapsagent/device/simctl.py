"""Thin wrappers over `xcrun simctl` (requires full Xcode, not Command Line Tools)."""

from __future__ import annotations

import contextlib
import json
import subprocess

MAPS_BUNDLE = "com.apple.Maps"


class SimctlError(RuntimeError):
    pass


def run(args: list[str], timeout: float = 60) -> str:
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as e:
        raise SimctlError(f"{args[0]} not found") from e
    except subprocess.TimeoutExpired as e:
        raise SimctlError(f"timed out: {' '.join(args)}") from e
    if p.returncode != 0:
        raise SimctlError((p.stderr or p.stdout).strip() or f"exit {p.returncode}")
    return p.stdout


def simctl(*args: str, timeout: float = 60) -> str:
    return run(["xcrun", "simctl", *args], timeout=timeout)


def developer_dir() -> str:
    return run(["xcode-select", "-p"]).strip()


def xcode_version() -> str:
    return run(["xcodebuild", "-version"]).strip().replace("\n", " ")


def runtimes() -> list[dict]:
    return json.loads(simctl("list", "runtimes", "-j"))["runtimes"]


def devices() -> dict[str, list[dict]]:
    return json.loads(simctl("list", "devices", "-j"))["devices"]


def device_info(udid: str) -> dict | None:
    for runtime, devs in devices().items():
        for d in devs:
            if d["udid"] == udid:
                return {**d, "runtime": runtime}
    return None


def boot(udid: str) -> None:
    info = device_info(udid)
    if info and info.get("state") != "Booted":
        simctl("boot", udid, timeout=180)
    simctl("bootstatus", udid, "-b", timeout=300)


def launch(udid: str, bundle: str = MAPS_BUNDLE) -> None:
    simctl("launch", udid, bundle)


def terminate(udid: str, bundle: str = MAPS_BUNDLE) -> None:
    with contextlib.suppress(SimctlError):  # not running
        simctl("terminate", udid, bundle)


def set_location(udid: str, lat: float, lon: float) -> None:
    simctl("location", udid, "set", f"{lat},{lon}")


def grant_location(udid: str, bundle: str = MAPS_BUNDLE) -> None:
    simctl("privacy", udid, "grant", "location-always", bundle)


def status_bar_override(udid: str) -> None:
    simctl(
        "status_bar",
        udid,
        "override",
        "--time",
        "9:41",
        "--batteryState",
        "charged",
        "--batteryLevel",
        "100",
        "--wifiBars",
        "3",
        "--cellularBars",
        "4",
    )


def set_appearance(udid: str, mode: str = "light") -> None:
    simctl("ui", udid, "appearance", mode)


def screenshot(udid: str, path: str) -> None:
    simctl("io", udid, "screenshot", path)


def app_installed(udid: str, bundle: str = MAPS_BUNDLE) -> bool:
    try:
        simctl("get_app_container", udid, bundle)
        return True
    except SimctlError:
        return False
