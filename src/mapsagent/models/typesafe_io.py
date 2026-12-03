"""Every TypeSafe request goes through here, so each Choice / Box call is timed, counted, and logged.

SDK-level retries are disabled (the SDK default is 2 silent retries); a single retry on transient errors is
done here instead, and logged as its own call so extra network calls are visible in the metrics.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from ..trace.schema import ImageRef, ModelCall

IMAGES_HEADER = {"TypeSafe-Danger-Zone-Images": "true"}


def _dump_questions(questions: dict) -> dict:
    out = {}
    for k, q in questions.items():
        out[k] = q.model_dump(mode="json", exclude_none=True) if hasattr(q, "model_dump") else q
    return out


class JevClient:
    def __init__(self, model: str, api_key: str | None, timeout: float = 30.0, max_attempts: int = 2):
        from typesafe_sdk import RetryPolicy, TypeSafeClient

        if not api_key:
            raise RuntimeError("TYPESAFE_API_KEY is not set")
        self.model = model
        self.max_attempts = max_attempts
        self.client = TypeSafeClient(api_key=api_key, model=model, retry=RetryPolicy(max_retries=0, timeout=timeout))

    def ask(
        self,
        purpose: str,
        state: Any,
        questions: dict,
        state_for_log: Any | None = None,
        images: list[ImageRef] | None = None,
    ) -> tuple[Any | None, list[ModelCall]]:
        """Returns (response or None, one ModelCall per network attempt)."""
        from typesafe_sdk import (
            TypeSafeAPIConnectionError,
            TypeSafeAPITimeoutError,
            TypeSafeInternalServerError,
            TypeSafeRateLimitError,
        )

        transient = (
            TypeSafeAPIConnectionError,
            TypeSafeAPITimeoutError,
            TypeSafeInternalServerError,
            TypeSafeRateLimitError,
        )
        calls: list[ModelCall] = []
        logged_request = {
            "model": self.model,
            "state": state if state_for_log is None else state_for_log,
            "questions": _dump_questions(questions),
            "images_header": bool(images),
        }
        for attempt in range(1, self.max_attempts + 1):
            started = time.time()
            t = time.monotonic()
            call = ModelCall(
                call_id=uuid.uuid4().hex[:12],
                provider="typesafe",
                purpose=purpose,
                model_requested=self.model,
                started_at=started,
                latency_s=0.0,
                images_sent=list(images or []),
                request=logged_request,
                attempt=attempt,
            )
            try:
                resp = self.client.system_one(
                    state=state,
                    questions=questions,
                    extra_headers=IMAGES_HEADER if images else None,
                )
            except transient as e:
                call.latency_s = time.monotonic() - t
                call.error = f"{type(e).__name__}: {e}"
                calls.append(call)
                if attempt < self.max_attempts:
                    time.sleep(1.0)
                    continue
                return None, calls
            except Exception as e:  # non-transient: bad request, auth, permission
                call.latency_s = time.monotonic() - t
                call.error = f"{type(e).__name__}: {e}"
                calls.append(call)
                return None, calls
            call.latency_s = time.monotonic() - t
            call.model_returned = resp.model
            call.request_id = getattr(resp, "request_id", None)
            call.input_tokens = resp.usage.input_tokens
            call.output_tokens = resp.usage.output_tokens
            call.response = resp.model_dump(mode="json", exclude={"raw_http_response"})
            calls.append(call)
            return resp, calls
        return None, calls
