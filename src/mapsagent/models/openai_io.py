"""OpenAI Responses API wrapper for the screenshot baseline. Usage and the returned model ID are recorded
verbatim; client-level retries are disabled so every network attempt is counted."""

from __future__ import annotations

import base64
import json
import time
import uuid
from typing import Any

from ..trace.schema import ImageRef, ModelCall


class OpenAIVision:
    def __init__(self, model: str, api_key: str | None, reasoning_effort: str | None = None, timeout: float = 60):
        from openai import OpenAI

        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set")
        if not model:
            raise RuntimeError("BASELINE_MODEL is not set")
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.client = OpenAI(api_key=api_key, max_retries=0, timeout=timeout)

    def ask_json(
        self,
        purpose: str,
        system: str,
        user_text: str,
        image_png: bytes | None,
        image_ref: ImageRef | None,
        schema: dict,
        schema_name: str,
        attempt: int = 1,
    ) -> tuple[dict | None, ModelCall]:
        """`image_png=None` sends text only (condition B)."""
        content: list[dict[str, Any]] = [{"type": "input_text", "text": user_text}]
        if image_png is not None:
            b64 = base64.b64encode(image_png).decode("ascii")
            content.append({"type": "input_image", "image_url": f"data:image/png;base64,{b64}", "detail": "high"})
        kwargs: dict[str, Any] = {
            "model": self.model,
            "input": [
                {"role": "developer", "content": [{"type": "input_text", "text": system}]},
                {"role": "user", "content": content},
            ],
            "text": {"format": {"type": "json_schema", "name": schema_name, "schema": schema, "strict": True}},
        }
        if self.reasoning_effort:
            kwargs["reasoning"] = {"effort": self.reasoning_effort}
        logged = {
            **{k: v for k, v in kwargs.items() if k != "input"},
            "input": [
                {"role": "developer", "text": system},
                {"role": "user", "text": user_text, "image": image_ref.model_dump() if image_ref else None},
            ],
        }
        call = ModelCall(
            call_id=uuid.uuid4().hex[:12],
            provider="openai",
            purpose=purpose,
            model_requested=self.model,
            started_at=time.time(),
            latency_s=0.0,
            images_sent=[image_ref] if image_ref else [],
            request=logged,
            attempt=attempt,
        )
        t = time.monotonic()
        try:
            resp = self.client.responses.create(**kwargs)
        except Exception as e:
            call.latency_s = time.monotonic() - t
            call.error = f"{type(e).__name__}: {e}"
            return None, call
        call.latency_s = time.monotonic() - t
        call.model_returned = resp.model
        call.request_id = getattr(resp, "_request_id", None) or resp.id
        u = resp.usage
        if u is not None:
            call.input_tokens = u.input_tokens
            call.output_tokens = u.output_tokens
            itd = getattr(u, "input_tokens_details", None)
            otd = getattr(u, "output_tokens_details", None)
            call.cached_input_tokens = getattr(itd, "cached_tokens", None) if itd else None
            call.reasoning_tokens = getattr(otd, "reasoning_tokens", None) if otd else None
        text = resp.output_text
        call.response = {"output_text": text, "status": resp.status, "id": resp.id}
        try:
            return json.loads(text), call
        except (json.JSONDecodeError, TypeError) as e:
            call.error = f"unparseable output: {e}"
            return None, call
