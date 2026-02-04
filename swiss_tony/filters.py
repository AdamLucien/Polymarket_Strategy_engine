from __future__ import annotations

from typing import Any, Dict, List, Optional

from .util import ensure_list


def get_outcomes(market: Dict[str, Any]) -> List[str]:
    return ensure_list(market.get("outcomes"))


def get_clob_token_ids(market: Dict[str, Any]) -> List[str]:
    return ensure_list(market.get("clobTokenIds"))


def is_binary_yes_no(market: Dict[str, Any]) -> bool:
    outcomes = [o.lower() for o in get_outcomes(market)]
    return len(outcomes) == 2 and "yes" in outcomes and "no" in outcomes


def get_token_id_for_outcome(market: Dict[str, Any], outcome: str) -> Optional[str]:
    outcomes = get_outcomes(market)
    tokens = get_clob_token_ids(market)
    if not outcomes or not tokens or len(outcomes) != len(tokens):
        return None
    for o, t in zip(outcomes, tokens):
        if o.strip().lower() == outcome.strip().lower():
            return t
    return None


def is_banned_category(market: Dict[str, Any], banned: List[str]) -> bool:
    banned_set = {b.lower() for b in banned}
    fields = [
        str(market.get("category", "")),
        str(market.get("subcategory", "")),
        str(market.get("marketType", "")),
        str(market.get("sportsMarketTypeV2", "")),
        str(market.get("slug", "")),
        str(market.get("market_slug", "")),
        str(market.get("question", "")),
    ]
    haystack = " ".join(fields).lower()
    return any(b in haystack for b in banned_set)
