from __future__ import annotations

from typing import Any, Dict, List

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


class GammaClient:
    def __init__(self, base_url: str, timeout: int = 10, max_retries: int = 3):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        retry = Retry(
            total=max_retries,
            backoff_factor=0.5,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET"],
        )
        self.session.mount("https://", HTTPAdapter(max_retries=retry))
        self.timeout = timeout

    def list_markets(self, limit: int = 200, offset: int = 0) -> List[Dict[str, Any]]:
        url = f"{self.base_url}/markets"
        params = {
            "limit": limit,
            "offset": offset,
            "active": True,
            "closed": False,
        }
        resp = self.session.get(url, params=params, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()
