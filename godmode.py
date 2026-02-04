import datetime
import json

import pandas as pd
import requests
import streamlit as st


# --- 1. VISUAL CORE (VC STYLE) ---
st.set_page_config(layout="wide", page_title="POLY | LONGSHOT", page_icon="🚀")

st.markdown(
    """
<style>
    .stApp {background-color: #050505; color: #e0e0e0;}
    div[data-testid="stMetricValue"] {font-family: 'Courier New', monospace; color: #d63384;}
    div[data-testid="stMetricLabel"] {color: #8b949e; text-transform: uppercase;}
    .stDataFrame {border: 1px solid #333;}
</style>
""",
    unsafe_allow_html=True,
)


def _ensure_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return parsed
        except json.JSONDecodeError:
            return [value]
    return [value]


# --- 2. DATA ENGINE (GAMMA API) ---
@st.cache_data(ttl=30)
def fetch_longshots():
    base_url = "https://gamma-api.polymarket.com/markets"
    all_markets = []

    target_tags = ["crypto", "politics", "global-elections", "middle-east", "science", "business"]

    for tag in target_tags:
        params = {
            "active": "true",
            "closed": "false",
            "tag_slug": tag,
            "limit": 100,
            "order": "volume",
            "ascending": "false",
        }
        try:
            r = requests.get(base_url, params=params, timeout=3)
            if r.status_code == 200:
                data = r.json()
                items = data if isinstance(data, list) else data.get("data", [])
                all_markets.extend(items)
        except Exception:
            continue

    seen = set()
    unique = []
    for m in all_markets:
        mid = m.get("id") or m.get("condition_id") or m.get("slug")
        if mid and mid not in seen:
            seen.add(mid)
            unique.append(m)

    return unique


def _parse_yes_price_and_token(market):
    outcomes = [str(o).lower() for o in _ensure_list(market.get("outcomes"))]
    prices = _ensure_list(market.get("outcomePrices"))
    token_ids = _ensure_list(market.get("clobTokenIds"))

    if "yes" not in outcomes:
        return None, None

    idx = outcomes.index("yes")
    try:
        price_yes = float(prices[idx])
    except Exception:
        return None, None

    token_id = None
    if idx < len(token_ids):
        token_id = str(token_ids[idx])

    return price_yes, token_id


def _parse_end_date(market):
    iso_val = market.get("endDateIso") or market.get("endDate") or market.get("end_date_iso")
    if not iso_val:
        return None
    s = str(iso_val)
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        return datetime.datetime.fromisoformat(s)
    except ValueError:
        return None


def analyze_longshots(raw_data, max_price=0.10, min_vol=1000):
    processed = []
    now = datetime.datetime.now(datetime.timezone.utc)

    for m in raw_data:
        try:
            price_yes, token_id = _parse_yes_price_and_token(m)
            if price_yes is None or token_id is None:
                continue

            if price_yes <= 0.005 or price_yes > max_price:
                continue

            vol = float(m.get("volumeNum", m.get("volume", 0)) or 0)
            if vol < min_vol:
                continue

            end_date = _parse_end_date(m)
            if not end_date:
                continue
            days_left = (end_date - now).total_seconds() / 86400
            if days_left < 0:
                continue

            multiplier = 1.0 / price_yes

            slug = m.get("slug", "")

            processed.append(
                {
                    "Event": m.get("question", ""),
                    "Price_YES": price_yes,
                    "Multiplier": multiplier,
                    "Volume": vol,
                    "Days": days_left,
                    "Slug": slug,
                    "Token_ID": token_id,
                    "Condition_ID": m.get("conditionId", m.get("condition_id", "")),
                    "Link": f"https://polymarket.com/event/{slug}",
                }
            )
        except Exception:
            continue

    return pd.DataFrame(processed)


# --- 3. UI LAYOUT ---
with st.sidebar:
    st.header("🚀 VC COMMAND")
    max_p = st.slider("Max Entry Price ($)", 0.01, 0.20, 0.05, step=0.01)
    min_v = st.number_input("Min Liquidity ($)", 0, 100000, 5000)

    st.info(f"Targeting: Under ${max_p} | >{min_v} Vol")
    st.caption("Strategy: Buy cheap YES, sell on Hype or Hold to 100x.")

st.title("POLYMARKET // LONGSHOT ENGINE")

if st.button("🔥 SCAN FOR 100x"):
    st.cache_data.clear()

with st.spinner("Hunting Black Swans..."):
    raw = fetch_longshots()
    df = analyze_longshots(raw, max_p, min_v)

if not df.empty:
    top_mult = df["Multiplier"].max()
    avg_price = df["Price_YES"].mean()

    k1, k2, k3 = st.columns(3)
    k1.metric("Potential Bets", len(df))
    k2.metric("Max Multiplier", f"{top_mult:.1f}x", delta="Upside")
    k3.metric("Avg Entry Cost", f"${avg_price:.3f}")

    st.subheader("💎 HIDDEN GEMS (Sorted by Potential)")

    st.dataframe(
        df.sort_values(by="Multiplier", ascending=False),
        column_config={
            "Event": st.column_config.TextColumn("Moonshot Event", width="large"),
            "Price_YES": st.column_config.ProgressColumn("Cost (Risk)", min_value=0, max_value=0.2, format="$%.3f"),
            "Multiplier": st.column_config.NumberColumn("Potential Return", format="%.1fx"),
            "Volume": st.column_config.NumberColumn("Liquidity", format="$%d"),
            "Link": st.column_config.LinkColumn("Bet Now", display_text="OPEN ↗"),
        },
        hide_index=True,
        use_container_width=True,
        height=600,
    )

    with st.expander("🛠️ EXECUTION PAYLOAD (BUY YES)", expanded=False):
        sel = st.selectbox("Select Moonshot:", df["Slug"].tolist())
        row = df[df["Slug"] == sel].iloc[0]

        shares = 1.0 / row["Price_YES"]
        potential_win = shares * 1.00

        st.markdown(
            f"""
        **Analysis for $1.00 Investment:**
        - Entry Price: **${row['Price_YES']:.3f}**
        - Shares bought: **{shares:.2f}**
        - **POTENTIAL PAYOUT: ${potential_win:.2f}**
        """
        )

        payload = {
            "action": "BUY_YES",
            "asset_id": str(row["Token_ID"]),
            "market_slug": row["Slug"],
            "execution": {
                "limit_price": float(row["Price_YES"]) + 0.005,
                "amount_usdc": 1.00,
                "order_type": "GTC",
            },
        }
        st.json(payload)

else:
    st.warning("No cheap gems found. Try increasing Max Price.")
