from __future__ import annotations

from typing import Optional

from py_clob_client.client import ClobClient
from py_clob_client.clob_types import OrderArgs, OrderType
from py_clob_client.order_builder.constants import BUY, SELL


class ClobWrapper:
    def __init__(
        self,
        host: str,
        private_key: Optional[str] = None,
        chain_id: int = 137,
        signature_type: int = 0,
        funder: str = "",
    ):
        self.host = host
        self.private_key = private_key
        self.chain_id = chain_id
        self.signature_type = signature_type
        self.funder = funder
        self.client = self._init_client()

    def _init_client(self) -> ClobClient:
        if not self.private_key:
            return ClobClient(self.host)
        client = ClobClient(
            self.host,
            key=self.private_key,
            chain_id=self.chain_id,
            signature_type=self.signature_type,
            funder=self.funder or None,
        )
        client.set_api_creds(client.create_or_derive_api_creds())
        return client

    def get_price(self, token_id: str, side: str) -> float:
        return float(self.client.get_price(token_id, side=side))

    def place_limit_order(self, token_id: str, price: float, size: float, side: str) -> dict:
        order = OrderArgs(token_id=token_id, price=price, size=size, side=side)
        signed = self.client.create_order(order)
        return self.client.post_order(signed, OrderType.GTC)

    def buy_no(self, token_id: str, price: float, size: float) -> dict:
        return self.place_limit_order(token_id, price, size, BUY)

    def sell_no(self, token_id: str, price: float, size: float) -> dict:
        return self.place_limit_order(token_id, price, size, SELL)
