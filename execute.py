import argparse
import inspect
import json
import logging
import os
import sys
from datetime import datetime

from dotenv import load_dotenv
from py_clob_client.client import ClobClient
from py_clob_client.clob_types import OrderArgs, OrderType
from py_clob_client.order_builder.constants import BUY


# --- 1. KONFIGURACE & LOGGING ---
load_dotenv()

# --- SAFETY CONFIG (HARD LIMITS) ---
# Tyto limity jsou "zakodovany v kremiku". Dashboard je nemuze prepsat.
SAFETY_LIMITS = {
    "MAX_USD_PER_ORDER": 10.0,  # Maximální částka na jeden trade (zatím nízko pro testování)
    "MIN_PRICE_NO": 0.50,       # Ochrana proti nákupu příliš rizikových odpadků
    "MAX_PRICE_NO": 0.99,       # Ochrana proti nákupu bez potenciálu (jen poplatky)
}

logger = logging.getLogger("JanitorExecutioner")
logger.setLevel(logging.INFO)
_console = logging.StreamHandler(sys.stdout)
_console.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
logger.handlers = [_console]


def _normalize_payload(payload: dict) -> dict:
    if not isinstance(payload, dict):
        return payload

    # Newer schema: {action, market, execution}
    if "market" in payload and "execution" in payload:
        return payload

    # Flat schema: {action, asset_id, market_slug, execution}
    if "execution" in payload and "asset_id" in payload:
        market = {
            "slug": payload.get("market_slug") or payload.get("slug") or "",
            "asset_id": payload.get("asset_id"),
            "condition_id": payload.get("condition_id") or payload.get("conditionId"),
        }
        meta = payload.get("meta", {})
        return {
            "action": payload.get("action"),
            "market": market,
            "execution": payload.get("execution"),
            "meta": meta,
        }

    return payload


# --- 2. VALIDACE ---

def validate_payload(payload: dict) -> dict:
    payload = _normalize_payload(payload)
    if not isinstance(payload, dict):
        raise ValueError("Payload musi byt JSON objekt.")

    required_keys = ["action", "market", "execution"]
    missing = [k for k in required_keys if k not in payload]
    if missing:
        raise ValueError(f"Payload chybi klicove sekce: {missing}")

    if payload["action"] not in {"BUY_NO", "BUY_YES"}:
        raise ValueError(f"Nepodporovana akce: {payload['action']}")

    market = payload["market"]
    for k in ("slug", "asset_id"):
        if k not in market or not str(market[k]).strip():
            raise ValueError(f"Sekce 'market' chybi '{k}'")

    execution = payload["execution"]
    exec_keys = ["limit_price", "amount_usdc", "order_type"]
    missing_exec = [k for k in exec_keys if k not in execution]
    if missing_exec:
        raise ValueError(f"Sekci 'execution' chybi parametry: {missing_exec}")

    price = float(execution["limit_price"])
    amount = float(execution["amount_usdc"])
    if price <= 0 or price >= 1:
        raise ValueError("limit_price musi byt v intervalu (0, 1)")
    if amount <= 0:
        raise ValueError("amount_usdc musi byt > 0")

    order_type = str(execution.get("order_type", "GTC")).upper()
    if order_type not in {"GTC", "GTD", "FOK", "FAK", "IOC"}:
        raise ValueError(f"Neznamy order_type: {order_type}")

    if "max_slippage" in execution:
        sl = float(execution.get("max_slippage", 0))
        if sl < 0:
            raise ValueError("max_slippage musi byt >= 0")

    return payload


# --- 3. INICIALIZACE KLIENTA ---

def _require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        logger.critical("❌ CHYBA: Chybi %s v .env", name)
        sys.exit(1)
    return value


def init_client() -> ClobClient:
    private_key = _require_env("PRIVATE_KEY")
    api_key = _require_env("POLY_API_KEY")
    api_secret = _require_env("POLY_API_SECRET")
    api_pass = _require_env("POLY_API_PASSPHRASE")

    signature_type = int(os.getenv("SIGNATURE_TYPE", "1"))
    funder = os.getenv("FUNDER") or None

    client = ClobClient(
        "https://clob.polymarket.com",
        key=private_key,
        chain_id=137,
        signature_type=signature_type,
        funder=funder,
    )
    client.set_api_creds(api_key=api_key, api_secret=api_secret, api_passphrase=api_pass)
    return client


# --- 4. EXEKUCE ---

def _resolve_order_type(name: str) -> OrderType:
    value = (name or "GTC").upper()
    if value == "IOC":
        if hasattr(OrderType, "FOK"):
            return OrderType.FOK
        if hasattr(OrderType, "FAK"):
            return OrderType.FAK
        return OrderType.GTC
    return getattr(OrderType, value, OrderType.GTC)


def _supports_kw(fn, name: str) -> bool:
    try:
        return name in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


def _submit_order(client: ClobClient, order_args: OrderArgs, order_type: OrderType, post_only: bool):
    if hasattr(client, "create_and_post_order"):
        fn = client.create_and_post_order
        if _supports_kw(fn, "post_only"):
            return fn(order_args, order_type=order_type, post_only=post_only)
        return fn(order_args, order_type=order_type)

    signed = client.create_order(order_args)
    post_fn = client.post_order
    if _supports_kw(post_fn, "post_only"):
        return post_fn(signed, order_type, post_only=post_only)
    return post_fn(signed, order_type)


