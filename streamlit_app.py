import math

import streamlit as st

try:
    from position_size_calculator import (
        MARKETS, MAINTENANCE_MARGIN_RATE, calculate, decimals_of, fmt_price,
    )
except ImportError:
    st.error("position_size_calculator.py must sit in the same folder as this app.")
    st.stop()

st.set_page_config(page_title="Position Size", page_icon="📐", layout="centered",
                   initial_sidebar_state="collapsed")

# ---------------------------------------------------------------
# DEFAULT RISK RULES (all derived from your numbers, nothing fixed in dollars)
#   Personal account : max loss per trade = the risk % you chose
#                      daily limit        = LOSSES_PER_DAY x that amount
#   Prop firm        : daily limit        = DAILY_BUFFER x the firm's limit
#                      max loss per trade = daily limit / LOSSES_PER_DAY
# ---------------------------------------------------------------
LOSSES_PER_DAY = 3
DAILY_BUFFER = 0.60

SHORT_NAMES = {
    "1": "Forex: EURUSD, GBPUSD, AUDUSD",
    "2": "Forex: USDJPY, USDCAD, USDCHF",
    "3": "Cross: EURGBP, AUDNZD",
    "4": "Cross: EURJPY, GBPCAD",
    "5": "Gold: XAUUSD",
    "6": "Crypto: BTC, ETH, SOL...",
    "7": "Stocks",
}
PRICE_HINT = {"1": "1.1500", "2": "150.00", "3": "0.8500", "4": "165.00",
              "5": "4000", "6": "80000", "7": "100"}

st.markdown(
    "<style>"
    ".stApp{background:#f5f8fd;}"
    "[data-testid='stMainBlockContainer'],.block-container{"
    "padding:3.5rem .6rem 5rem!important;max-width:560px!important;}"
    "[data-testid='stVerticalBlockBorderWrapper']{padding:.6rem!important;}"
    "[data-testid='stNumberInputStepUp'],[data-testid='stNumberInputStepDown']{display:none;}"
    "[data-testid='stNumberInput'] input,[data-testid='stTextInput'] input{font-size:16px;}"
    ".rcard{background:#fff;border:1px solid #d5dcea;border-radius:12px;padding:12px 12px;margin:0 0 12px;}"
    ".rhead{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:#5b6b86;margin-bottom:6px;}"
    ".rrow{display:flex;justify-content:space-between;align-items:flex-start;gap:10px;"
    "padding:7px 0;border-top:1px solid #eef1f7;font-size:15px;}"
    ".rhead+.rrow{border-top:none;}"
    ".rrow span{color:#4a5a75;min-width:0;flex:1 1 auto;overflow-wrap:anywhere;}"
    ".rrow small{font-size:12px;line-height:1.4;}"
    ".rrow b{text-align:right;color:#12203a;flex:0 0 auto;white-space:nowrap;}"
    ".big{font-size:clamp(24px,8vw,34px);font-weight:700;color:#12203a;line-height:1.1;"
    "overflow-wrap:anywhere;}"
    ".tag{display:inline-block;padding:3px 12px;border-radius:999px;font-size:13px;font-weight:700;}"
    ".long{background:#e3f4ea;color:#1b7f4b;}.short{background:#fdeaea;color:#b3261e;}"
    ".good{color:#1b7f4b!important;}.bad{color:#b3261e!important;}"
    "</style>",
    unsafe_allow_html=True,
)


# ----------------------------- helpers -----------------------------
def parse_number(text, label):
    """Return (value, error). Empty text is not an error, it is just missing."""
    text = (text or "").strip().replace(",", "")
    if text == "":
        return None, None
    try:
        value = float(text)
    except ValueError:
        return None, f"{label}: numbers only, like {PRICE_HINT[market_key]}"
    if not math.isfinite(value) or value <= 0:
        return None, f"{label}: enter a number above 0"
    return value, None


