"""Trace records. Everything the replay and metrics show is read from these, never recomputed from a model."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

RunMode = Literal["live", "offline", "fixture"]
RectSource = Literal["ax", "box"]
# A: baseline. B: structured_llm. C: jev_choice. C+box follow-up: jev_choice_box. eval.v1 Jev: jev.
AgentName = Literal["baseline", "structured_llm", "jev_choice", "jev_choice_box", "jev"]


class ImageRef(BaseModel):
    """An image that was TRANSMITTED to a model. Stored as a local path + hash, never as base64."""

    path: str
    sha256: str
    width: int
    height: int


class ModelCall(BaseModel):
    call_id: str
    provider: Literal["openai", "typesafe"]
    purpose: str  # e.g. "baseline_step", "jev_step", "jev_box", "smoke_choice"
    model_requested: str
    model_returned: str | None = None
    request_id: str | None = None
    started_at: float
    latency_s: float
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_input_tokens: int | None = None
    reasoning_tokens: int | None = None
    images_sent: list[ImageRef] = Field(default_factory=list)
    request: dict[str, Any] = Field(default_factory=dict)  # redacted
    response: dict[str, Any] | None = None
    error: str | None = None
    attempt: int = 1


class Rect(BaseModel):
    """A rectangle in iOS points, with where it came from."""

    x: float
    y: float
    w: float
    h: float
    source: RectSource
    label: str | None = None
    confidence: float | None = None  # Box confidence only

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.w / 2, self.y + self.h / 2)

    def contains(self, x: float, y: float) -> bool:
        return self.x <= x <= self.x + self.w and self.y <= y <= self.y + self.h


class Action(BaseModel):
    kind: Literal[
        "tap",
        "long_press",
        "double_tap",
        "type_text",
        "swipe",
        "drag",
        "dismiss_keyboard",
        "finish",
        "stuck",
        "noop",
    ]
    x_pt: float | None = None
    y_pt: float | None = None
    text: str | None = None
    direction: Literal["up", "down", "left", "right"] | None = None
    target_id: str | None = None
    label: str  # short, human-readable ("tap 'Directions'")


class Alternative(BaseModel):
    option: str
    label: str
    probability: float


class ChoiceSummary(BaseModel):
    question: str
    choice: str
    choice_label: str
    probability: float | None  # None when the API returns no probabilities (condition B)
    confidence: float | None
    top: list[Alternative]


class BoxSummary(BaseModel):
    target_key: str
    target_description: str
    box: dict[str, float]  # fractions as returned
    confidence: float | None
    visible_probability: float | None
    rect_pt: Rect
    accepted: bool


class Step(BaseModel):
    run_id: str
    agent: AgentName
    turn: int
    index: int  # within turn
    t_start: float  # seconds since run start
    t_end: float
    pre_frame: str
    post_frame: str | None = None
    observation: str | None = None  # path to filtered observation JSON (jev) or None
    model_input: str | None = None  # path to exactly what the model(s) received, redacted
    signature: str
    action: Action
    rects: list[Rect] = Field(default_factory=list)
    choices: list[ChoiceSummary] = Field(default_factory=list)
    box: BoxSummary | None = None
    call_ids: list[str] = Field(default_factory=list)
    timings: dict[str, float] = Field(default_factory=dict)  # observe, infer, act, settle, retry
    flags: list[str] = Field(default_factory=list)
    reason: str | None = None  # baseline's own stated reason, if any


class TurnResult(BaseModel):
    turn: int
    instruction: str
    status: Literal["done", "stuck", "action_limit", "time_limit", "stall", "loop", "error", "unattempted"]
    elapsed_s: float
    actions: int
    terminal_frame: str | None = None
    terminal_ax: str | None = None
    detail: str | None = None


class RunMeta(BaseModel):
    run_id: str
    agent: AgentName
    journey_id: str
    split: str
    mode: RunMode
    started_at: float
    models: dict[str, str | None]
    config_versions: dict[str, str]
    config_hashes: dict[str, str]
    git_sha: str | None = None
    device: dict[str, Any] = Field(default_factory=dict)
    start_evidence: dict[str, Any] = Field(default_factory=dict)
    eval_batch: str | None = None
    order_in_pair: int | None = None
    repeat: int | None = None
    infra_failures: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class FactResult(BaseModel):
    verdict: Literal["pass", "fail", "needs_review"]
    evidence: str


class TurnGrade(BaseModel):
    turn: int
    origin: FactResult
    destination: FactResult
    walking: FactResult
    route_displayed: FactResult
    verdict: Literal["pass", "fail", "needs_review", "unattempted"]
    agent_declared_done: bool
    false_finish: bool


class RunGrade(BaseModel):
    run_id: str
    grader_version: str
    turns: list[TurnGrade]
    journey_verdict: Literal["pass", "fail", "needs_review"]
