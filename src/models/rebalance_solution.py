from dataclasses import dataclass
import pandas as pd

@dataclass(frozen=True)
class RebalanceSolution:
    target_weights: pd.Series          # ticker -> weight, for portfolio/reporting
    sell_allocations: dict[int, float]  # lot_id -> sell_fraction, for ledger
    realized_tax_cost: pd.Series            # realized, for diagnostics/objective tracking
    tracking_error: float               # realized, for diagnostics
    held: bool = False                  # True: current weights kept, so don't scale them again

    @classmethod
    def hold(cls, current_weights, tickers) -> "RebalanceSolution":
        """Keep the current weights because there is no new target (no signal, failed solve)."""
        return cls(
            target_weights=pd.Series(current_weights, index=tickers),
            sell_allocations={},
            realized_tax_cost=0.0,
            tracking_error=0.0,
            held=True,
        )
