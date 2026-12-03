"""Shared turn loop scaffolding: limits, stall/loop detection, history lines."""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass, field


@dataclass
class Limits:
    max_actions: int = 20
    max_seconds: float = 120.0
    stall_unchanged: int = 3
    loop_repeats: int = 2


@dataclass
class StopTracker:
    """Signature-based stall/loop detection (after typesafe-computer-use's stall rules)."""

    limits: Limits
    t0: float = field(default_factory=time.monotonic)
    actions: int = 0
    unchanged: int = 0
    tried: Counter = field(default_factory=Counter)  # (signature, action_key) -> count

    def elapsed(self) -> float:
        return time.monotonic() - self.t0

    def tried_on(self, signature: str) -> list[str]:
        return [k for (sig, k), n in self.tried.items() if sig == signature and n > 0]

    def record(self, before_sig: str, action_key: str, after_sig: str) -> str | None:
        """Record an executed action; return a stop status or None."""
        self.actions += 1
        self.tried[(before_sig, action_key)] += 1
        self.unchanged = self.unchanged + 1 if after_sig == before_sig else 0
        if self.unchanged >= self.limits.stall_unchanged:
            return "stall"
        if self.tried[(before_sig, action_key)] >= self.limits.loop_repeats and after_sig == before_sig:
            return "loop"
        return self.check_budget()

    def check_budget(self) -> str | None:
        if self.actions >= self.limits.max_actions:
            return "action_limit"
        if self.elapsed() >= self.limits.max_seconds:
            return "time_limit"
        return None


def conversation(turns: list[str], current: int) -> list[dict]:
    return [{"turn": i + 1, "user": t} for i, t in enumerate(turns[: current + 1])]
