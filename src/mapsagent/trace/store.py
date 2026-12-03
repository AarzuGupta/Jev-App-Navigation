"""On-disk layout of one run:

runs/<run_id>/
  meta.json          RunMeta
  steps.jsonl        one Step per device action decision
  calls.jsonl        one ModelCall per network request to a model (incl. retries)
  turns.json         list[TurnResult]
  grade.json         RunGrade (written by the grader, never by an agent)
  frames/            captured screenshots (captured != transmitted)
  sent/              exact images transmitted to a model
  ax/                raw XCUITest page source XML
  obs/               filtered observations and exact model inputs
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from pydantic import BaseModel

from .redact import redact
from .schema import ImageRef, ModelCall, RunGrade, RunMeta, Step, TurnResult


class RunStore:
    def __init__(self, root: Path):
        self.root = root
        for sub in ("frames", "sent", "ax", "obs"):
            (root / sub).mkdir(parents=True, exist_ok=True)
        self.t0 = time.monotonic()

    # ---- clock -------------------------------------------------------------
    def now(self) -> float:
        return round(time.monotonic() - self.t0, 4)

    # ---- artifacts ---------------------------------------------------------
    def rel(self, p: Path) -> str:
        return str(p.relative_to(self.root))

    def save_frame(self, name: str, png: bytes) -> str:
        p = self.root / "frames" / f"{name}.png"
        p.write_bytes(png)
        return self.rel(p)

    def save_sent_image(self, name: str, data: bytes, width: int, height: int, ext: str = "png") -> ImageRef:
        p = self.root / "sent" / f"{name}.{ext}"
        p.write_bytes(data)
        return ImageRef(path=self.rel(p), sha256=hashlib.sha256(data).hexdigest(), width=width, height=height)

    def save_ax(self, name: str, xml: str) -> str:
        p = self.root / "ax" / f"{name}.xml"
        p.write_text(xml)
        return self.rel(p)

    def save_json(self, sub: str, name: str, obj) -> str:
        p = self.root / sub / f"{name}.json"
        p.write_text(json.dumps(redact(obj), indent=2, default=str))
        return self.rel(p)

    # ---- records -----------------------------------------------------------
    def _append(self, fname: str, model: BaseModel) -> None:
        with (self.root / fname).open("a") as f:
            f.write(json.dumps(redact(model.model_dump(mode="json"))) + "\n")

    def add_call(self, call: ModelCall) -> None:
        self._append("calls.jsonl", call)

    def add_step(self, step: Step) -> None:
        self._append("steps.jsonl", step)

    def write_meta(self, meta: RunMeta) -> None:
        (self.root / "meta.json").write_text(json.dumps(redact(meta.model_dump(mode="json")), indent=2))

    def write_turns(self, turns: list[TurnResult]) -> None:
        (self.root / "turns.json").write_text(json.dumps([t.model_dump(mode="json") for t in turns], indent=2))


# ---- readers (replay, grader, metrics) --------------------------------------


def _jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]


class LoadedRun:
    def __init__(self, root: Path):
        self.root = root
        self.meta = RunMeta.model_validate_json((root / "meta.json").read_text())
        self.steps = [Step.model_validate(d) for d in _jsonl(root / "steps.jsonl")]
        self.calls = [ModelCall.model_validate(d) for d in _jsonl(root / "calls.jsonl")]
        tp = root / "turns.json"
        self.turns = [TurnResult.model_validate(d) for d in json.loads(tp.read_text())] if tp.exists() else []
        gp = root / "grade.json"
        self.grade = RunGrade.model_validate_json(gp.read_text()) if gp.exists() else None

    def path(self, rel: str | None) -> Path | None:
        return self.root / rel if rel else None


def find_runs(base: Path) -> list[Path]:
    return sorted(p.parent for p in base.rglob("meta.json"))
