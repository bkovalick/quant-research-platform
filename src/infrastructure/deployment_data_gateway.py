"""Deployments and their rebalance records, saved as JSON files.

A deployment record is its config file in strategy_configs/deployed/<name>.json with a
"deployment" block added, so it still loads anywhere an experiment config does. Each submitted
rebalance is its own file in data/live/rebalances/, never overwritten.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from models.deployment import Deployment, RebalanceRecord, next_rebalance_date

_ROOT = Path(__file__).resolve().parents[2]
DEPLOYED_DIR = _ROOT / "strategy_configs" / "deployed"
REBALANCE_DIR = _ROOT / "data" / "live" / "rebalances"


class DeploymentDataGateway:
    def __init__(self, deployed_dir: Path = DEPLOYED_DIR, rebalance_dir: Path = REBALANCE_DIR):
        self.deployed_dir = Path(deployed_dir)
        self.rebalance_dir = Path(rebalance_dir)

    def create(self, config: dict, account: str = "alpaca-paper") -> Deployment:
        """Save a new deployment (status pending) with its frozen config.

        Refuses a name that is already active or paused; a pending one (a deploy whose orders
        were never submitted) is replaced. A plain config file with no deployment block is upgraded.
        """
        strategies = config.get("strategies") or []
        if len(strategies) != 1:
            raise ValueError("A deployment holds exactly one strategy")
        name = strategies[0]["name"]
        existing = self.get(name)
        if existing is not None and existing.status != "pending":
            raise ValueError(f"{name} is already deployed ({existing.status} since {existing.inception_date})")

        frozen = {"market_store_config": config["market_store_config"], "strategies": strategies}
        deployment = Deployment(
            name=name, config=frozen, account=account,
            schedule=strategies[0].get("rebalance_problem", {}).get("rebalance_frequency", "quarterly"),
            config_hash=_hash(frozen), git_commit=_git_commit(),
        )
        self._write(deployment)
        return deployment

    def get(self, name: str) -> Optional[Deployment]:
        """The deployment with this name, or None if there is no record (a plain config is not one)."""
        path = self._path(name)
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if "deployment" not in data:
            return None
        return Deployment.from_dict(data["deployment"], _config_of(data))

    def list(self) -> list[Deployment]:
        """Every deployment record, oldest first."""
        found = (self.get(p.stem) for p in sorted(self.deployed_dir.glob("*.json")))
        return sorted((d for d in found if d is not None), key=lambda d: d.created_at)

    def record_submission(self, name: str, result: dict, acks: list[dict],
                          error: Optional[str] = None) -> RebalanceRecord:
        """Save a submitted rebalance and move the deployment's dates on.

        `result` is RebalanceResult.to_dict() plus "submitted_at". Record a partial submit too
        (pass the error): some orders reached the broker, so the history must show them.
        """
        deployment = self.get(name)
        if deployment is None:
            raise ValueError(f"No deployment named {name}")
        submitted_at = result.get("submitted_at") or datetime.now().isoformat(timespec="seconds")
        record = RebalanceRecord(
            deployment=name, reason=result.get("reason", "manual"), as_of=result["as_of"],
            computed_at=result["computed_at"], submitted_at=submitted_at,
            target_weights=result["target_weights"], orders=result["orders"], acks=acks,
            status="partial" if error else "submitted", error=error,
        )
        self.rebalance_dir.mkdir(parents=True, exist_ok=True)
        stamp = submitted_at.replace(":", "").replace("-", "")   # 20261224T121257
        (self.rebalance_dir / f"{stamp}_{name}.json").write_text(json.dumps(record.to_dict(), indent=2), encoding="utf-8")

        today = datetime.fromisoformat(submitted_at).date()
        deployment.status = "active"
        deployment.inception_date = deployment.inception_date or today
        deployment.last_rebalance = today
        deployment.next_rebalance = next_rebalance_date(deployment.schedule, today)
        self._write(deployment)
        return record

    def rebalances(self, name: str) -> list[RebalanceRecord]:
        """A deployment's submitted rebalances, oldest first."""
        files = sorted(self.rebalance_dir.glob(f"*_{name}.json")) if self.rebalance_dir.exists() else []
        return [RebalanceRecord(**json.loads(f.read_text(encoding="utf-8"))) for f in files]

    def latest_targets(self, name: str) -> Optional[dict[str, float]]:
        """The target weights of the deployment's last submitted rebalance (what drift is measured against)."""
        history = self.rebalances(name)
        return history[-1].target_weights if history else None

    def _path(self, name: str) -> Path:
        return self.deployed_dir / f"{name}.json"

    def _write(self, deployment: Deployment) -> None:
        self.deployed_dir.mkdir(parents=True, exist_ok=True)
        data = {"deployment": deployment.to_dict(), **deployment.config}
        self._path(deployment.name).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _config_of(data: dict) -> dict:
    return {k: v for k, v in data.items() if k in ("market_store_config", "strategies")}


def _hash(config: dict) -> str:
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:12]


def _git_commit() -> Optional[str]:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=_ROOT, capture_output=True, text=True, timeout=5)
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None