def derive_limits(balance, risk_pct, mode, firm_daily):
    """Return (max loss per trade, daily limit, explanation) or None."""
    if mode == "Prop firm":
        if firm_daily is None:
            return None
        daily = firm_daily * DAILY_BUFFER
        per_trade = daily / LOSSES_PER_DAY
        basis = (f"Daily limit = {DAILY_BUFFER * 100:g}% of the firm's limit, kept as a "
                 f"buffer. Max loss per trade = daily limit / {LOSSES_PER_DAY}.")
    else:
        if balance is None:
            return None
        per_trade = balance * risk_pct / 100.0
        daily = per_trade * LOSSES_PER_DAY
        basis = (f"Max loss per trade = your {risk_pct:g}% risk. "
                 f"Daily limit = {LOSSES_PER_DAY} such losses.")
    return per_trade, daily, basis


def money(x):
    return f"${x:,.2f}"


def signed(x):
    return f"{'+' if x >= 0 else '-'}${abs(x):,.2f}"


def fmt_size(size, unit):
    if unit == "lots":
        return f"{size:,.2f} lots"
    if unit == "shares":
        return f"{size:,.0f} shares"
    return f"{size:,.4f} coins"


def card(inner):
    return f"<div class='rcard'>{inner}</div>"


def row(label, value, tone=""):
    return f"<div class='rrow'><span>{label}</span><b class='{tone}'>{value}</b></div>"


# ------------------------------ page ------------------------------
st.markdown("## Position Size Calculator")
st.caption("Results appear at the bottom as you fill in the form.")

# ---- Trade setup ----
with st.container(border=True):
    st.subheader("Trade setup")
    market_key = st.selectbox("Market", list(MARKETS), format_func=lambda k: SHORT_NAMES[k],
                              key="market")
    market = MARKETS[market_key]
    st.caption(market["name"])
    is_spot = False
    if market_key == "6":
        is_spot = st.radio("Instrument", ["Perpetual (linear)", "Spot"], horizontal=True,
                           key="crypto_type") == "Spot"
    uses_leverage = market["leveraged"] and not is_spot

    balance = st.number_input("Account balance ($)", min_value=0.0, value=None,
                              placeholder="e.g. 10000", key="balance")
    if balance is not None and balance <= 0:
        balance = None

    entry_text = st.text_input("Entry price", placeholder=f"e.g. {PRICE_HINT[market_key]}",
                               key="entry")
    stop_text = st.text_input("Stop-loss price", placeholder=f"e.g. {PRICE_HINT[market_key]}",
                              key="stop")
    entry, entry_err = parse_number(entry_text, "Entry")
    stop, stop_err = parse_number(stop_text, "Stop loss")
    for err in (entry_err, stop_err):
        if err:
            st.error(err)

    long_trade = None
    if entry is not None and stop is not None:
        if entry == stop:
            st.error("Entry and stop loss cannot be the same price.")
        else:
            long_trade = stop < entry
            st.markdown(
                f"<span class='tag {'long' if long_trade else 'short'}'>"
                f"{'LONG' if long_trade else 'SHORT'}</span> "
                "<span style='color:#5b6b86;font-size:13px'>detected from your stop</span>",
                unsafe_allow_html=True)

    leverage = None
    if uses_leverage:
        leverage = st.number_input("Leverage (1:x, use 1 for spot)", min_value=1, max_value=5000,
                                   value=None, step=1, placeholder="e.g. 100", key="leverage")
    conv_rate = None
    if market["quote"] in ("cross_direct", "cross_inverse"):
        label = ("Price of the pair that converts the quote currency to USD (EURGBP: GBPUSD)"
                 if market["quote"] == "cross_direct"
                 else "USD pair price (EURJPY: USDJPY, GBPCAD: USDCAD)")
        conv_rate = st.number_input(label, min_value=0.0, value=None, format="%.5f",
                                    placeholder="e.g. 1.35", key="conv")
        if conv_rate is not None and conv_rate <= 0:
            conv_rate = None

