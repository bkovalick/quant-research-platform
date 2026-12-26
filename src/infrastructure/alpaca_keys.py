"""The Alpaca API keys: environment variables if set, otherwise the file the Live page saves.

The file sits beside the trading database in data/live/ (ignored by Git), because the orders in that
database belong to the account these keys open.
"""
import json
import os
from pathlib import Path
from typing import Optional

KEYS_PATH = Path(__file__).resolve().parents[2] / "data" / "live" / "alpaca_keys.json"


def load_keys() -> Optional[tuple[str, str]]:
    """(key, secret), or None if no account is connected yet."""
    key, secret = os.environ.get("ALPACA_API_KEY"), os.environ.get("ALPACA_API_SECRET")
    if key and secret:
        return key, secret
    if KEYS_PATH.exists():
        saved = json.loads(KEYS_PATH.read_text(encoding="utf-8"))
        return saved["key"], saved["secret"]
    return None


def save_keys(key: str, secret: str) -> None:
    KEYS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(os.open(KEYS_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump({"key": key, "secret": secret}, f)
