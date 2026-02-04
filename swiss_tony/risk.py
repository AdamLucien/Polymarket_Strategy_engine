from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List

from .util import to_float


@dataclass
class RiskState:
    total_exposure: float
    market_exposure: float
    max_risk_per_market: float
    max_total_exposure: float


class RiskManager:
    def __init__(self, cfg: Dict[str, Any]):
        self.cfg = cfg

    def _position_value(self, pos: Dict[str, Any]) -> float:
        for key in ("currentValue", "value", "initialValue"):
            v = to_float(pos.get(key), default=0.0)
            if v > 0:
                return v
        return 0.0

    def total_exposure(self, positions: List[Dict[str, Any]]) -> float:
        return sum(self._position_value(p) for p in positions)

    def market_exposure(self, positions: List[Dict[str, Any]], market_id: str) -> float:
        total = 0.0
        for p in positions:
            if str(p.get("marketId", "")) == str(market_id):
                total += self._position_value(p)
        return total

    def compute_state(self, positions: List[Dict[str, Any]], market_id: str) -> RiskState:
        capital = float(self.cfg["risk"]["capital_usdc"])
        max_risk_per_market = capital * float(self.cfg["risk"]["max_risk_per_market_pct"])
        max_total_exposure = capital * float(self.cfg["risk"]["max_total_exposure_pct"])
        total_exposure = self.total_exposure(positions)
        market_exposure = self.market_exposure(positions, market_id)
        return RiskState(
            total_exposure=total_exposure,
            market_exposure=market_exposure,
            max_risk_per_market=max_risk_per_market,
            max_total_exposure=max_total_exposure,
        )

    def available_usdc(self, state: RiskState) -> float:
        remaining_market = state.max_risk_per_market - state.market_exposure
        remaining_total = state.max_total_exposure - state.total_exposure
        return max(0.0, min(remaining_market, remaining_total))