# ---- Risk ----
with st.container(border=True):
    st.subheader("Risk")
    risk_pct = st.number_input("Risk per trade (%)", min_value=0.01, max_value=100.0,
                               value=1.0, step=0.1, key="risk_pct")
    loss_today = st.number_input("Loss already taken today ($)", min_value=0.0, value=0.0,
                                 key="loss_today")
    use_limits = st.toggle("Apply loss limits", value=True, key="use_limits")

    max_risk = daily_limit = None
    firm = None
    limit_mode = "Personal account"
    if use_limits:
        limit_mode = st.radio("Account type", ["Personal account", "Prop firm"],
                              horizontal=True, key="limit_mode")
        if limit_mode == "Prop firm":
            firm_value = st.number_input("Prop firm's daily loss limit ($)", min_value=0.0,
                                         value=None, placeholder="e.g. 500", key="firm_daily")
            firm = firm_value if firm_value and firm_value > 0 else None
        derived = derive_limits(balance, risk_pct, limit_mode, firm)
        if derived is None:
            st.caption("Enter "
                       + ("the firm's daily limit" if limit_mode == "Prop firm"
                          else "your balance")
                       + " to see your limits.")
        else:
            per_trade, daily, basis = derived
            if st.toggle("Edit limits manually", value=False, key="edit_limits"):
                max_risk = st.number_input(
                    "Max loss per trade ($)", min_value=0.01, value=round(per_trade, 2),
                    key=f"cap_{limit_mode}_{per_trade:.2f}")
                daily_limit = st.number_input(
                    "Daily loss limit ($)", min_value=0.01, value=round(daily, 2),
                    key=f"daily_{limit_mode}_{daily:.2f}")
            else:
                max_risk, daily_limit = per_trade, daily
                st.markdown(card(
                    "<div class='rhead'>Your limits (auto)</div>"
                    + row("Max loss per trade", money(per_trade))
                    + row("Daily loss limit", money(daily))), unsafe_allow_html=True)
                st.caption(basis)

    with st.expander("Fees, order size and margin settings"):
        base_fees = market["fees"]
        fee_entry = st.number_input("Entry fee (% of trade value)", min_value=0.0,
                                    value=float(base_fees["entry_pct"]), step=0.01,
                                    format="%.3f", key=f"fee_entry_{market_key}")
        fee_tp = st.number_input("Take-profit exit fee (%)", min_value=0.0,
                                 value=float(base_fees["tp_pct"]), step=0.01,
                                 format="%.3f", key=f"fee_tp_{market_key}")
        fee_stop = st.number_input("Stop exit fee (%)", min_value=0.0,
                                   value=float(base_fees["stop_pct"]), step=0.01,
                                   format="%.3f", key=f"fee_stop_{market_key}")
        fee_lot = 0.0
        if market["unit"] == "lots":
            fee_lot = st.number_input("Commission per lot, per side ($)", min_value=0.0,
                                      value=float(base_fees["per_lot"]), step=0.5,
                                      key=f"fee_lot_{market_key}")
        st.markdown("**Order size rules**")
        qty_step = st.number_input("Quantity step", min_value=0.00000001,
                                   value=float(market["step"]), format="%g",
                                   key=f"qty_step_{market_key}")
        qty_min = st.number_input("Minimum order size", min_value=0.00000001,
                                  value=float(market["min_size"]), format="%g",
                                  key=f"qty_min_{market_key}")
        st.caption("Copy both from your exchange or broker for this exact symbol. "
                   "They differ by coin and by exchange.")
        mmr_pct = MAINTENANCE_MARGIN_RATE * 100
        if uses_leverage:
            mmr_pct = st.number_input("Maintenance margin (%)", min_value=0.0, max_value=99.0,
                                      value=MAINTENANCE_MARGIN_RATE * 100, step=0.1,
                                      key="mmr")
        if market_key == "6":
            st.caption("Crypto fees shown are examples. Replace them with your exchange's fees.")
        st.caption("Spread and funding are not included.")

