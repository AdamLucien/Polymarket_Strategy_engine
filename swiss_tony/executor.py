from __future__ import annotations

from typing import Any, Dict, List, Optional

from py_clob_client.order_builder.constants import BUY, SELL

from .clob import ClobWrapper
from .strategy import Candidate
from .util import to_float


def _position_outcome(pos: Dict[str, Any]) -> str:
    return str(pos.get("outcome", pos.get("position", ""))).lower()


def _position_token_id(pos: Dict[str, Any]) -> Optional[str]:
    for key in ("asset", "tokenId", "token_id"):
        if pos.get(key):
            return str(pos.get(key))
    return None


def _position_size(pos: Dict[str, Any]) -> float:
    for key in ("size", "shares", "quantity"):
        v = to_float(pos.get(key), default=0.0)
        if v > 0:
            return v
    return 0.0


def place_no_order(
    candidate: Candidate,
    usdc_amount: float,
    clob: ClobWrapper,
    cfg: Dict[str, Any],
    dry_run: bool,
) -> Optional[dict]:
    if usdc_amount <= 0:
        return None

    max_slip = float(cfg["execution"]["max_slippage"])
    limit_price = min(candidate.no_price * (1 + max_slip), cfg["filters"]["no_max"])
    size = usdc_amount / limit_price

    if dry_run:
        return {
            "dry_run": True,
            "token_id": candidate.no_token_id,
            "price": limit_price,
            "size": size,
            "side": BUY,
        }

    return clob.buy_no(candidate.no_token_id, price=limit_price, size=size)


def apply_stop_loss(
    positions: List[Dict[str, Any]],
    clob: ClobWrapper,
    cfg: Dict[str, Any],
    dry_run: bool,
) -> List[dict]:
    stop_loss = float(cfg["risk"]["stop_loss_no"])
    results = []

    for pos in positions:
        outcome = _position_outcome(pos)
        if outcome and "no" not in outcome:
            continue
        token_id = _position_token_id(pos)
        if not token_id:
            continue
        size = _position_size(pos)
        if size <= 0:
            continue

        bid = clob.get_price(token_id, side=SELL)
        if bid >= stop_loss:
            continue

        if dry_run:
            results.append({
                "dry_run": True,
                "token_id": token_id,
                "price": bid,
                "size": size,
                "side": SELL,
            })
        else:
            results.append(clob.sell_no(token_id, price=bid, size=size))

    return results
