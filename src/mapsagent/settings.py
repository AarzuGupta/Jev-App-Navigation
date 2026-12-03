"""Environment and versioned configuration. Secrets are read here and nowhere else."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "config"

SECRET_ENV_VARS = ("TYPESAFE_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY")


@dataclass(frozen=True)
class Settings:
    typesafe_api_key: str | None
    openai_api_key: str | None
    baseline_model: str | None
    baseline_reasoning_effort: str | None
    appium_url: str
    simulator_udid: str | None
    node_bin_dir: str | None
    runs_dir: Path
    image_max_side: int


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env", override=False)
    env = os.environ.get
    return Settings(
        typesafe_api_key=env("TYPESAFE_API_KEY") or None,
        openai_api_key=env("OPENAI_API_KEY") or None,
        baseline_model=env("BASELINE_MODEL") or None,
        baseline_reasoning_effort=env("BASELINE_REASONING_EFFORT") or None,
        appium_url=env("APPIUM_URL") or "http://127.0.0.1:4723",
        simulator_udid=env("SIMULATOR_UDID") or None,
        node_bin_dir=env("NODE_BIN_DIR") or None,
        runs_dir=ROOT / (env("RUNS_DIR") or "runs"),
        image_max_side=int(env("BASELINE_IMAGE_MAX_SIDE") or 1568),
    )


def secret_values() -> list[str]:
    """Current secret values, used only to scrub them from anything written to disk."""
    load_dotenv(ROOT / ".env", override=False)
    return [v for k in SECRET_ENV_VARS if (v := os.environ.get(k)) and len(v) >= 8]


@lru_cache
def load_yaml(rel: str) -> dict:
    return yaml.safe_load((ROOT / rel).read_text())


def eval_config() -> dict:
    return load_yaml("config/eval.v2.yaml")


def pricing_config() -> dict:
    return load_yaml("config/pricing.v1.yaml")


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
