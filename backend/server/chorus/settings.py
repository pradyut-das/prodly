"""Settings and configuration management."""

import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
ENV_FILE = ROOT_DIR / ".env"

class Settings(BaseSettings):
    anthropic_api_key: str = ""
    chorus_anthropic_model: str = "claude-haiku-4-5-20251001"
    chorus_max_output_tokens: int = 500
    chorus_snapshot_chars: int = 4000
    chorus_settle_ms: int = 1500
    chorus_full_page: bool = True
    chorus_max_page_px: int = 2600  # tallest slice a persona looks at (keeps text legible once rescaled)
    chorus_lazy_scroll_passes: int = 4
    chorus_history_chars: int = 400
    chorus_fixture_mode: bool = False
    chorus_max_concurrency: int = 40
    chorus_round_timeout: int = 90
    chorus_seed: int = 42
    chorus_viewport_width: int = 1440   # laptop-sized window, not a phone or a headless default
    chorus_viewport_height: int = 900

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE) if ENV_FILE.exists() else ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

settings = Settings()