# ---- Take-profit plan ----
with st.container(border=True):
    st.subheader("Take-profit plan")
    count = st.radio("Number of targets", [1, 2, 3], horizontal=True, key="n_targets")
    split_defaults = {1: [100.0], 2: [50.0, 50.0], 3: [40.0, 30.0, 30.0]}[count]

    target_prices, target_pcts, tp_dp = [], [], 0
    for i in range(1, count + 1):
        st.markdown(f"**TP{i}**")
        mode = st.radio("Set target as", ["Price", "R:R"], horizontal=True,
                        key=f"tp{i}_mode", label_visibility="collapsed")
        price = None
        if mode == "Price":
            text = st.text_input("Target price", placeholder=f"e.g. {PRICE_HINT[market_key]}",
                                 key=f"tp{i}_price", label_visibility="collapsed")
            price, err = parse_number(text, f"TP{i}")
            if err:
                st.error(err)
            if price is not None:
                tp_dp = max(tp_dp, decimals_of(text.strip().replace(",", "")))
        else:
            reward = st.number_input("Reward for 1 of risk", min_value=0.01, value=None,
                                     placeholder="e.g. 2 for 1:2", key=f"tp{i}_rr")
            if reward is not None:
                if entry is not None and stop is not None and entry != stop:
                    risk_distance = abs(entry - stop)
                    price = entry + reward * risk_distance if stop < entry \
                        else entry - reward * risk_distance
                else:
                    st.caption("Enter entry and stop first.")
        if price is not None and entry is not None and stop is not None and entry != stop:
            multiple = abs(price - entry) / abs(entry - stop)
            st.caption(f"TP{i} = "
                       f"{fmt_price(price, max(decimals_of(entry_text.strip().replace(',', '')), 2))}"
                       f"  |  {multiple:.2f}R  (1:{multiple:.2f})")
        target_prices.append(price)
        if i < count:
            pct = st.number_input(f"% of position to close at TP{i}", min_value=0.0,
                                  max_value=100.0, value=split_defaults[i - 1], step=5.0,
                                  key=f"tp{i}_pct_{count}")
            target_pcts.append(pct)

    allocated = sum(target_pcts)
    last_pct = 100.0 - allocated
    if count > 1:
        if last_pct <= 0:
            st.error("Allocations must leave something for the last target.")
        else:
            st.caption(f"TP{count} closes the remaining {last_pct:g}%.")
    target_pcts.append(last_pct)

    move_be = True
    if count > 1:
        move_be = st.toggle("Move stop to entry after TP1", value=True, key="move_be")

# ------------------------------ results ------------------------------
st.markdown("## Results")

missing = []
if balance is None:
    missing.append("account balance")
if entry is None:
    missing.append("entry price")
if stop is None:
    missing.append("stop-loss price")
if uses_leverage and leverage is None:
    missing.append("leverage")
if market["quote"] in ("cross_direct", "cross_inverse") and conv_rate is None:
    missing.append("conversion rate")
if use_limits and limit_mode == "Prop firm" and firm is None:
    missing.append("prop firm daily limit")
for index, price in enumerate(target_prices, 1):
    if price is None:
        missing.append(f"TP{index}")

if missing:
    st.info("Still needed: " + ", ".join(missing) + ".")
elif entry == stop or last_pct <= 0:
    st.info("Fix the highlighted fields above.")
