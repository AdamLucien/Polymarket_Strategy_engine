from __future__ import annotations

import os
from typing import Any, Dict

import yaml


def load_config(path: str = "config.yaml") -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data


def get_private_key(cfg: Dict[str, Any]) -> str:
    env_name = cfg.get("wallet", {}).get("private_key_env", "PM_PRIVATE_KEY")
    return os.environ.get(env_name, "")
