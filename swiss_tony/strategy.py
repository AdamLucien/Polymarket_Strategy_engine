from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Optional

from py_clob_client.order_builder.constants import BUY

from .clob import ClobWrapper
from .filters import get_token_id_for_outcome, is_banned_category, is_binary_yes_no
from .util import now_utc, parse_iso, to_float


@dataclass
class Candidate:
    market_id: str
    question: str
    end_date: datetime
    time_to_expiration_hours: float
    no_token_id: str
    yes_token_id: str
    no_price: float
    yes_price: float
    liquidity: float


def _get_end_date(market: Dict[str, Any]) -> Optional[datetime]:
    for key in ("endDateIso", "endDate", "endDateISO", "closeTime", "closeTimeIso"):
        dt = parse_iso(str(market.get(key, "")))
        if dt is not None:
            return dt
    return None


def _get_liquidity(market: Dict[str, Any]) -> float:
    for key in ("liquidityNum", "volumeNum", "liquidity", "volume"):
        v = to_float(market.get(key), default=0.0)
        if v > 0:
            return v
    return 0.0


def evaluate_market(
    market: Dict[str, Any],
    clob: ClobWrapper,
    cfg: Dict[str, Any],
) -> Optional[Candidate]:
    if not market.get("active", True):
        return None
    if market.get("closed", False):
        return None
    if market.get("acceptingOrders") is False:
        return None
    if market.get("enableOrderBook") is False:
        return None

    banned = cfg["filters"].get("banned_categories", [])
    if is_banned_category(market, banned):
        return None

    if not is_binary_yes_no(market):
        return None

    end_date = _get_end_date(market)
    if end_date is None:
        return None

    now = now_utc()
    time_to_expiration_hours = (end_date - now).total_seconds() / 3600.0
    if time_to_expiration_hours <= 0:
        return None

    liquidity = _get_liquidity(market)
    if liquidity < cfg["filters"]["liquidity_min"]:
        return None

    no_token_id = get_token_id_for_outcome(market, "No")
    yes_token_id = get_token_id_for_outcome(market, "Yes")
    if not no_token_id or not yes_token_id:
        return None

    no_price = clob.get_price(no_token_id, side=BUY)
    yes_price = clob.get_price(yes_token_id, side=BUY)

    no_min = cfg["filters"]["no_min"]
    no_max = cfg["filters"]["no_max"]
    yes_max = cfg["filters"]["yes_max"]
    if not (no_min <= no_price <= no_max):
        return None
    if yes_price > yes_max:
        return None

    # Time Squeeze rule
    ts_hours = cfg["filters"]["time_squeeze_hours"]
    ts_no_min = cfg["filters"]["time_squeeze_no_min"]
    if not (time_to_expiration_hours < ts_hours and no_price > ts_no_min):
        return None

    return Candidate(
        market_id=str(market.get("id")),
        question=str(market.get("question", "")),
        end_date=end_date,
        time_to_expiration_hours=time_to_expiration_hours,
        no_token_id=no_token_id,
        yes_token_id=yes_token_id,
        no_price=no_price,
        yes_price=yes_price,
        liquidity=liquidity,
    )