else:
    fees = {"entry_pct": fee_entry, "tp_pct": fee_tp, "stop_pct": fee_stop, "per_lot": fee_lot}
    priced_market = {**market, "fees": fees, "step": qty_step, "min_size": qty_min,
                     "leveraged": uses_leverage, "spot": is_spot}
    targets = list(zip(target_prices, target_pcts))
    try:
        r = calculate(priced_market, balance, risk_pct, entry, stop, targets,
                      conv_rate, float(leverage or 1), max_risk, daily_limit, loss_today,
                      move_be, mmr_pct / 100.0)
    except ValueError as error:
        st.error(str(error))
    else:
        dp = max(decimals_of(entry_text.strip().replace(",", "")),
                 decimals_of(stop_text.strip().replace(",", "")), tp_dp)
        unit = market["unit"]
        tag = "long" if r["direction"] == "LONG" else "short"

        st.markdown(card(
            f"<span class='tag {tag}'>{r['direction']}</span>"
            "<div class='rhead' style='margin-top:10px'>Position size</div>"
            f"<div class='big'>{fmt_size(r['size'], unit)}</div>"
            "<div style='margin-top:8px;color:#4a5a75'>Worst-case loss "
            f"<b class='bad'>{money(r['actual_loss'])}</b> "
            f"({r['actual_loss'] / balance * 100:.2f}% of account)</div>"),
            unsafe_allow_html=True)

        if r["planned_risk"] - r["dollar_risk"] > 0.005:
            st.info(f"Risk reduced from {money(r['planned_risk'])} to "
                    f"{money(r['dollar_risk'])} by: " + "; ".join(r["capped_by"]) + ".")

        margin_tone = "bad" if r["margin"] > balance else ""
        trade_rows = (row("Trade value", money(r["notional"]))
                      + row("Required margin", money(r["margin"]), margin_tone))
        if r["liquidation"] is not None:
            trade_rows += row("Liquidation (est.)", fmt_price(r["liquidation"], dp))
        trade_rows += row("Entry", fmt_price(entry, dp)) + row("Stop loss", fmt_price(stop, dp))
        st.markdown(card("<div class='rhead'>Trade</div>" + trade_rows), unsafe_allow_html=True)
        if r["liquidation"] is not None:
            st.caption("Liquidation is an estimate. Real liquidation depends on your exchange's "
                       "margin tiers, fees and mark price. Confirm it on the order ticket.")

        stage_rows = "".join(
            row(f"TP{i} {fmt_price(s['price'], dp)}<br><small>{s['pct']:g}% = "
                f"{fmt_size(s['size'], unit)} | {s['r']:.2f}R</small>",
                signed(s["profit"]), "good")
            for i, s in enumerate(r["stages"], 1))
        st.markdown(card("<div class='rhead'>Take profits (net of fees)</div>" + stage_rows),
                    unsafe_allow_html=True)

        scenario_rows = "".join(
            row(label, signed(amount), "good" if amount >= 0 else "bad")
            for label, amount in r["scenarios"])
        scenario_rows += row("Blended R:R (net)", f"1:{r['blended_rr']:.2f}")
        if r["fees_all_hit"] > 0:
            scenario_rows += row("Fees if all targets hit", money(r["fees_all_hit"]))
        if r["breakeven"] is not None:
            label = ("Break-even win rate" if len(r["stages"]) == 1
                     else "Break-even win rate (best case)")
            scenario_rows += row(label, f"{r['breakeven']:.1f}%")
        st.markdown(card("<div class='rhead'>If price does this</div>" + scenario_rows),
                    unsafe_allow_html=True)
        if len(r["stages"]) > 1:
            st.caption("Best case assumes every win reaches all targets. Partial exits make "
                       "the real figure higher. Measure it from your logged trades.")

        if daily_limit is not None:
            st.markdown(card(
                "<div class='rhead'>Daily limit</div>"
                + row("Daily limit", money(daily_limit))
                + row("Lost today so far", money(loss_today))
                + row("If this stops out", money(loss_today + r["actual_loss"]))
                + row("Stop-outs that fit today", str(r["stopouts_to_limit"]))),
                unsafe_allow_html=True)

        if len(r["stages"]) > 1 and r["move_sl_to_be"]:
            st.info("Reminder: when TP1 fills, move your stop to entry.")
        if risk_pct > 5:
            st.warning("Risk above 5% per trade is dangerous.")
        if r["size"] <= 0:
            st.warning("Minimum size is bigger than your risk. Widen the risk or skip this trade.")
        elif r["size"] < r["size_exact"] * 0.9:
            st.warning("Size was rounded down a lot, so your real risk is below plan.")
        if r["margin"] > balance:
            st.warning("Required margin is more than your balance. "
                       "Lower the risk % or use a wider stop.")
        if r["liq_before_stop"]:
            st.warning("Estimated liquidation is at or before your stop. "
                       "You could be liquidated before the stop hits. Lower the leverage.")
        st.caption("Spread, funding and slippage are not included.")

# Numeric keyboard on Android for the price boxes (all text inputs here are prices).
_KEYBOARD_JS = """<script>
    const d = window.parent.document;
    const tag = () => d.querySelectorAll('[data-testid="stTextInput"] input')
        .forEach(i => i.setAttribute('inputmode', 'decimal'));
    tag();
    if (!window.parent.__imObs) {
        window.parent.__imObs = new MutationObserver(tag);
        window.parent.__imObs.observe(d.body, {childList: true, subtree: true});
    }
    </script>"""
if hasattr(st, "iframe"):
    st.iframe(_KEYBOARD_JS, height=1)
else:  # older Streamlit
    import streamlit.components.v1 as components
    components.html(_KEYBOARD_JS, height=0)