"""Keep credentials out of traces. Applied to every request/response before it is written."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..settings import secret_values

SENSITIVE_KEYS = {"authorization", "api_key", "apikey", "x-api-key", "openai_api_key", "typesafe_api_key"}
REDACTED = "[REDACTED]"


def redact(obj: Any, secrets: list[str] | None = None) -> Any:
    secrets = secret_values() if secrets is None else secrets
    if isinstance(obj, dict):
        return {k: (REDACTED if str(k).lower() in SENSITIVE_KEYS else redact(v, secrets)) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [redact(v, secrets) for v in obj]
    if isinstance(obj, str):
        for s in secrets:
            if s in obj:
                obj = obj.replace(s, REDACTED)
        return obj
    return obj


def find_secrets(root: Path, secrets: list[str] | None = None) -> list[Path]:
    """Files under `root` that contain any current secret value (should always be empty)."""
    secrets = secret_values() if secrets is None else secrets
    hits = []
    for p in root.rglob("*"):
        if p.is_file() and p.suffix in {".json", ".jsonl", ".txt", ".md", ".xml", ".log", ".yaml"}:
            text = p.read_text(errors="ignore")
            if any(s in text for s in secrets):
                hits.append(p)
    return hits
