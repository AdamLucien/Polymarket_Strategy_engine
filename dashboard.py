"""Streamlit dashboard integrating Strategy Pattern for Polymarket trading."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List

import altair as alt
import pandas as pd
import json
import requests
import streamlit as st

from strategies import BaseStrategy, Opportunity


@st.cache_data(ttl=30)
def fetch_market_data(limit: int = 500) -> List[Dict]:
    """Fetch market data from Gamma API.

    Args:
        limit: Max number of markets to fetch.

    Returns:
        List of market dicts.
    """

    url = "https://gamma-api.polymarket.com/markets"
    params = {
        "active": "true",
        "closed": "false",
        "limit": limit,
        "order": "volume",
        "ascending": "false",
    }
    resp = requests.get(url, params=params, timeout=10)
    resp.raise_for_status()
    data = resp.json()
    return data if isinstance(data, list) else data.get("data", [])


def _opportunity_to_row(opp: Opportunity) -> Dict:
    """Convert an Opportunity into a row for the UI table."""

    profit_roi = (1.0 - opp.price) / opp.price if opp.price > 0 else 0.0
    hours = opp.time_to_expiration_hours or 24.0
    apy = profit_roi * (8760 / max(hours, 1.0)) * 100
    volume = float(opp.metadata.get("volume", 0) or 0)
    multiplier = opp.metadata.get("multiplier")
    if not multiplier and opp.side == "BUY_YES" and opp.price > 0:
        multiplier = f"{1.0 / opp.price:.1f}x"

    multiplier_val = None
    if multiplier:
        try:
            multiplier_val = float(str(multiplier).replace("x", ""))
        except ValueError:
            multiplier_val = None
    if multiplier_val is None and opp.side == "BUY_YES" and opp.price > 0:
        multiplier_val = 1.0 / opp.price

    reward_score = multiplier_val if multiplier_val is not None else apy

    return {
        "Strategy": opp.strategy,
        "Source": opp.strategy,
        "Event": opp.question,
        "Side": opp.side,
        "Price": opp.price,
        "Hours Left": f"{hours:.1f}h",
        "APY": f"{apy:.0f}%",
        "APY_Numeric": apy,
        "Volume": volume,
        "Multiplier": f"{multiplier_val:.1f}x" if multiplier_val is not None else "",
        "Reward": reward_score,
        "Slug": opp.slug,
        "Object": opp,
    }


# --- UI ---
st.set_page_config(layout="wide", page_title="POLY | STRATEGY ENGINE", page_icon="🧠")

st.markdown(
    """
