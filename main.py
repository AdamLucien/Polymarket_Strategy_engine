"""Example entry point demonstrating plug-and-play strategies."""

from __future__ import annotations

from typing import Dict, List

from strategies import BaseStrategy


def load_strategies(config: Dict[str, Dict]) -> List[BaseStrategy]:
    """Instantiate all registered strategies using per-strategy config.

    Args:
        config: Mapping of strategy class name -> config dict.

    Returns:
        List of instantiated strategy objects.
    """

    instances: List[BaseStrategy] = []
    for name in BaseStrategy.available_strategies():
        instances.append(BaseStrategy.create(name, config=config.get(name, {})))
    return instances


def run_engine(market_data: List[Dict], config: Dict[str, Dict]) -> None:
    """Example engine loop that scans markets and prints payloads.

    Args:
        market_data: List of market dicts from the data source.
        config: Per-strategy configuration mapping.
    """

    for strategy in load_strategies(config):
        opportunities = strategy.analyze_market(market_data)
        for opp in opportunities:
            payload = strategy.generate_payload(opp)
            print(payload)


if __name__ == "__main__":
    # Placeholder: Replace with real market data from Gamma/CLOB.
    run_engine(market_data=[], config={})
