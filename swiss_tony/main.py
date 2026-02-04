from __future__ import annotations

import logging
import time
from typing import Any, Dict

from .clob import ClobWrapper
from .config import get_private_key, load_config
from .data_api import DataApiClient
from .gamma import GammaClient
from .risk import RiskManager
from .strategy import evaluate_market
from .executor import apply_stop_loss, place_no_order


def _setup_logging(cfg: Dict[str, Any]) -> None:
    level = getattr(logging, cfg.get("logging", {}).get("level", "INFO").upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )


def run_once(cfg: Dict[str, Any]) -> None:
    logger = logging.getLogger("swiss_tony")

    gamma = GammaClient(
        cfg["api"]["gamma_base"],
        timeout=cfg["api"]["timeout_seconds"],
        max_retries=cfg["api"]["max_retries"],
    )
    data_api = DataApiClient(
        cfg["api"]["data_base"],
        timeout=cfg["api"]["timeout_seconds"],
        max_retries=cfg["api"]["max_retries"],
    )

    private_key = get_private_key(cfg)
    clob = ClobWrapper(
        cfg["api"]["clob_base"],
        private_key=private_key,
        chain_id=int(cfg["wallet"]["chain_id"]),
        signature_type=int(cfg["wallet"]["signature_type"]),
        funder=cfg["wallet"].get("funder", ""),
    )

    dry_run = bool(cfg["execution"]["dry_run"])
    user_address = cfg["wallet"].get("user_address", "")

    positions = data_api.get_positions(user_address)
    stop_losses = apply_stop_loss(positions, clob, cfg, dry_run=dry_run)
    if stop_losses:
        logger.info("Stop-loss actions: %s", stop_losses)

    risk = RiskManager(cfg)

    limit = 100
    offset = 0
    scanned = 0
    max_markets = int(cfg["execution"]["max_markets_per_cycle"])

    while scanned < max_markets:
        markets = gamma.list_markets(limit=limit, offset=offset)
        if not markets:
            break
        for m in markets:
            scanned += 1
            if scanned > max_markets:
                break

            candidate = evaluate_market(m, clob, cfg)
            if not candidate:
                continue

            state = risk.compute_state(positions, candidate.market_id)
            available = risk.available_usdc(state)
            min_order = float(cfg["execution"]["min_order_usdc"])
            if available < min_order:
                logger.info(
                    "Skip %s: available %.2f < min %.2f",
                    candidate.market_id,
                    available,
                    min_order,
                )
                continue

            result = place_no_order(candidate, available, clob, cfg, dry_run=dry_run)
            logger.info(
                "Order %s | market=%s | NO=%.4f YES=%.4f | size_usdc=%.2f | dry=%s",
                "OK" if result else "SKIP",
                candidate.market_id,
                candidate.no_price,
                candidate.yes_price,
                available,
                dry_run,
            )

        offset += limit


def main() -> None:
    cfg = load_config()
    _setup_logging(cfg)
    logger = logging.getLogger("swiss_tony")

    polling = int(cfg["execution"]["polling_seconds"])
    logger.info("Starting SwissTony loop | polling=%ss", polling)

    while True:
        try:
            run_once(cfg)
        except Exception as exc:
            logger.exception("Loop error: %s", exc)
        time.sleep(polling)


if __name__ == "__main__":
    main()