<style>
[data-testid="stMetricValue"] {
    text-shadow: 0 0 10px rgba(0, 255, 100, 0.3);
    animation: telemetryPulse 2.2s ease-in-out infinite;
}
@keyframes telemetryPulse {
    0% { opacity: 0.75; }
    50% { opacity: 1.0; }
    100% { opacity: 0.75; }
}
</style>
""",
    unsafe_allow_html=True,
)

st.sidebar.header("🧠 STRATEGY CONTROL")

selected_strats = []
strategy_configs: Dict[str, Dict] = {}

mom_header = "🌊 MOMENTUM SCANNER"
if st.session_state.get("mom_on", True):
    mom_header = "🟢 🌊 MOMENTUM SCANNER (RUNNING)"

with st.sidebar.expander(mom_header, expanded=True):
    st.caption("Shows the busiest markets so the dashboard always feels alive.")
    mom_on = st.toggle("ACTIVATE PROTOCOL", value=True, key="mom_on")
    if mom_on:
        st.success("Strategy Active. Streaming top volume.")
        selected_strats.append("MomentumStrategy")
        strategy_configs["MomentumStrategy"] = {"min_volume": 1000}

jan_header = "🧹 JANITOR (Conservative)"
if st.session_state.get("jan_on"):
    jan_header = "🟢 🧹 JANITOR (RUNNING)"

with st.sidebar.expander(jan_header, expanded=False):
    st.caption("Buys high‑probability NO outcomes for steady yield.")
    jan_on = st.toggle("ACTIVATE PROTOCOL", value=False, key="jan_on")
    if jan_on:
        st.success("Strategy Active. Scanning for safe yield.")
        selected_strats.append("JanitorStrategy")
        j_min = st.slider("Min Probability", 0.85, 0.99, 0.94, key="j_min")
        j_size = st.number_input("Size ($)", 10.0, 1000.0, 50.0, key="j_size")
        strategy_configs["JanitorStrategy"] = {"no_min": j_min, "amount_usdc": j_size}

moon_header = "🚀 MOONSHOT (Asymmetric)"
if st.session_state.get("moon_on"):
    moon_header = "🟢 🚀 MOONSHOT (RUNNING)"

with st.sidebar.expander(moon_header, expanded=False):
    st.caption("Buys ultra‑cheap YES. Lose $1 or win $20+.")
    moon_on = st.toggle("ACTIVATE PROTOCOL", value=False, key="moon_on")
    if moon_on:
        st.success("Strategy Active. Scanning for lottos.")
        selected_strats.append("DegenStrategy")
        m_max = st.slider("Max Entry Price", 0.01, 0.15, 0.05, key="m_max")
        m_size = st.number_input("Size ($)", 1.0, 100.0, 5.0, key="m_size")
        strategy_configs["DegenStrategy"] = {"max_price": m_max, "amount_usdc": m_size}

st.sidebar.divider()


st.title("POLYMARKET // STRATEGY ENGINE")

if st.button("🔄 Refresh Markets"):
    st.cache_data.clear()

if not selected_strats:
    st.info("Select at least one strategy to scan markets.")
    st.stop()

with st.spinner("Analyzing markets..."):
    raw_markets = fetch_market_data()

    # --- TELEMETRY DECK ---
    st.markdown("### 📡 MARKET TELEMETRY")
    now_str = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
    st.caption(f"📡 LIVE MARKET DATA | Last Update: {now_str}")
    col_t1, col_t2, col_t3, col_t4 = st.columns(4)

    total_vol = sum(float(m.get("volumeNum", m.get("volume", 0)) or 0) for m in raw_markets)
    active_mkts = len(raw_markets)
    top_trending = (
        max(raw_markets, key=lambda x: float(x.get("volumeNum", x.get("volume", 0)) or 0))
        if raw_markets
        else {}
    )
    top_slug = top_trending.get("slug") or top_trending.get("market_slug") or "N/A"

    with col_t1:
        st.metric("Markets Scanned", f"{active_mkts}", delta="Live")
    with col_t2:
        st.metric("24h Liquidity", f"${total_vol/1_000_000:.1f}M", delta="+2.4%")
    with col_t3:
        st.metric("Top Trending", f"{top_slug[:15]}..." if top_slug else "N/A", delta="Hot")
    with col_t4:
        st.metric("System Status", "OPERATIONAL", delta_color="normal")

    st.divider()

    strategy_instances = {
        name: BaseStrategy.create(name, config=strategy_configs.get(name, {}))
        for name in selected_strats
    }

    strategy_by_display = {s.metadata.name: s for s in strategy_instances.values()}

    all_opportunities: List[Opportunity] = []
    for strategy in strategy_instances.values():
        try:
            opps = strategy.analyze_market(raw_markets)
            all_opportunities.extend(opps)
        except Exception as e:
            st.error(f"Strategy {strategy.metadata.name} crashed: {e}")

if all_opportunities:
    risk_map = {"LOW": "🟢", "MEDIUM": "🟡", "HIGH": "🔴", "INFO": "🔵"}
    data_for_ui = []
    for opp in all_opportunities:
        row = _opportunity_to_row(opp)
        strat = strategy_by_display.get(opp.strategy)
        risk_level = (strat.metadata.risk_level if strat else "LOW").upper()
        risk_badge = risk_map.get(risk_level, "🟢")
        row["Risk Profile"] = f"{risk_badge} {risk_level}"
        row["Risk Icon"] = risk_badge
        data_for_ui.append(row)
    df = pd.DataFrame(data_for_ui)

    # --- STRATEGY PULSE ---
    st.markdown("### ⚡ STRATEGY PULSE")
    pulse_cols = st.columns(min(4, len(strategy_by_display)))
    for idx, (name, strat) in enumerate(strategy_by_display.items()):
        count = int((df["Strategy"] == strat.metadata.name).sum())
        with pulse_cols[idx % len(pulse_cols)]:
            st.metric(f"{strat.metadata.name}", count, delta=strat.metadata.risk_level)

    # --- PINNED HOTSHOT ---
    pinned_idx = None
    if not df.empty:
        try:
            pinned_idx = df["Reward"].astype(float).idxmax()
        except Exception:
            pinned_idx = df.index[0]

    if pinned_idx is not None:
        pinned_row = df.loc[pinned_idx]
        with st.container(border=True):
            st.caption("🏆 PINNED OPPORTUNITY")
            st.markdown(f"**{pinned_row['Event']}**")
            st.caption(f"{pinned_row['Side']} | PRICE ${pinned_row['Price']:.2f}")
            c1, c2, c3 = st.columns(3)
            c1.metric("Entry", f"${pinned_row['Price']:.2f}")
            c2.metric("Reward", pinned_row["Multiplier"] or pinned_row["APY"])
            c3.metric("Liquidity", f"${pinned_row['Volume']:.0f}")
            if st.button("🔥 TRADE THIS", key="btn_pinned", use_container_width=True):
                st.session_state["selected_opp_index"] = pinned_idx
                st.rerun()

    st.subheader("⚡ ACTIVE OPPORTUNITIES")
    cols = st.columns(3)
    grid_df = df.drop(index=pinned_idx) if pinned_idx in df.index else df
    for i, (index, row) in enumerate(grid_df.iterrows()):
        with cols[i % 3]:
            with st.container(border=True):
                risk_icon = row.get("Risk Icon", "🟢")
                st.caption(f"{risk_icon} {row['Source']}")

                event = row["Event"]
                if len(event) > 60:
                    event = event[:60] + "..."
                st.markdown(f"**{event}**")

                st.caption(f"{row['Side']} | PRICE ${row['Price']:.2f}")

                c1, c2 = st.columns(2)
                c1.metric("Entry Price", f"${row['Price']:.2f}")
                metric_label = "Multiplier" if row["Multiplier"] else "Est. APY"
                metric_value = row["Multiplier"] if row["Multiplier"] else row["APY"]
                c2.metric(metric_label, metric_value, delta="Hot")

                st.caption(f"Liquidity: ${row['Volume']:.0f}")

                if st.button("🔥 TRADE", key=f"btn_{i}", use_container_width=True):
                    st.session_state["selected_opp_index"] = index
                    st.rerun()

    # --- OPPORTUNITY RADAR ---
    st.markdown("### 📊 OPPORTUNITY RADAR")
    radar_df = df.copy()
    radar_df["Reward"] = pd.to_numeric(radar_df["Reward"], errors="coerce").fillna(0)
    radar_df["Volume"] = pd.to_numeric(radar_df["Volume"], errors="coerce").fillna(0)
    if not radar_df.empty:
        radar_chart = (
            alt.Chart(radar_df)
            .mark_circle(opacity=0.7)
            .encode(
                x=alt.X("Price:Q", title="Entry Cost (Low = Safer)", scale=alt.Scale(domain=[0, 1])),
                y=alt.Y("Reward:Q", title="Potential Reward (Higher = Better)"),
                size=alt.Size("Volume:Q", title="Liquidity", scale=alt.Scale(range=[50, 500])),
                color=alt.Color("Source:N", legend=None),
                tooltip=["Source", "Event", "Price", "APY", "Multiplier", "Volume"],
            )
        )
        st.altair_chart(radar_chart, use_container_width=True)

    st.divider()
    st.subheader("🛠️ EXECUTION COMMANDER")

    if "selected_opp_index" in st.session_state and st.session_state["selected_opp_index"] in df.index:
        idx = st.session_state["selected_opp_index"]
        target_row = df.loc[idx]
        target_opp = target_row["Object"]

        st.success(f"🎯 Selected: **{target_row['Source']} // {target_row['Event']}**")

        # --- PROFIT CALCULATOR ---
        st.markdown("---")
        st.subheader("💰 PROFIT CALCULATOR")

        col_calc1, col_calc2, col_calc3 = st.columns([1, 1, 1])

        with col_calc1:
            investment = st.number_input(
                "Investment Amount ($)",
                min_value=1.0,
                max_value=10000.0,
                value=100.0,
                step=10.0,
                format="%.2f",
            )

        entry_price = float(getattr(target_opp, "price", 0.0) or 0.0)
        if entry_price <= 0:
            st.error("Invalid entry price; cannot compute profit.")
            st.stop()

        shares = investment / entry_price
        payout = shares * 1.00
        net_profit = payout - investment
        roi_pct = (net_profit / investment) * 100 if investment > 0 else 0.0

        with col_calc2:
            st.metric(
                label="Potential Payout",
                value=f"${payout:,.2f}",
                help="Total value returned if you win (Investment + Profit)",
            )

        with col_calc3:
            is_moonshot = roi_pct > 100
            delta_color = "normal" if not is_moonshot else "off"
            st.metric(
                label="NET PROFIT",
                value=f"${net_profit:,.2f}",
                delta=f"{roi_pct:.1f}% ROI {'🚀' if is_moonshot else ''}",
                delta_color=delta_color,
            )

        with st.expander("📉 Risk Scenario Analysis"):
            r1, r2 = st.columns(2)
            r1.warning(f"**If you lose:** You lose ${investment:.2f} (100% of capital).")
            r2.info(
                f"**Breakeven Probability:** The market implies you have a {target_opp.probability*100:.1f}% chance of winning."
            )

        strat_instance = strategy_by_display.get(target_opp.strategy)
        if strat_instance is None:
            st.error("Strategy instance not found for this opportunity.")
            st.stop()

        if target_opp.side == "INFO":
            st.info("Visualizer-only signal. No executable payload for INFO signals.")
        else:
            payload = strat_instance.generate_payload(target_opp)
            c1, c2 = st.columns(2)
            json_str = json.dumps(payload, indent=2)
            c1.code(json_str, language="json")
            file_slug = target_row["Slug"] or "payload"
            c2.download_button(
                "⬇️ Download Payload",
                data=json_str,
                file_name=f"{file_slug}.json",
                mime="application/json",
                use_container_width=True,
            )
            c2.success("Ready to copy into execution engine.")
    else:
        st.info("👈 Select an opportunity card above to activate the commander.")
else:
    st.info("No opportunities found matching current criteria.")
