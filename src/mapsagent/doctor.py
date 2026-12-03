"""`mapsagent doctor`: free local checks, in dependency order. `--api` adds three small paid calls."""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

from .device import simctl
from .settings import Settings

APPIUM_NODE = re.compile(r"^v(\d+)\.(\d+)")


@dataclass
class Check:
    name: str
    status: str  # ok | fail | skip | warn
    detail: str = ""
    fix: str = ""


class Doctor:
    def __init__(self, settings: Settings):
        self.s = settings
        self.results: list[Check] = []

    def add(self, name, status, detail="", fix=""):
        self.results.append(Check(name, status, detail, fix))
        return status == "ok" or status == "warn"

    # ---- local -------------------------------------------------------------
    def python_and_packages(self) -> None:
        v = sys.version_info
        self.add("python", "ok" if v >= (3, 11) else "fail", f"{v.major}.{v.minor}.{v.micro}", "Python >= 3.11")
        for pkg in ("typesafe-sdk", "Appium-Python-Client", "openai", "pillow", "streamlit", "pydantic"):
            try:
                self.add(f"package {pkg}", "ok", metadata.version(pkg))
            except metadata.PackageNotFoundError:
                self.add(f"package {pkg}", "fail", "not installed", "uv sync")

    def env_vars(self) -> None:
        for k in ("TYPESAFE_API_KEY", "OPENAI_API_KEY", "BASELINE_MODEL", "SIMULATOR_UDID", "APPIUM_URL"):
            present = bool(os.environ.get(k))
            secret = k.endswith("_KEY")
            detail = "set" if present else "missing"
            if present and not secret:
                detail = f"set ({os.environ[k]})"
            status = "ok" if present else ("warn" if k == "APPIUM_URL" else "fail")
            self.add(f"env {k}", status, detail, "add to .env (see .env.example)")

    def node_and_appium(self) -> bool:
        node_dir = self.s.node_bin_dir
        node = str(Path(node_dir) / "node") if node_dir else shutil.which("node")
        if not node or not Path(node).exists():
            return self.add("node", "fail", "not found", "brew install node@24")
        out = subprocess.run([node, "-v"], capture_output=True, text=True).stdout.strip()
        m = APPIUM_NODE.match(out)
        major, minor = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
        ok = (major == 22 and minor >= 22) or (major == 24 and minor >= 15) or major >= 26
        self.add(
            "node for appium",
            "ok" if ok else "fail",
            f"{node} {out}",
            "Appium 4 needs ^22.22.2 || ^24.15 || >=26: brew install node@24; set NODE_BIN_DIR",
        )
        path_node = shutil.which("node")
        if path_node and Path(path_node).resolve() != Path(node).resolve():
            pv = subprocess.run([path_node, "-v"], capture_output=True, text=True).stdout.strip()
            self.add(
                "node on PATH",
                "warn",
                f"{path_node} {pv}",
                f"start appium with PATH={Path(node).parent}:$PATH (the appium shebang uses PATH node)",
            )
        appium = shutil.which("appium")
        if not appium:
            return self.add("appium", "fail", "not installed", "npm i -g appium@4")
        env = {**os.environ, "PATH": f"{Path(node).parent}:{os.environ['PATH']}"}
        av = subprocess.run([appium, "-v"], capture_output=True, text=True, env=env).stdout.strip().splitlines()
        self.add("appium", "ok", f"{appium} {av[-1] if av else '?'}")
        drv = subprocess.run(
            [appium, "driver", "list", "--installed", "--json"], capture_output=True, text=True, env=env
        ).stdout
        try:
            installed = json.loads(drv)
        except json.JSONDecodeError:
            installed = {}
        x = installed.get("xcuitest")
        return self.add(
            "appium xcuitest driver",
            "ok" if x else "fail",
            f"{x.get('version')}" if x else "missing",
            "appium driver install xcuitest",
        )

    def xcode(self) -> bool:
        try:
            d = simctl.developer_dir()
        except simctl.SimctlError as e:
            return self.add("xcode-select", "fail", str(e), "install Xcode")
        if "CommandLineTools" in d:
            return self.add(
                "xcode-select",
                "fail",
                f"points at {d} (Command Line Tools)",
                "install Xcode, then: sudo xcode-select -s /Applications/Xcode.app/Contents/Developer",
            )
        self.add("xcode-select", "ok", d)
        try:
            self.add("xcodebuild", "ok", simctl.xcode_version())
        except simctl.SimctlError as e:
            return self.add("xcodebuild", "fail", str(e), "sudo xcodebuild -license accept; xcodebuild -runFirstLaunch")
        try:
            rts = [r for r in simctl.runtimes() if r.get("isAvailable") and r.get("platform", "iOS") == "iOS"]
            ok = bool(rts)
            return self.add(
                "iOS runtimes",
                "ok" if ok else "fail",
                ", ".join(r["name"] for r in rts) or "none available",
                "xcodebuild -downloadPlatform iOS",
            )
        except simctl.SimctlError as e:
            return self.add("iOS runtimes", "fail", str(e))

    def simulator(self) -> bool:
        udid = self.s.simulator_udid
        if not udid:
            return self.add(
                "simulator", "fail", "SIMULATOR_UDID not set", 'xcrun simctl create MapsDemo "iPhone 16" <runtime id>'
            )
        info = simctl.device_info(udid)
        if not info:
            return self.add("simulator", "fail", f"{udid} not found", "xcrun simctl list devices")
        booted = info.get("state") == "Booted"
        self.add(
            "simulator booted",
            "ok" if booted else "fail",
            f"{info['name']} {info['runtime']} {info['state']}",
            f"xcrun simctl boot {udid} && open -a Simulator",
        )
        if not booted:
            return False
        return self.add("apple maps installed", "ok" if simctl.app_installed(udid) else "fail", simctl.MAPS_BUNDLE)

    def appium_server(self) -> bool:
        try:
            with urllib.request.urlopen(f"{self.s.appium_url.rstrip('/')}/status", timeout=3) as r:
                body = json.loads(r.read())
            return self.add("appium server", "ok", f"{self.s.appium_url} ready={body.get('value', {}).get('ready')}")
        except Exception as e:
            return self.add(
                "appium server", "fail", f"{self.s.appium_url}: {e}", "PATH=/opt/homebrew/opt/node@24/bin:$PATH appium"
            )

    def session_checks(self, out_dir: Path) -> None:
        from PIL import Image

        from .device.session import AppiumDevice
        from .observe.ax_filter import filter_tree

        t = time.monotonic()
        try:
            dev = AppiumDevice(self.s.appium_url, self.s.simulator_udid)
        except Exception as e:
            self.add(
                "xcuitest session",
                "fail",
                str(e).splitlines()[0][:300],
                "first run builds WebDriverAgent (minutes); check `appium driver doctor xcuitest`",
            )
            return
        self.add("xcuitest session", "ok", f"opened in {time.monotonic() - t:.1f}s")
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            png = dev.screenshot_png()
            (out_dir / "doctor_screenshot.png").write_bytes(png)
            pw, ph = Image.open(io.BytesIO(png)).size
            self.add("screenshot", "ok", f"{pw}x{ph}px -> {out_dir / 'doctor_screenshot.png'}")
            xml = dev.page_source()
            (out_dir / "doctor_source.xml").write_text(xml)
            ww, wh = dev.window_size()
            obs = filter_tree(xml, (ww, wh))
            buttons = [c for c in obs.controls if c.role == "button" and c.label]
            self.add(
                "accessibility tree",
                "ok" if buttons else "fail",
                f"{obs.stats['raw_nodes']} raw nodes, {obs.stats['kept']} kept, {len(buttons)} labelled buttons",
            )
            ratio_w, ratio_h = pw / ww, ph / wh
            self.add(
                "viewport",
                "ok" if abs(ratio_w - ratio_h) < 0.01 else "fail",
                f"window {ww:.0f}x{wh:.0f}pt, {ratio_w:.3f} px/pt",
            )
            field = next((c for c in obs.controls if c.role in {"search_field", "text_field"}), None)
            if field is None:
                self.add(
                    "coordinate tap",
                    "fail",
                    "no search/text field on screen to tap",
                    "bring Maps to its Home screen and rerun",
                )
            else:
                x, y = field.center
                dev.tap(x, y)
                time.sleep(1.2)
                after = filter_tree(dev.page_source(), (ww, wh))
                self.add(
                    "coordinate tap",
                    "ok" if after.keyboard_visible else "fail",
                    f"tapped '{field.label}' at ({x:.0f},{y:.0f})pt; keyboard_visible={after.keyboard_visible}",
                )
                dev.hide_keyboard()
        finally:
            dev.quit()

    def run_local(self, out_dir: Path) -> list[Check]:
        self.python_and_packages()
        self.env_vars()
        self.node_and_appium()
        if not self.xcode():
            for n in (
                "simulator",
                "appium server",
                "xcuitest session",
                "screenshot",
                "accessibility tree",
                "viewport",
                "coordinate tap",
            ):
                self.add(n, "skip", "blocked by Xcode check")
            return self.results
        sim_ok = self.simulator()
        srv_ok = self.appium_server()
        if sim_ok and srv_ok:
            self.session_checks(out_dir)
        else:
            for n in ("xcuitest session", "screenshot", "accessibility tree", "viewport", "coordinate tap"):
                self.add(n, "skip", "blocked by simulator/appium check")
        return self.results


def print_checks(results: list[Check]) -> int:
    icon = {"ok": "PASS", "fail": "FAIL", "skip": "SKIP", "warn": "WARN"}
    width = max(len(c.name) for c in results)
    for c in results:
        print(f"[{icon[c.status]}] {c.name:<{width}}  {c.detail}")
        if c.status in {"fail", "warn"} and c.fix:
            print(f"       {'':<{width}}  fix: {c.fix}")
    fails = [c for c in results if c.status == "fail"]
    print(
        f"\n{len(results) - len(fails)}/{len(results)} checks not failing; first failure: "
        f"{fails[0].name if fails else 'none'}"
    )
    return 1 if fails else 0