def _audit_log(entry: dict) -> None:
    entry = dict(entry)
    entry.setdefault("timestamp", datetime.utcnow().isoformat())
    with open("trades.log", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def execute_order(payload: dict, dry_run: bool = False, auto_confirm: bool = False) -> None:
    payload = validate_payload(payload)

    market = payload["market"]
    exec_params = payload["execution"]

    token_id = market["asset_id"]
    slug = market.get("slug")

    raw_price = float(exec_params["limit_price"])
    amount_usd = float(exec_params["amount_usdc"])
    order_type_str = str(exec_params.get("order_type", "GTC")).upper()
    post_only = bool(exec_params.get("post_only", False))
    max_slippage = float(exec_params.get("max_slippage", 0))

    # --- KILL SWITCH CHECK ---
    if amount_usd > SAFETY_LIMITS["MAX_USD_PER_ORDER"]:
        error_msg = (
            "⛔ KILL-SWITCH AKTIVOVAN: Castka "
            f"${amount_usd} prekrocuje hard-limit ${SAFETY_LIMITS['MAX_USD_PER_ORDER']}"
        )
        logger.critical(error_msg)
        raise ValueError(error_msg)

    if not (SAFETY_LIMITS["MIN_PRICE_NO"] <= raw_price <= SAFETY_LIMITS["MAX_PRICE_NO"]):
        logger.warning(
            "⚠️ CENA MIMO BEZPECNE PASMO: $%s (Limity: %s-%s)",
            raw_price,
            SAFETY_LIMITS["MIN_PRICE_NO"],
            SAFETY_LIMITS["MAX_PRICE_NO"],
        )
        # Pokud chces byt tvrdy, odkomentuj raise:
        # raise ValueError("Cena mimo bezpecne pasmo.")

    final_price = raw_price
    if not post_only and max_slippage > 0:
        final_price = raw_price * (1 + (max_slippage / 100.0))
        if final_price >= 1.0:
            final_price = 0.99

    size = amount_usd / final_price

    order_type = _resolve_order_type(order_type_str)
    if order_type_str == "IOC" and order_type == OrderType.GTC:
        logger.warning("IOC neni podporovane klientem, pouzivam GTC.")

    report = f"""
⚡ EXEKUCNI PROTOKOL ⚡
-------------------------
Mod:        {'DRY RUN (SIMULACE)' if dry_run else 'LIVE TRADE'}
Strategie:  {payload.get('meta', {}).get('strategy', 'N/A')}
Trh:        {slug}
Akce:       {payload.get("action")}
Cena (Base):${raw_price:.3f}
Cena (Limit):${final_price:.3f} (Slippage: {max_slippage}%)
Investice:  ${amount_usd:.2f}
Size:       {size:.2f} shares
Typ:        {order_type_str} -> {order_type}
Post Only:  {post_only}
-------------------------
"""
    print(report)

    if not dry_run and not auto_confirm:
        confirm = input("POTVRDIT EXEKUCI? (y/n): ")
        if confirm.lower() != "y":
            logger.info("⛔ Exekuce zamitnuta uzivatelem.")
            _audit_log({
                "status": "CANCELLED",
                "reason": "user_reject",
                "payload": payload,
            })
            return

    if dry_run:
        logger.info("🔫 DRY RUN: Objednavka by byla odeslana.")
        _audit_log({
            "status": "DRY_RUN",
            "payload": payload,
            "computed": {
                "final_price": final_price,
                "size": size,
                "order_type": order_type_str,
                "post_only": post_only,
            },
        })
        return

    logger.info("🚀 Odesilam objednavku do CLOB...")
    client = init_client()

    order_args = OrderArgs(
        price=final_price,
        size=size,
        side=BUY,
        token_id=token_id,
    )

    resp = _submit_order(client, order_args, order_type=order_type, post_only=post_only)

    logger.info("✅ Objednavka potvrzena: %s", resp.get("orderID"))
    _audit_log({
        "status": "SUCCESS",
        "order_id": resp.get("orderID"),
        "response": resp,
        "payload": payload,
    })


# --- MAIN ---
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="The Janitor Executioner")
    parser.add_argument("--dry-run", action="store_true", help="Pouze simulace, neposila penize.")
    parser.add_argument("--confirm", action="store_true", help="Automaticke potvrzeni (pro boty).")
    args = parser.parse_args()

    print("waiting for JSON payload (stdin)...")
    try:
        input_str = sys.stdin.read()
        if not input_str.strip():
            print("Empty input.")
            sys.exit(0)

        payload = json.loads(input_str)
        execute_order(payload, dry_run=args.dry_run, auto_confirm=args.confirm)

    except json.JSONDecodeError:
        logger.error("Nevalidni JSON na vstupu.")
    except KeyboardInterrupt:
        logger.info("Ukonceno uzivatelem.")
    except Exception as e:
        logger.error("❌ CHYBA EXEKUCE: %s", str(e))
        _audit_log({
            "status": "ERROR",
            "error": str(e),
            "payload": input_str if isinstance(input_str, str) else None,
        })
