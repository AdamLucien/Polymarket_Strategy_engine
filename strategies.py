"""Strategy module for Polymarket trading bots.

This module defines the Strategy Design Pattern interface and two example
strategies. New strategies can be added by creating a class that inherits
from `BaseStrategy`; it will auto-register and become available to the engine.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, ClassVar, Dict, Iterable, List, Optional


@dataclass(frozen=True)
class StrategyMetadata:
    """Descriptive metadata for a strategy.

    Attributes:
        name: Human-readable strategy name.
        description: One-line description of the strategy's edge.
        risk_level: Qualitative risk label (e.g., "LOW", "MEDIUM", "HIGH").
    """

    name: str
    description: str
    risk_level: str


@dataclass
class Opportunity:
    """Represents a trade candidate produced by a strategy.

    Attributes:
        strategy: Name of the strategy that produced this opportunity.
        market_id: Unique market identifier (Gamma id or condition id).
        slug: Market slug for human reference.
        question: Market question/event description.
        side: Trade action side (e.g., "BUY_NO" or "BUY_YES").
        price: Limit price for the intended action.
        probability: Implied probability of the selected outcome.
        token_id: CLOB token id for the selected outcome.
        expires_at: UTC timestamp when the market closes.
        time_to_expiration_hours: Time to expiration in hours.
        metadata: Optional extra diagnostic fields for logging/analysis.
    """

    strategy: str
    market_id: str
    slug: str
    question: str
    side: str
    price: float
    probability: float
    token_id: Optional[str]
    expires_at: Optional[datetime]
    time_to_expiration_hours: Optional[float]
    metadata: Dict[str, Any] = field(default_factory=dict)


class BaseStrategy(ABC):
    """Abstract base class for all strategies.

    Implementations must provide:
    - analyze_market: scan a list of markets and return qualifying opportunities
    - generate_payload: convert an Opportunity into an execution payload
    - metadata: strategy identity and description
    """

    _registry: ClassVar[Dict[str, "BaseStrategy"]] = {}

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        # Auto-register subclasses for plug & play discovery
        if cls.__name__ != "BaseStrategy":
            BaseStrategy._registry[cls.__name__] = cls

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        """Initialize the strategy.

        Args:
            config: Optional configuration dict (e.g., thresholds, sizing).
        """

        self.config = config or {}

    @property
    @abstractmethod
    def metadata(self) -> StrategyMetadata:
        """Return strategy metadata.

        Returns:
            StrategyMetadata containing name/description/risk_level.
        """

    @abstractmethod
    def analyze_market(self, market_data: Iterable[Dict[str, Any]]) -> List[Opportunity]:
        """Analyze markets and return a list of opportunities.

        Args:
            market_data: Iterable of market dictionaries from the data API.

        Returns:
            List of Opportunity objects suitable for execution.
        """

    @abstractmethod
    def generate_payload(self, opportunity: Opportunity) -> Dict[str, Any]:
        """Generate an execution payload from an Opportunity.

        Args:
            opportunity: The trade candidate selected by the strategy.

        Returns:
            Dict payload compatible with the execution script.
        """

    @classmethod
    def available_strategies(cls) -> List[str]:
        """Return a list of registered strategy class names.

        Returns:
            List of strategy class names.
        """

        return sorted(cls._registry.keys())

    @classmethod
    def create(cls, name: str, config: Optional[Dict[str, Any]] = None) -> "BaseStrategy":
        """Factory method to instantiate a registered strategy by name.

        Args:
            name: Class name of the strategy.
            config: Optional configuration dict.

        Returns:
            Instantiated strategy.

        Raises:
            KeyError: If the strategy name is not registered.
        """

        strategy_cls = cls._registry[name]
        return strategy_cls(config=config)


class JanitorStrategy(BaseStrategy):
    """High-probability, low-risk strategy focused on buying NO.

    Criteria (defaults):
    - NO price >= 0.95
    - Market must be active and not closed
    """

    @property
    def metadata(self) -> StrategyMetadata:
        return StrategyMetadata(
            name="Janitor",
            description="Buys high-probability NO outcomes for steady yield.",
            risk_level="LOW",
        )

    def analyze_market(self, market_data: Iterable[Dict[str, Any]]) -> List[Opportunity]:
        opportunities: List[Opportunity] = []
        min_vol = float(self.config.get("min_volume", 1))
        min_vol = float(self.config.get("min_volume", 1))
        no_min = float(self.config.get("no_min", 0.95))

        for m in market_data:
            if not _is_active(m):
                continue

            price_no, price_yes = _extract_no_yes_price(m)
            if price_no is None or price_yes is None:
                continue

            if price_no < no_min:
                continue

            token_id = _extract_token_id(m, outcome="no")
            expires_at = _parse_end_date(m)
            tte_hours = _time_to_expiration_hours(expires_at)

            opportunities.append(
                Opportunity(
                    strategy=self.metadata.name,
                    market_id=str(_market_id(m)),
                    slug=str(m.get("slug", "")),
                    question=str(m.get("question", "")),
                    side="BUY_NO",
                    price=price_no,
                    probability=price_no,
                    token_id=token_id,
                    expires_at=expires_at,
                    time_to_expiration_hours=tte_hours,
                    metadata={"price_yes": price_yes},
                )
            )

        return opportunities

    def generate_payload(self, opportunity: Opportunity) -> Dict[str, Any]:
        amount_usdc = float(self.config.get("amount_usdc", 1.0))
        order_type = self.config.get("order_type", "GTC")
        post_only = bool(self.config.get("post_only", True))
        max_slippage = float(self.config.get("max_slippage", 0.0))

        return {
            "meta": {"strategy": self.metadata.name, "risk_level": self.metadata.risk_level},
            "action": opportunity.side,
            "market": {
                "slug": opportunity.slug,
                "market_id": opportunity.market_id,
                "asset_id": opportunity.token_id,
            },
            "execution": {
                "limit_price": opportunity.price,
                "amount_usdc": amount_usdc,
                "order_type": order_type,
                "post_only": post_only,
                "max_slippage": max_slippage,
            },
        }


class SniperStrategy(BaseStrategy):
    """Short-horizon strategy exploiting time decay and mispricing.

    Criteria (defaults):
    - Time to expiration <= 24 hours
    - NO price >= 0.80 (mispricing threshold)
    """

    @property
    def metadata(self) -> StrategyMetadata:
        return StrategyMetadata(
            name="Sniper",
            description="Targets short-dated mispricings with time decay edge.",
            risk_level="MEDIUM",
        )

    def analyze_market(self, market_data: Iterable[Dict[str, Any]]) -> List[Opportunity]:
        opportunities: List[Opportunity] = []
        max_hours = float(self.config.get("max_hours", 24.0))
        no_min = float(self.config.get("no_min", 0.80))

        for m in market_data:
            if not _is_active(m):
                continue

            expires_at = _parse_end_date(m)
            tte_hours = _time_to_expiration_hours(expires_at)
            if tte_hours is None or tte_hours > max_hours:
                continue

            price_no, price_yes = _extract_no_yes_price(m)
            if price_no is None or price_yes is None:
                continue

            if price_no < no_min:
                continue

            token_id = _extract_token_id(m, outcome="no")

            opportunities.append(
                Opportunity(
                    strategy=self.metadata.name,
                    market_id=str(_market_id(m)),
                    slug=str(m.get("slug", "")),
                    question=str(m.get("question", "")),
                    side="BUY_NO",
                    price=price_no,
                    probability=price_no,
                    token_id=token_id,
                    expires_at=expires_at,
                    time_to_expiration_hours=tte_hours,
                    metadata={"price_yes": price_yes},
                )
            )

        return opportunities

    def generate_payload(self, opportunity: Opportunity) -> Dict[str, Any]:
        amount_usdc = float(self.config.get("amount_usdc", 1.0))
        order_type = self.config.get("order_type", "IOC")
        post_only = bool(self.config.get("post_only", False))
        max_slippage = float(self.config.get("max_slippage", 0.5))

        return {
            "meta": {"strategy": self.metadata.name, "risk_level": self.metadata.risk_level},
            "action": opportunity.side,
            "market": {
                "slug": opportunity.slug,
                "market_id": opportunity.market_id,
                "asset_id": opportunity.token_id,
            },
            "execution": {
                "limit_price": opportunity.price,
                "amount_usdc": amount_usdc,
                "order_type": order_type,
                "post_only": post_only,
                "max_slippage": max_slippage,
            },
        }


class MomentumStrategy(BaseStrategy):
    """Activity scanner. FORCE FEEDS data to the UI."""

    @property
    def metadata(self) -> StrategyMetadata:
        return StrategyMetadata(
            name="MomentumScanner",
            description="Market activity visualizer (Top Volume).",
            risk_level="INFO",
        )

    def analyze_market(self, market_data: Iterable[Dict[str, Any]]) -> List[Opportunity]:
        opportunities: List[Opportunity] = []

        sorted_markets = sorted(
            market_data,
            key=lambda x: float(x.get("volumeNum", x.get("volume", 0)) or 0),
            reverse=True,
        )

        for m in sorted_markets[:50]:
            if m.get("closed") is True:
                continue

            vol = float(m.get("volumeNum", m.get("volume", 0)) or 0)
            if vol < float(self.config.get("min_volume", 1)):
                continue

            price_no, price_yes = _extract_no_yes_price(m)
            if price_no is None:
                price_no = 0.5
            if price_yes is None:
                price_yes = 0.5

            token_id = _extract_token_id(m, "no") or "N/A"

            opportunities.append(
                Opportunity(
                    strategy=self.metadata.name,
                    market_id=str(_market_id(m)),
                    slug=str(m.get("slug", "")),
                    question=str(m.get("question", ""))[:60] + "...",
                    side="INFO",
                    price=price_no,
                    probability=price_no,
                    token_id=token_id,
                    expires_at=_parse_end_date(m),
                    time_to_expiration_hours=_time_to_expiration_hours(_parse_end_date(m)),
                    metadata={"volume": vol, "note": "High Vol"},
                )
            )

        return opportunities

    def generate_payload(self, opportunity: Opportunity) -> Dict[str, Any]:
        return {}


class DegenStrategy(BaseStrategy):
    """Finds 'lotto tickets': cheap YES options with asymmetric upside."""

    @property
    def metadata(self) -> StrategyMetadata:
        return StrategyMetadata(
            name="Moonshot",
            description="Finds cheap YES tokens (< $0.10) with asymmetric upside.",
            risk_level="HIGH",
        )

    def analyze_market(self, market_data: Iterable[Dict[str, Any]]) -> List[Opportunity]:
        opportunities: List[Opportunity] = []
        max_price = float(self.config.get("max_price", 0.10))

        for m in market_data:
            if not _is_active(m):
                continue

            price_no, price_yes = _extract_no_yes_price(m)
            if price_yes is None:
                continue

            if 0.005 < price_yes <= max_price:
                token_id = _extract_token_id(m, "yes")
                expires_at = _parse_end_date(m)
                tte_hours = _time_to_expiration_hours(expires_at)

                opportunities.append(
                    Opportunity(
                        strategy=self.metadata.name,
                        market_id=str(_market_id(m)),
                        slug=str(m.get("slug", "")),
                        question=str(m.get("question", "")),
                        side="BUY_YES",
                        price=price_yes,
                        probability=price_yes,
                        token_id=token_id,
                        expires_at=expires_at,
                        time_to_expiration_hours=tte_hours,
                        metadata={"multiplier": f"{1.0/price_yes:.1f}x"},
                    )
                )

        return opportunities

    def generate_payload(self, opportunity: Opportunity) -> Dict[str, Any]:
        """Generate a payload tuned for moonshot entries."""

        amount_usdc = float(self.config.get("amount_usdc", 1.0))
        return {
            "meta": {"strategy": self.metadata.name, "risk_level": self.metadata.risk_level},
            "action": opportunity.side,
            "market": {"slug": opportunity.slug, "asset_id": opportunity.token_id},
            "execution": {
                "limit_price": opportunity.price + float(self.config.get("slippage_bps", 0.01)),
                "amount_usdc": amount_usdc,
                "order_type": "GTC",
            },
        }


# -------------------------
# Helper functions
# -------------------------

def _is_active(market: Dict[str, Any]) -> bool:
    return bool(market.get("active", True)) and not bool(market.get("closed", False))


def _market_id(market: Dict[str, Any]) -> str:
    return str(market.get("id") or market.get("condition_id") or market.get("conditionId") or "")


def _parse_end_date(market: Dict[str, Any]) -> Optional[datetime]:
    iso_val = market.get("endDateIso") or market.get("endDate") or market.get("end_date_iso")
    if iso_val:
        s = str(iso_val)
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        try:
            return datetime.fromisoformat(s)
        except ValueError:
            return None

    end_epoch_ms = market.get("end_epoch_ms") or market.get("endEpochMs")
    if end_epoch_ms:
        return datetime.fromtimestamp(float(end_epoch_ms) / 1000, tz=timezone.utc)

    return None


def _time_to_expiration_hours(expires_at: Optional[datetime]) -> Optional[float]:
    if not expires_at:
        return None

    # Ensure both sides are timezone-aware (force UTC for naive datetimes)
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    now = datetime.now(timezone.utc)
    return (expires_at - now).total_seconds() / 3600.0


def _extract_no_yes_price(market: Dict[str, Any]) -> tuple[Optional[float], Optional[float]]:
    outcomes = market.get("outcomes")
    prices = market.get("outcomePrices")

    if outcomes and prices:
        try:
            outcomes_list = [str(o).lower() for o in outcomes]
            prices_list = [float(p) for p in prices]
            if "yes" in outcomes_list and "no" in outcomes_list:
                yes_idx = outcomes_list.index("yes")
                no_idx = outcomes_list.index("no")
                return prices_list[no_idx], prices_list[yes_idx]
        except Exception:
            pass

    price_yes = market.get("price_yes")
    price_no = market.get("price_no")
    if price_no is not None:
        try:
            return float(price_no), float(price_yes) if price_yes is not None else 1.0 - float(price_no)
        except Exception:
            return None, None

    if price_yes is not None:
        try:
            price_yes_f = float(price_yes)
            return 1.0 - price_yes_f, price_yes_f
        except Exception:
            return None, None

    return None, None


def _extract_token_id(market: Dict[str, Any], outcome: str) -> Optional[str]:
    outcome = outcome.lower()
    outcomes = market.get("outcomes")
    token_ids = market.get("clobTokenIds")
    if outcomes and token_ids:
        try:
            outcomes_list = [str(o).lower() for o in outcomes]
            if outcome in outcomes_list:
                idx = outcomes_list.index(outcome)
                if idx < len(token_ids):
                    return str(token_ids[idx])
        except Exception:
            pass

    tokens = market.get("tokens")
    if isinstance(tokens, list):
        for t in tokens:
            if str(t.get("outcome", "")).strip().lower() == outcome:
                return str(t.get("token_id") or t.get("tokenId") or t.get("id"))

    return None
