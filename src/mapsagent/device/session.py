"""Appium XCUITest session against Apple Maps on a booted simulator."""

from __future__ import annotations

import contextlib

from .simctl import MAPS_BUNDLE


class AppiumDevice:
    def __init__(self, appium_url: str, udid: str, bundle_id: str = MAPS_BUNDLE, new_session: bool = True):
        from appium import webdriver
        from appium.options.ios import XCUITestOptions

        opts = XCUITestOptions()
        opts.platform_name = "iOS"
        opts.automation_name = "XCUITest"
        opts.udid = udid
        opts.bundle_id = bundle_id
        opts.no_reset = True
        opts.new_command_timeout = 600
        opts.set_capability("appium:wdaLaunchTimeout", 240_000)
        opts.set_capability("appium:showXcodeLog", False)
        self.udid = udid
        self.bundle_id = bundle_id
        self.driver = webdriver.Remote(appium_url, options=opts)
        # WDA otherwise waits up to its idle timeout on every read while Maps animates (observed: one page source
        # read took ~85 s); the executor's own settle loop decides when the screen is stable.
        self.driver.update_settings({"waitForIdleTimeout": 1, "animationCoolOffTimeout": 0.5})
        self._window: tuple[float, float] | None = None

    # ---- observation -------------------------------------------------------
    def screenshot_png(self) -> bytes:
        return self.driver.get_screenshot_as_png()

    def page_source(self) -> str:
        return self.driver.page_source

    def window_size(self) -> tuple[float, float]:
        if self._window is None:
            s = self.driver.get_window_size()
            self._window = (float(s["width"]), float(s["height"]))
        return self._window

    # ---- actions (points) --------------------------------------------------
    def tap(self, x: float, y: float) -> None:
        self.driver.execute_script("mobile: tap", {"x": x, "y": y})

    def long_press(self, x: float, y: float, duration: float = 1.0) -> None:
        self.driver.execute_script("mobile: touchAndHold", {"x": x, "y": y, "duration": duration})

    def double_tap(self, x: float, y: float) -> None:
        self.driver.execute_script("mobile: doubleTap", {"x": x, "y": y})

    def type_text(self, text: str) -> None:
        el = self.driver.switch_to.active_element
        with contextlib.suppress(Exception):
            el.clear()
        el.send_keys(text)

    def swipe(self, direction: str, x: float | None = None, y: float | None = None) -> None:
        w, h = self.window_size()
        x = w / 2 if x is None else x
        y = h * 0.7 if y is None else y
        if direction == "left":
            dx, dy = -w * 0.35, 0.0
        elif direction == "right":
            dx, dy = w * 0.35, 0.0
        elif direction == "down":
            dx, dy = 0.0, h * 0.35
        else:
            dx, dy = 0.0, -h * 0.35
        to_x = min(max(x + dx, 1), w - 1)
        to_y = min(max(y + dy, 1), h - 1)
        self.driver.execute_script(
            "mobile: dragFromToForDuration",
            {"fromX": x, "fromY": y, "toX": to_x, "toY": to_y, "duration": 0.3},
        )

    def drag(self, x: float, y: float, direction: str, distance: float = 120.0) -> None:
        """Move a point by `distance` points. Used to drag a route row past the row beside it."""
        w, h = self.window_size()
        delta = {"up": (0.0, -distance), "down": (0.0, distance), "left": (-distance, 0.0), "right": (distance, 0.0)}[
            direction
        ]
        to_x = min(max(x + delta[0], 1), w - 1)
        to_y = min(max(y + delta[1], 1), h - 1)
        self.driver.execute_script(
            "mobile: dragFromToForDuration",
            {"fromX": x, "fromY": y, "toX": to_x, "toY": to_y, "duration": 0.45},
        )

    def hide_keyboard(self) -> None:
        with contextlib.suppress(Exception):
            self.driver.hide_keyboard()

    def clear_recents(self, max_items: int = 20) -> list[str]:
        """Harness reset only: swipe-delete every Recents cell on the Home card. Returns the removed labels."""
        import time

        from appium.webdriver.common.appiumby import AppiumBy

        cell_q = "type == 'XCUIElementTypeCell' AND name BEGINSWITH 'Recent' AND visible == 1"
        removed: list[str] = []
        for _ in range(max_items):
            cells = self.driver.find_elements(AppiumBy.IOS_PREDICATE, cell_q)
            if not cells:
                break
            label = cells[0].get_attribute("label") or ""
            self.driver.execute_script("mobile: swipe", {"direction": "left", "elementId": cells[0].id})
            time.sleep(0.6)
            delete = self.driver.find_elements(
                AppiumBy.IOS_PREDICATE, "type == 'XCUIElementTypeButton' AND label == 'Delete'"
            )
            if not delete:
                break
            delete[0].click()
            removed.append(label)
            time.sleep(0.6)
        return removed

    def clear_library_pins(self, max_items: int = 10) -> list[str]:
        """Harness reset only: unpin places an earlier run saved to the Home card's Library row."""
        import time

        from appium.webdriver.common.appiumby import AppiumBy

        removed: list[str] = []
        for _ in range(max_items):
            cells = self.driver.find_elements(
                AppiumBy.IOS_PREDICATE, "type == 'XCUIElementTypeCell' AND name == 'ShortcutsRowCell'"
            )
            # Built-in slots show "Add" (Home, Work, the Add button); saved places show a distance instead.
            pinned = [c for c in cells if (c.get_attribute("value") or "Add") != "Add"]
            if not pinned:
                break
            label = pinned[0].get_attribute("label") or ""
            self.driver.execute_script("mobile: touchAndHold", {"elementId": pinned[0].id, "duration": 1.2})
            time.sleep(1.0)
            unpin = self.driver.find_elements(
                AppiumBy.IOS_PREDICATE, "type == 'XCUIElementTypeButton' AND label == 'Unpin'"
            )
            if not unpin:
                break
            unpin[0].click()
            removed.append(label)
            time.sleep(0.8)
        return removed

    # ---- app lifecycle -----------------------------------------------------
    def activate(self) -> None:
        self.driver.activate_app(self.bundle_id)

    def terminate(self) -> None:
        self.driver.terminate_app(self.bundle_id)

    def portrait(self) -> None:
        with contextlib.suppress(Exception):
            self.driver.orientation = "PORTRAIT"

    def info(self) -> dict:
        caps = self.driver.capabilities
        return {
            "udid": self.udid,
            "platformVersion": caps.get("platformVersion"),
            "deviceName": caps.get("deviceName"),
            "window_pt": self.window_size(),
        }

    def quit(self) -> None:
        self.driver.quit()
