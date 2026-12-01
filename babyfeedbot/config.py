"""Configuration, environment loading, and shared constants."""

from __future__ import annotations

import os
import re
from pathlib import Path

FEED_PRESETS_ML = [20, 40, 60, 80, 100, 120]
FEED_DURATION_PRESETS_MIN = [5, 10, 15, 20, 30]
MED_PRESETS = [
    ("Vitamin D", "☀️ Vitamin D"),
    ("Acetaminophen", "🌡️ Acetaminophen"),
    ("Simethicone", "💨 Simethicone"),
    ("Ibuprofen", "🩺 Ibuprofen"),
    ("Gripe Water", "🌿 Gripe Water"),
]
MED_DOSE_PRESETS: dict[str, list[str]] = {
    "Vitamin D": ["1 drop (400 IU)", "2 drops (800 IU)"],
    "Simethicone": ["0.3 mL (1 dose)", "0.6 mL (2 doses)"],
    "Acetaminophen": ["1.25 mL", "2.5 mL", "3.75 mL", "5 mL"],
    "Ibuprofen": ["1.25 mL", "2.5 mL"],
    "Gripe Water": ["2.5 mL", "5 mL"],
    "default": ["1 dose", "2 doses"],
}

EVENT_LABELS = {
    "feed": "🍼 Feed",
    "diaper": "🧷 Diaper",
    "sleep": "😴 Sleep",
    "wake": "☀️ Wake up",
    "poop": "💩 Poop",
    "meds": "💊 Meds",
}

_RAW_TOKEN_RE = re.compile(r"^\d+:[A-Za-z0-9_-]{20,}$")
_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


def _read_env_value(key: str) -> str:
    val = os.getenv(key, "").strip()
    if val:
        return val
    if _ENV_PATH.exists():
        for raw_line in _ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                if k.strip() == key:
                    return v.strip().strip('"').strip("'")
    return ""


def load_bot_token() -> str:
    """Load Telegram bot token from environment or .env without external libs."""
    for key in ("TELEGRAM_BOT_TOKEN", "BOT_TOKEN", "TOKEN"):
        val = _read_env_value(key)
        if val:
            return val

    if _ENV_PATH.exists():
        for raw_line in _ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if line and not line.startswith("#") and _RAW_TOKEN_RE.match(line):
                return line

    raise RuntimeError(
        "Bot token not found. Put TELEGRAM_BOT_TOKEN=... or raw token in .env."
    )


def load_allowed_chat_ids() -> set[int]:
    """Load optional comma-separated ALLOWED_CHAT_IDS from env or .env."""
    raw = _read_env_value("ALLOWED_CHAT_IDS")
    ids: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if part:
            ids.add(int(part))
    return ids


ALLOWED_CHAT_IDS: set[int] = load_allowed_chat_ids()


def is_chat_allowed(chat_id: int) -> bool:
    """Return True if allowlist is empty or chat_id is in ALLOWED_CHAT_IDS."""
    return not ALLOWED_CHAT_IDS or chat_id in ALLOWED_CHAT_IDS


def _read_env_int(key: str, default: int, min_value: int = 1) -> int:
    raw = _read_env_value(key)
    if not raw:
        return default
    try:
        return max(min_value, int(raw))
    except ValueError:
        return default


TIMEZONE_NAME: str = _read_env_value("TIMEZONE")
DATA_DIR: Path = Path(_read_env_value("DATA_DIR") or Path(__file__).resolve().parent.parent)
RETRY_INTERVAL_SECS: int = _read_env_int("RETRY_INTERVAL_SECS", 30, min_value=1)
STARTUP_TIMEOUT_SECS: int = _read_env_int("STARTUP_TIMEOUT_SECS", 600, min_value=0)
BACKUP_INTERVAL_SECS: int = _read_env_int("BACKUP_INTERVAL_DAYS", 7, min_value=1) * 24 * 3600
