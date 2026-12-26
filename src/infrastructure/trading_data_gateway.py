"""Which strategy sent which order to the shared broker account, and how it filled (SQLite)."""
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parents[2] / "data" / "live" / "trading.db"
FINAL_STATUSES = ("filled", "canceled", "expired", "rejected", "replaced")   # Alpaca won't change these any more

SCHEMA = """
CREATE TABLE IF NOT EXISTS deployments (
    name          TEXT PRIMARY KEY,
    starting_cash REAL NOT NULL DEFAULT 100000,
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS orders (
    id              TEXT PRIMARY KEY,                             -- the broker's order id
    deployment      TEXT NOT NULL REFERENCES deployments(name),
    symbol          TEXT NOT NULL,
    side            TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    quantity        REAL NOT NULL,                                -- what was asked for
    status          TEXT NOT NULL DEFAULT 'sent',
    filled_quantity REAL NOT NULL DEFAULT 0,                      -- what was traded so far
    filled_price    REAL,
    sent_at         TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


class TradingDataGateway:
    def __init__(self, path: Path = DB_PATH):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, isolation_level=None)    # every statement is saved right away
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(SCHEMA)

    def add_deployment(self, name: str) -> None:
        """Register a strategy. Deploying a pending one again keeps the row it already has."""
        self._db.execute("INSERT OR IGNORE INTO deployments (name) VALUES (?)", (name,))

    def get_deployment_names(self) -> list[str]:
        rows = self._db.execute("SELECT name FROM deployments").fetchall()
        return [name for (name,) in rows]

    def starting_cash(self, deployment: str) -> float:
        row = self._db.execute("SELECT starting_cash FROM deployments WHERE name = ?", (deployment,)).fetchone()
        if row is None:
            raise ValueError(f"No deployment named {deployment} in the trading database; deploy it first")
        return row[0]

    def save_order(self, order_id: str, deployment: str, symbol: str, side: str, quantity: float) -> None:
        self._db.execute("INSERT INTO orders (id, deployment, symbol, side, quantity) VALUES (?, ?, ?, ?, ?)",
                         (order_id, deployment, symbol, side, quantity))

    def update_order(self, order_id: str, status: str, filled_quantity: float, filled_price: float | None) -> None:
        self._db.execute("UPDATE orders SET status = ?, filled_quantity = ?, filled_price = ? WHERE id = ?",
                         (status, filled_quantity, filled_price, order_id))

    def open_orders(self, deployment: str) -> list[str]:
        """Ids of the deployment's orders that can still fill."""
        marks = ", ".join("?" * len(FINAL_STATUSES))
        rows = self._db.execute(f"SELECT id FROM orders WHERE deployment = ? AND status NOT IN ({marks})",
                                (deployment, *FINAL_STATUSES))
        return [order_id for (order_id,) in rows]

    def pending_orders(self, deployment: str) -> list[dict]:
        """The deployment's orders that can still fill."""
        marks = ", ".join("?" * len(FINAL_STATUSES))
        rows = self._db.execute(
            f"SELECT symbol, side, quantity, filled_quantity, status FROM orders "
            f"WHERE deployment = ? AND status NOT IN ({marks}) ORDER BY symbol", (deployment, *FINAL_STATUSES))
        return [dict(zip(("symbol", "side", "quantity", "filled_quantity", "status"), row)) for row in rows]

    def fills(self, deployment: str) -> list[tuple[str, float, float]]:
        """(symbol, quantity, price) of everything the deployment traded, oldest first. Sells are negative."""
        return self._db.execute(
            "SELECT symbol, CASE side WHEN 'buy' THEN filled_quantity ELSE -filled_quantity END, filled_price "
            "FROM orders WHERE deployment = ? AND filled_quantity > 0 ORDER BY rowid", (deployment,)).fetchall()
