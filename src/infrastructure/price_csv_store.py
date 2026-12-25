"""Price CSVs picked in the UI, copied into data/uploaded_prices so backtests can read them."""
import hashlib
import logging
import re
from io import BytesIO
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

UPLOADED_PRICES_DIR = Path(__file__).resolve().parents[2] / "data" / "uploaded_prices"


def save_price_csv(content: bytes, filename: str) -> dict:
    """Check and store the file; returns its path and what it covers. Raises ValueError if it isn't usable."""
    if not content:
        raise ValueError("The CSV file is empty")
    try:
        prices = pd.read_csv(BytesIO(content), index_col=0, parse_dates=True)
    except Exception as exc:
        raise ValueError(f"Could not read {filename} as CSV: {exc}")
    if prices.empty or not isinstance(prices.index, pd.DatetimeIndex):
        raise ValueError(f"{filename} needs dates in the first column and one column per ticker")

    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(filename).stem)[:60] or "prices"
    path = UPLOADED_PRICES_DIR / f"{hashlib.sha256(content).hexdigest()[:16]}_{stem}.csv"
    UPLOADED_PRICES_DIR.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(content)
    logger.info("Stored uploaded price CSV %s as %s (%s rows, %s tickers)", filename, path, len(prices), len(prices.columns))
    return {
        "path": str(path),
        "tickers": [str(c) for c in prices.columns],
        "start": str(prices.index.min().date()),
        "end": str(prices.index.max().date()),
        "rows": len(prices),
    }
