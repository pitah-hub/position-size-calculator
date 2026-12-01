import html
import inspect
import json
import math

import streamlit as st

try:
    from position_size_calculator import (
        MARKETS, PLATFORMS, MAINTENANCE_MARGIN_RATE, LIQ_BUFFER_RATIO, apply_platform,
        base_asset_from_pair, calculate, decimals_of, fmt_price, format_quantity, format_rr,
        parse_tiers, quantity_plain, trade_summary_text,
    )
except ImportError:
    st.error("position_size_calculator.py must sit in the same folder as this app.")
    st.stop()

st.set_page_config(page_title="Position Size Calculator", page_icon="📐", layout="centered",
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
PAIR_DEFAULT = {"1": "EURUSD", "2": "USDJPY", "3": "EURGBP", "4": "EURJPY",
                "5": "XAUUSD", "6": "BTCUSDT", "7": ""}

# ----------------------------- styling (injected once per run) -----------------------------
CSS = """
:root{--bg:#0b1426;--panel:#121c33;--panel2:#16233f;--line:#243556;--text:#e8edf7;--muted:#93a1bd;--blue:#2563eb;--blue-soft:#6ea8ff;--green:#34d399;--red:#f87171;--amber:#fbbf24;}
.stApp{background:var(--bg);}
[data-testid='stMainBlockContainer'],.block-container{padding:3.2rem .8rem 4rem!important;max-width:980px!important;}
[data-testid='stNumberInputStepUp'],[data-testid='stNumberInputStepDown']{display:none;}
[data-testid='stNumberInput'] input,[data-testid='stTextInput'] input{font-size:16px;}
.hdr{display:flex;flex-wrap:wrap;align-items:flex-end;justify-content:space-between;gap:8px 16px;margin:0 0 10px;padding-bottom:12px;border-bottom:1px solid var(--line);}
.hdr .title{font-size:clamp(20px,5.5vw,27px);font-weight:700;color:var(--text);line-height:1.15;}
.hdr .sub{color:var(--muted);font-size:13px;margin-top:4px;}
.chip{display:inline-block;padding:4px 12px;border:1px solid var(--blue-soft);color:var(--blue-soft);border-radius:999px;font-size:12px;font-weight:600;letter-spacing:.02em;}
.ctitle{font-size:12px;letter-spacing:.1em;text-transform:uppercase;color:var(--blue-soft);font-weight:700;margin:0 0 4px;}
.hint{color:var(--muted);font-size:12.5px;line-height:1.4;margin:-.55rem 0 .6rem;}
.rtitle{font-size:clamp(19px,5vw,23px);font-weight:700;color:var(--text);margin:22px 0 10px;}
.sec{font-size:12px;letter-spacing:.1em;text-transform:uppercase;color:var(--blue-soft);font-weight:700;margin:22px 0 8px;padding-bottom:6px;border-bottom:1px solid var(--line);}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:0 0 12px;}
.mcard{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px 14px;min-width:0;}
.mcard.emph{border-color:var(--blue-soft);background:var(--panel2);}
.ml{font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin-bottom:4px;}
.mv{font-size:clamp(17px,4.6vw,22px);font-weight:700;color:var(--text);line-height:1.2;overflow-wrap:anywhere;}
.ms{font-size:12px;color:var(--muted);margin-top:3px;overflow-wrap:anywhere;}
.hero{background:var(--panel2);border:1px solid var(--blue-soft);border-radius:12px;padding:16px 18px;margin:0 0 12px;}
.hl{font-size:12px;letter-spacing:.12em;text-transform:uppercase;color:var(--blue-soft);font-weight:700;}
.hv{font-size:clamp(28px,9vw,44px);font-weight:700;color:var(--text);line-height:1.1;margin:6px 0;overflow-wrap:anywhere;}
.hs{font-size:13px;color:var(--muted);}
.rcard{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px 14px;margin:0 0 12px;}
.rhead{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin-bottom:6px;}
.rrow{display:flex;justify-content:space-between;align-items:flex-start;gap:10px;padding:7px 0;border-top:1px solid var(--line);font-size:15px;}
.rhead+.rrow,.rcard>.rrow:first-child,.ready>.rg+.rrow{border-top:none;}
.rrow span{color:#b4c0d6;min-width:0;flex:1 1 auto;overflow-wrap:anywhere;}
.rrow small{font-size:12px;line-height:1.4;color:var(--muted);}
.rrow b{text-align:right;color:var(--text);flex:0 0 auto;white-space:nowrap;}
.tag{display:inline-block;padding:3px 12px;border-radius:999px;font-size:13px;font-weight:700;}
.long{background:rgba(52,211,153,.14);color:var(--green);}
.short{background:rgba(248,113,113,.14);color:var(--red);}
.pos{color:var(--green)!important;}
.neg{color:var(--red)!important;}
.calc{color:var(--blue-soft)!important;}
.warnc{color:var(--amber)!important;}
.note{color:var(--muted);font-size:12.5px;line-height:1.5;margin:0 0 10px;}
.note.warn{border-left:3px solid var(--amber);padding-left:10px;color:#e9d9a6;}
.ready{background:#0f1b35;border:1px solid var(--blue);border-radius:12px;padding:14px 16px;margin:0 0 10px;}
.rt2{font-size:14px;letter-spacing:.12em;font-weight:700;color:var(--blue-soft);margin-bottom:2px;}
.rg{font-size:11px;letter-spacing:.1em;color:var(--muted);text-transform:uppercase;margin:14px 0 2px;}
.st-key-calc_btn button{background:var(--blue);border:1px solid var(--blue);color:#fff;border-radius:8px;min-height:3rem;}
.st-key-calc_btn button p{color:#fff;font-weight:700;font-size:15px;letter-spacing:.08em;}
.st-key-calc_btn button:hover{filter:brightness(1.15);border-color:var(--blue-soft);color:#fff;}
.st-key-clear_btn button{background:transparent;border:1px solid var(--muted);color:var(--text);border-radius:8px;min-height:3rem;}
.st-key-clear_btn button p{color:var(--text);font-weight:600;font-size:15px;letter-spacing:.08em;}
.st-key-clear_btn button:hover{border-color:var(--blue-soft);background:rgba(110,168,255,.08);}
.st-key-clear_btn button:hover p{color:var(--blue-soft);}
.st-key-calc_btn button:focus-visible,.st-key-clear_btn button:focus-visible{outline:2px solid var(--text);outline-offset:2px;}
"""
st.markdown("<style>" + CSS + "</style>", unsafe_allow_html=True)

KEYBOARD_JS = """<script>
const d = window.parent.document;
const tag = () => d.querySelectorAll('[data-testid="stTextInput"] input').forEach(i => {
  if (/price/i.test(i.getAttribute('aria-label') || '')) i.setAttribute('inputmode', 'decimal');
});
tag();
if (!window.parent.__imObs) {
  window.parent.__imObs = new MutationObserver(tag);
  window.parent.__imObs.observe(d.body, {childList: true, subtree: true});
}
</script>"""

COPY_HTML = """<style>
body{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;}
.row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;}
button{background:#2563eb;color:#fff;border:1px solid #2563eb;border-radius:8px;padding:9px 14px;font-weight:600;font-size:14px;cursor:pointer;}
button.alt{background:transparent;color:#6ea8ff;border-color:#6ea8ff;}
button:hover{filter:brightness(1.15);}
button:focus-visible{outline:2px solid #e8edf7;outline-offset:2px;}
#msg{font-size:13px;color:#34d399;}
</style>
<div class="row"><button id="all">COPY TRADE DETAILS</button><button id="qty" class="alt">COPY QUANTITY</button><span id="msg" role="status" aria-live="polite"></span></div>
<script>
const P = __PAYLOAD__;
const msg = document.getElementById('msg');
async function copy(text, ok) {
  let done = false;
  try { await navigator.clipboard.writeText(text); done = true; } catch (e) {}
  if (!done) {
    const x = document.createElement('textarea');
    x.value = text; x.style.position = 'fixed'; x.style.opacity = '0';
    document.body.appendChild(x); x.select();
    try { done = document.execCommand('copy'); } catch (e) {}
    document.body.removeChild(x);
  }
  msg.style.color = done ? '#34d399' : '#fbbf24';
  msg.textContent = done ? ok : 'Copy blocked. Use the copy icon on the text box below.';
  setTimeout(() => { msg.textContent = ''; }, 3000);
}
document.getElementById('all').onclick = () => copy(P.all, 'Trade details copied');
document.getElementById('qty').onclick = () => copy(P.qty, 'Quantity copied');
</script>"""


# ----------------------------- helpers -----------------------------
esc = html.escape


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
    return f"{x:,.2f} {ccy}"


def signed(x):
    return f"{'+' if x >= 0 else '-'}{abs(x):,.2f} {ccy}"


def tone_of(x):
    return "pos" if x >= 0 else "neg"


def hint(text):
    st.markdown(f"<div class='hint'>{text}</div>", unsafe_allow_html=True)


def ctitle(text):
    st.markdown(f"<div class='ctitle'>{text}</div>", unsafe_allow_html=True)


def sec(text):
    st.markdown(f"<div class='sec'>{text}</div>", unsafe_allow_html=True)


def card(inner):
    return f"<div class='rcard'>{inner}</div>"


def row(label, value, tone=""):
    return f"<div class='rrow'><span>{label}</span><b class='{tone}'>{value}</b></div>"


def mcard(label, value, sub="", tone="", emph=False):
    sub_html = f"<div class='ms'>{sub}</div>" if sub else ""
    return (f"<div class='mcard{' emph' if emph else ''}'><div class='ml'>{label}</div>"
            f"<div class='mv {tone}'>{value}</div>{sub_html}</div>")


def note(text, warn=False):
    st.markdown(f"<div class='note{' warn' if warn else ''}'>{text}</div>", unsafe_allow_html=True)


def render_copy_buttons(summary, qty):
    payload = json.dumps({"all": summary, "qty": qty}).replace("</", "<\\/")
    page = COPY_HTML.replace("__PAYLOAD__", payload)
    if hasattr(st, "iframe"):
        st.iframe(page, height=52)
    else:  # older Streamlit
        import streamlit.components.v1 as components
        components.html(page, height=52)


def stretch_kwargs():
    """Full-width button. width='stretch' replaces the deprecated use_container_width=True."""
    if "width" in inspect.signature(st.button).parameters:
        return {"width": "stretch"}
    return {"use_container_width": True}


def clear_trade():
    """on_click callback: callbacks run before the widgets are rebuilt, so their keys can be reset.

    Clears the trade-specific inputs and the stored results. Account balance, risk %, market,
    platform, leverage, margin mode, fees, order-size rules, margin settings and the target
    count / price-or-R:R choice are left alone.
    """
    ss = st.session_state
    ss[f"pair_{ss.get('market', '1')}"] = ""
    ss["entry"] = ""
    ss["stop"] = ""
    ss["direction"] = "Auto"
    for i in (1, 2, 3):
        ss[f"tp{i}_price"] = ""
        ss[f"tp{i}_rr"] = None
    for n_targets, shares in ((2, (50.0, 50.0)), (3, (40.0, 30.0, 30.0))):
        for i in range(1, n_targets):
            ss[f"tp{i}_pct_{n_targets}"] = shares[i - 1]
    ss["calc"] = None
    ss["calc_issue"] = None


def render_results(S):
    """Draw the results from a stored snapshot only, never from the current inputs."""
    global ccy
    ccy = S["ccy"]
    r = S["r"]
    market_key = S["market_key"]
    platform = S["platform"]
    is_spot = S["is_spot"]
    uses_leverage = S["uses_leverage"]
    leverage = S["leverage"]
    margin_mode = S["margin_mode"]
    qty_step = S["qty_step"]
    unit_label = S["unit_label"]
    pair_label = S["pair_label"]
    dp = S["dp"]
    entry = S["entry"]
    stop = S["stop"]
    balance = S["balance"]
    risk_pct = S["risk_pct"]
    daily_limit = S["daily_limit"]
    loss_today = S["loss_today"]
    supplied = S["avail_supplied"]
    summary = S["summary"]
    qty_plain = S["qty_plain"]
    qty_txt = format_quantity(r["size"], qty_step, unit_label)
    tag = "long" if r["direction"] == "LONG" else "short"
    loss_pct = r["actual_loss"] / balance * 100

    # ---- summary cards ----
    st.markdown(
        "<div class='grid'>"
        + mcard("Position Quantity", qty_txt, esc(r["direction"]), "calc", emph=True)
        + mcard("Required Margin", money(r["initial_margin"]),
                f"funds required {money(r['funds_required'])}")
        + mcard("Position Notional", money(r["notional"]))
        + mcard("Actual Risk", signed(-r["actual_loss"]), f"{loss_pct:.2f}% of account", "neg")
        + mcard("Expected Net Profit", signed(r["net_profit"]), "all targets hit",
                tone_of(r["net_profit"]))
        + mcard("Net RR", format_rr(r["net_rr"]), f"gross {format_rr(r['gross_rr'])}")
        + "</div>", unsafe_allow_html=True)

    if r["planned_risk"] - r["dollar_risk"] > 0.005:
        st.info(f"Risk reduced from {money(r['planned_risk'])} to "
                f"{money(r['dollar_risk'])} by: " + "; ".join(r["capped_by"]) + ".")
    if r["margin_status"] == "insufficient":
        st.error(r["margin_note"])
    elif r["margin_status"] in ("capped", "over"):
        st.warning(r["margin_note"])

    # ---- A. trade overview ----
    sec("Trade overview")
    hero_text = (f"This is the calculated {esc(unit_label)} quantity to enter in the "
                 "trading terminal." if market_key == "6"
                 else f"This is the calculated size ({esc(unit_label)}) to enter in the "
                      "trading terminal.")
    st.markdown(f"<div class='hero'><div class='hl'>Quantity to enter</div>"
                f"<div class='hv'>{esc(qty_txt)}</div><div class='hs'>{hero_text}</div></div>",
                unsafe_allow_html=True)
    overview = (row("Trading pair", esc(pair_label))
                + row("Direction", f"<span class='tag {tag}'>{r['direction']}</span>"))
    if uses_leverage:
        overview += row("Leverage", f"{leverage:g}×")
        if market_key == "6":
            overview += row("Margin mode", margin_mode.capitalize())
    elif is_spot:
        overview += row("Leverage", "None (spot)")
    overview += (row("Final position quantity", esc(qty_txt), "calc")
                 + row("Position notional", money(r["notional"]))
                 + row("Required initial margin", money(r["initial_margin"])))
    st.markdown(card(overview), unsafe_allow_html=True)

    # ---- B. margin and capital ----
    sec("Margin &amp; capital requirement")
    status_text, status_tone = {
        "ok": ("Feasible", "pos"),
        "capped": ("Size reduced to fit margin", "warnc"),
        "insufficient": ("Not feasible", "neg"),
        "over": ("Exceeds available margin", "neg"),
    }[r["margin_status"]]
    capital = (row("Position notional", money(r["notional"]))
               + row("Initial margin required", money(r["initial_margin"]))
               + row("Estimated opening fee", money(r["entry_fee"]))
               + row("Estimated total funds required", money(r["funds_required"]), "calc")
               + row("Available margin" + ("" if supplied else " (account balance)"),
                     money(r["available_margin"]))
               + row("Margin feasibility", status_text, status_tone))
    st.markdown(card(capital), unsafe_allow_html=True)
    limiting = ("Risk-based quantity: "
                f"<b>{format_quantity(r['risk_based_size'], qty_step, unit_label)}</b> · "
                "Margin-based quantity: <b>"
                + (format_quantity(r["margin_based_size"], qty_step, unit_label)
                   if r["margin_based_size"] is not None else "n/a")
                + f"</b> · Final: <b>{esc(qty_txt)}</b>")
    note(limiting)
    note("<b>Initial margin:</b> estimated capital required to support the position at "
         "your selected leverage.<br><b>Estimated funds required:</b> initial margin plus "
         "estimated opening fee. This is not necessarily the exact amount the exchange "
         "will reserve.")
    with st.expander("What do these terms mean?"):
        st.markdown(
            "- **Account balance:** funds available in the trading account.\n"
            "- **Position notional:** total market exposure (quantity × entry price).\n"
            "- **Initial margin:** capital allocated to support the position "
            "(notional ÷ leverage).\n"
            "- **Opening fee:** estimated cost of opening the position.\n"
            "- **Estimated funds required:** initial margin plus opening fee.\n\n"
            "Margin is not the position size. Enter the quantity shown above, not the "
            "margin, unless the terminal field asks for margin.")

    # ---- C. entry and exit levels ----
    sec("Entry &amp; exit levels")
    levels = (row("Direction", f"<span class='tag {tag}'>{r['direction']}</span>")
              + row("Planned entry", fmt_price(entry, dp))
              + row("Stop-loss", fmt_price(stop, dp), "neg"))
    for i, s in enumerate(r["stages"], 1):
        levels += row(
            f"TP{i}<br><small>requested {s['req_pct']:g}% | actual {s['actual_pct']:.1f}% = "
            f"{format_quantity(s['size'], qty_step, unit_label)}</small>",
            fmt_price(s["price"], dp), "pos")
    st.markdown(card(levels), unsafe_allow_html=True)
    shifts = [f"TP{i} {s['req_pct']:g}% to {s['actual_pct']:.1f}%"
              for i, s in enumerate(r["stages"], 1)
              if r["size"] > 0 and abs(s["actual_pct"] - s["req_pct"]) > 5]
    if shifts:
        st.warning("Quantity rounding changed your TP split: " + "; ".join(shifts) + ".")

    # ---- D. risk and reward ----
    sec("Risk &amp; reward analysis")
    risk_rows = (row("Planned risk", money(r["dollar_risk"]))
                 + row("Actual estimated stop-loss loss", signed(-r["actual_loss"]), "neg")
                 + row("Expected gross profit", signed(r["gross_profit"]),
                       tone_of(r["gross_profit"]))
                 + row("Expected net profit", signed(r["net_profit"]), tone_of(r["net_profit"]))
                 + row("Price-based RR", format_rr(r["price_rr"]))
                 + row("Gross RR", format_rr(r["gross_rr"]))
                 + row("Net RR", format_rr(r["net_rr"]), "calc"))
    st.markdown(card(risk_rows), unsafe_allow_html=True)
    target_rows = "".join(
        row(f"TP{i}<br><small>{s['r']:.2f}R gross | {s['net_r']:.2f}R net</small>",
            signed(s["profit"]), tone_of(s["profit"]))
        for i, s in enumerate(r["stages"], 1))
    st.markdown(card("<div class='rhead'>Each target (net of fees)</div>" + target_rows),
                unsafe_allow_html=True)
    note("Net results include the configured fees. They exclude costs this calculator does "
         "not model: slippage, funding and spread.", warn=True)

    scenario_rows = "".join(
        row(label, signed(amount), tone_of(amount)) for label, amount in r["scenarios"])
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

    # ---- E. liquidation ----
    if uses_leverage:
        sec("Liquidation estimate")
        if r["liquidation"] is not None:
            liq_rows = row("Estimated liquidation price — simplified margin model",
                           fmt_price(r["liquidation"], dp), "warnc")
            if r["liq_tier"] is not None:
                liq_rows += row("Maintenance rate used (your tier table)",
                                f"{r['liq_tier'][1] * 100:g}%")
            liq_rows += row("Stop-loss price", fmt_price(stop, dp))
            st.markdown(card(liq_rows), unsafe_allow_html=True)
        elif r["liq_note"]:
            note(esc(r["liq_note"]), warn=True)
        note("Actual exchange liquidation may differ due to maintenance-margin tiers, mark "
             "price, fees and exchange-specific margin rules. Confirm it on the order "
             "ticket before entering.", warn=True)

    # ---- warnings ----
    if len(r["stages"]) > 1 and r["move_sl_to_be"]:
        st.info("Reminder: when TP1 fills, move your stop to entry.")
    if risk_pct > 5:
        st.warning("Risk above 5% per trade is dangerous.")
    if r["size"] <= 0 and r["margin_status"] != "insufficient":
        st.warning("Minimum size is bigger than your risk. Widen the risk or skip this trade.")
    elif r["size"] > 0 and not r["margin_capped"] and r["size"] < r["size_exact"] * 0.9:
        st.warning("Size was rounded down a lot, so your real risk is below plan.")
    if r["liq_before_stop"]:
        st.warning("Estimated liquidation is at or before your stop. "
                   "You could be liquidated before the stop hits. Lower the leverage.")
    elif r["liq_gap"] is not None and r["liq_gap"] < LIQ_BUFFER_RATIO:
        st.warning("Estimated liquidation sits very close beyond your stop. A fast move or a "
                   "mark-price gap could liquidate you before the stop fills.")

    # ---- READY FOR TRADE ENTRY ----
    def grp(title, rows_html):
        return f"<div class='rg'>{title}</div>{rows_html}"

    trade_g = (row("Pair", esc(pair_label)) + row("Direction", r["direction"]))
    if market_key == "6":
        trade_g = row("Exchange", esc(platform)) + trade_g
    if uses_leverage:
        trade_g += row("Leverage", f"{leverage:g}×")
        if market_key == "6":
            trade_g += row("Margin mode", margin_mode.capitalize())
    order_g = (row("Quantity", esc(qty_txt), "calc")
               + row("Position notional", money(r["notional"]))
               + row("Initial margin", money(r["initial_margin"]))
               + row("Estimated opening fee", money(r["entry_fee"]))
               + row("Estimated funds required", money(r["funds_required"])))
    exits_g = (row("Entry", fmt_price(entry, dp)) + row("Stop loss", fmt_price(stop, dp), "neg")
               + "".join(row(f"TP{i}<br><small>{s['actual_pct']:.1f}% = "
                             f"{format_quantity(s['size'], qty_step, unit_label)}</small>",
                             fmt_price(s["price"], dp), "pos")
                         for i, s in enumerate(r["stages"], 1)))
    risk_g = (row("Estimated stop-loss loss", signed(-r["actual_loss"]), "neg")
              + "".join(row(f"TP{i} net profit", signed(s["profit"]), tone_of(s["profit"]))
                        for i, s in enumerate(r["stages"], 1))
              + row("Net RR", format_rr(r["net_rr"]), "calc"))
    where_g = (f"<div class='note' style='margin:6px 0 0'>Quantity field: <b>{esc(qty_plain)}</b> "
               f"{esc(unit_label)}. If the terminal asks for order <b>value</b> in {ccy}, enter "
               f"<b>{r['notional']:,.2f}</b> (position notional). If it asks for <b>margin</b> "
               f"or <b>cost</b>, enter <b>{r['initial_margin']:,.2f}</b> (initial margin). "
               "Check the field label first.</div>")
    st.markdown(
        "<div class='ready'><div class='rt2'>READY FOR TRADE ENTRY</div>"
        + grp("Trade", trade_g) + grp("Order", order_g) + grp("Entry and exits", exits_g)
        + grp("Risk", risk_g) + grp("Which value goes where", where_g) + "</div>",
        unsafe_allow_html=True)
    render_copy_buttons(summary, qty_plain)
    with st.expander("Show trade details as text"):
        st.code(summary, language=None)
    st.caption("Spread, funding and slippage are not included.")


# ------------------------------ page header and market ------------------------------
header_slot = st.empty()
market_key = st.selectbox("Market", list(MARKETS), format_func=lambda k: SHORT_NAMES[k],
                          key="market")
market = MARKETS[market_key]
ccy = market["ccy"]

tp_errs = []
direction_msg = None

# ---- Account & Risk ----
with st.container(border=True):
    ctitle("Account &amp; Risk")
    a1, a2 = st.columns(2)
    with a1:
        balance = st.number_input(f"Account Balance ({ccy})", min_value=0.0, value=None,
                                  placeholder="e.g. 10000", key="balance")
        hint("Total trading balance available for calculating position size.")
    with a2:
        risk_pct = st.number_input("Risk Per Trade (%)", min_value=0.01, max_value=100.0,
                                   value=1.0, step=0.1, key="risk_pct")
        hint("Percentage of your account balance you are willing to lose if your stop loss is "
             "reached.")
    if balance is not None and balance <= 0:
        balance = None
    loss_today = st.number_input(f"Loss Already Taken Today ({ccy})", min_value=0.0, value=0.0,
                                 key="loss_today")
    hint("Realised losses so far today. They reduce the room left under your daily limit.")
    use_limits = st.toggle("Apply loss limits", value=True, key="use_limits")

    max_risk = daily_limit = None
    firm = None
    limit_mode = "Personal account"
    if use_limits:
        limit_mode = st.radio("Account type", ["Personal account", "Prop firm"],
                              horizontal=True, key="limit_mode")
        if limit_mode == "Prop firm":
            firm_value = st.number_input(f"Prop Firm Daily Loss Limit ({ccy})", min_value=0.0,
                                         value=None, placeholder="e.g. 500", key="firm_daily")
            hint("The daily loss limit set by your prop firm. The calculator keeps "
                 f"{DAILY_BUFFER * 100:g}% of it as a buffer.")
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
                m1, m2 = st.columns(2)
                with m1:
                    max_risk = st.number_input(
                        f"Maximum Loss Per Trade ({ccy})", min_value=0.01,
                        value=round(per_trade, 2), key=f"cap_{limit_mode}_{per_trade:.2f}")
                    hint("Optional maximum dollar amount you are willing to lose on this trade.")
                with m2:
                    daily_limit = st.number_input(
                        f"Daily Loss Limit ({ccy})", min_value=0.01,
                        value=round(daily, 2), key=f"daily_{limit_mode}_{daily:.2f}")
                    hint("Optional maximum daily loss allowance.")
            else:
                max_risk, daily_limit = per_trade, daily
                st.markdown(card(
                    "<div class='rhead'>Your limits (auto)</div>"
                    + row("Maximum loss per trade", money(per_trade))
                    + row("Daily loss limit", money(daily))), unsafe_allow_html=True)
                st.caption(basis)

# ---- Trade Setup ----
with st.container(border=True):
    ctitle("Trade Setup")
    st.caption(market["name"])
    platform = "Custom / Other"
    is_spot = False
    if market_key == "6":
        p1, p2 = st.columns(2)
        with p1:
            platform = st.radio("Platform", list(PLATFORMS), horizontal=True, key="platform")
        with p2:
            is_spot = st.radio("Instrument", ["Perpetual (linear)", "Spot"], horizontal=True,
                               key="crypto_type") == "Spot"
        if platform == "Bitfunded":
            hint("Bitfunded preset: example fees of 0.04% and leverage from 1× to 5×. "
                 "Quantity step and minimum size are not part of the preset.")
    platform_key = ("bf" if platform == "Bitfunded" else "ot") if market_key == "6" else ""
    pmarket = apply_platform(market, platform)
    uses_leverage = market["leveraged"] and not is_spot

    t0, t1 = st.columns(2)
    with t0:
        st.session_state.setdefault(f"pair_{market_key}", PAIR_DEFAULT[market_key])
        pair_text = st.text_input("Symbol" if market_key == "7" else "Trading Pair",
                                  key=f"pair_{market_key}")
        hint("Example: BTCUSDT. Used for labels and the copy summary only.")
    with t1:
        direction_choice = st.radio("Direction", ["Auto", "LONG", "SHORT"], horizontal=True,
                                    key="direction")
        hint("Auto detects it from your stop. If you choose one, it must match the stop.")

    e1, e2 = st.columns(2)
    with e1:
        entry_text = st.text_input(f"Entry Price ({ccy})",
                                   placeholder=f"e.g. {PRICE_HINT[market_key]}", key="entry")
        hint("Your planned entry price.")
    with e2:
        stop_text = st.text_input(f"Stop-Loss Price ({ccy})",
                                  placeholder=f"e.g. {PRICE_HINT[market_key]}", key="stop")
        hint("Price at which you intend to exit if the trade moves against you.")
    entry, entry_err = parse_number(entry_text, "Entry")
    stop, stop_err = parse_number(stop_text, "Stop loss")
    for err in (entry_err, stop_err):
        if err:
            st.error(err)

    long_trade = None
    direction_conflict = False
    if entry is not None and stop is not None:
        if entry == stop:
            st.error("Entry and stop loss cannot be the same price.")
        else:
            long_trade = stop < entry
            st.markdown(
                f"<span class='tag {'long' if long_trade else 'short'}'>"
                f"{'LONG' if long_trade else 'SHORT'}</span> "
                "<span style='color:#93a1bd;font-size:13px'>detected from your stop</span>",
                unsafe_allow_html=True)
            if direction_choice != "Auto" and (direction_choice == "LONG") != long_trade:
                direction_conflict = True
                direction_msg = (f"You chose {direction_choice}, but a stop-loss "
                                 f"{'below' if long_trade else 'above'} entry makes this a "
                                 f"{'LONG' if long_trade else 'SHORT'}. "
                                 "Check your direction and stop-loss price.")
                st.error(direction_msg)

    leverage = None
    margin_mode = "isolated"
    if uses_leverage:
        l1, l2 = st.columns(2)
        with l1:
            max_lev = int(pmarket.get("max_leverage") or 5000)
            leverage = st.number_input(
                "Leverage (×)", min_value=1, max_value=max_lev, value=None, step=1,
                placeholder="e.g. 5",
                key="leverage" if market_key != "6" else f"leverage_{platform_key}")
            hint("Bitfunded preset: 1× to 5×. Use 1 for no leverage." if max_lev == 5
                 else "Use 1 for no leverage.")
        with l2:
            if market_key == "6":
                margin_mode = st.radio("Margin Mode", ["Isolated", "Cross"], horizontal=True,
                                       key="margin_mode").lower()
                hint("Isolated is the default. Cross liquidation is not estimated.")
    conv_rate = None
    if market["quote"] in ("cross_direct", "cross_inverse"):
        label = ("Price of the pair that converts the quote currency to USD (EURGBP: GBPUSD)"
                 if market["quote"] == "cross_direct"
                 else "USD pair price (EURJPY: USDJPY, GBPCAD: USDCAD)")
        conv_rate = st.number_input(label, min_value=0.0, value=None, format="%.5f",
                                    placeholder="e.g. 1.35", key="conv")
        if conv_rate is not None and conv_rate <= 0:
            conv_rate = None

profile = SHORT_NAMES[market_key]
if market_key == "6":
    profile = f"Crypto · {platform} · {'Spot' if is_spot else 'Perpetual'}"
header_slot.markdown(
    "<div class='hdr'><div><div class='title'>Position Size Calculator</div>"
    "<div class='sub'>Plan risk. Calculate exposure. Execute with precision.</div></div>"
    f"<span class='chip'>{esc(profile)}</span></div>", unsafe_allow_html=True)

# ---- Execution Settings ----
with st.container(border=True):
    ctitle("Execution Settings")
    fee_summary = st.empty()
    base_fees = pmarket["fees"]
    fk = f"{market_key}_{platform_key}"
    with st.expander("Fees"):
        fee_entry = st.number_input("Opening Fee (% of trade value)", min_value=0.0,
                                    value=float(base_fees["entry_pct"]), step=0.01,
                                    format="%.3f", key=f"fee_entry_{fk}")
        fee_tp = st.number_input("Take-Profit Closing Fee (%)", min_value=0.0,
                                 value=float(base_fees["tp_pct"]), step=0.01,
                                 format="%.3f", key=f"fee_tp_{fk}")
        fee_stop = st.number_input("Stop-Loss Closing Fee (%)", min_value=0.0,
                                   value=float(base_fees["stop_pct"]), step=0.01,
                                   format="%.3f", key=f"fee_stop_{fk}")
        fee_lot = 0.0
        if market["unit"] == "lots":
            fee_lot = st.number_input("Commission per lot, per side", min_value=0.0,
                                      value=float(base_fees["per_lot"]), step=0.5,
                                      key=f"fee_lot_{fk}")
        if market_key == "6" and platform == "Bitfunded":
            st.caption("Bitfunded preset: 0.04% on opening, take-profit closing and stop-loss "
                       "closing. These are example values. Replace them if your account shows "
                       "different fees.")
        elif market_key == "6":
            st.caption("Crypto fees shown are examples. Replace them with your exchange's fees.")
        st.caption("Spread, funding and slippage are not included.")
    with st.expander("Order size rules"):
        qty_step = st.number_input("Quantity step", min_value=0.00000001,
                                   value=float(market["step"]), format="%g",
                                   key=f"qty_step_{market_key}")
        qty_min = st.number_input("Minimum order size", min_value=0.00000001,
                                  value=float(market["min_size"]), format="%g",
                                  key=f"qty_min_{market_key}")
        st.caption("Copy both from your exchange or broker for this exact symbol. "
                   "The defaults are unverified placeholders and they differ by symbol and "
                   "platform.")
    with st.expander("Margin and liquidation"):
        avail_in = st.number_input(f"Available Margin ({ccy})", min_value=0.0, value=None,
                                   placeholder="Leave blank to use account balance",
                                   key="avail_margin")
        hint("Optional. Free margin your account can allocate to this trade. Leave blank to "
             "use the account balance.")
        cap_margin = st.toggle("Limit size to available margin", value=True, key="cap_margin")
        hint("On: the final size is the smaller of the risk-based and margin-based quantity. "
             "Off: size follows risk only and a shortfall is flagged.")
        mmr_pct = MAINTENANCE_MARGIN_RATE * 100
        tiers = None
        tiers_err = None
        if uses_leverage:
            mmr_pct = st.number_input("Maintenance Margin (%)", min_value=0.0, max_value=99.0,
                                      value=MAINTENANCE_MARGIN_RATE * 100, step=0.1, key="mmr")
            tier_text = st.text_area(
                "Maintenance tiers (optional, advanced)", value="", height=100,
                key=f"tiers_{market_key}",
                placeholder="up_to_notional, mmr_pct, maintenance_amount\n"
                            "sample: 50000, 0.5, 0\n250000, 1.0, 250\ninf, 2.0, 2750")
            try:
                tiers = parse_tiers(tier_text)
            except ValueError as error:
                tiers_err = str(error)
                st.error(tiers_err)
            st.caption("The estimate uses a simplified isolated-margin model. Paste your "
                       "exchange's tier table for a closer figure. No tier table is built in.")
    fee_bits = [f"opening {fee_entry:g}%", f"take-profit {fee_tp:g}%", f"stop-loss {fee_stop:g}%"]
    if fee_lot:
        fee_bits.append(f"commission {fee_lot:g}/lot")
    fee_summary.markdown("<div class='note'>Fees: " + " · ".join(fee_bits) + "</div>",
                         unsafe_allow_html=True)

# ---- Take-profit configuration ----
with st.container(border=True):
    ctitle("Take-Profit Configuration")
    hint("Each allocation is the percentage of your position closed at that target. "
         "The last target closes whatever remains.")
    count = st.radio("Number of targets", [1, 2, 3], horizontal=True, key="n_targets")
    split_defaults = {1: [100.0], 2: [50.0, 50.0], 3: [40.0, 30.0, 30.0]}[count]

    target_prices, target_pcts, tp_dp = [], [], 0
    for i in range(1, count + 1):
        st.markdown(f"**TP{i}**")
        mode = st.radio("Set target as", ["Price", "R:R"], horizontal=True,
                        key=f"tp{i}_mode", label_visibility="collapsed")
        price = None
        if mode == "Price":
            tp_label = f"Take-Profit Price ({ccy})" if count == 1 else f"TP{i} Price ({ccy})"
            text = st.text_input(tp_label, placeholder=f"e.g. {PRICE_HINT[market_key]}",
                                 key=f"tp{i}_price", label_visibility="collapsed")
            if i == 1:
                hint("Your planned exit price.")
            price, err = parse_number(text, f"TP{i}")
            if err:
                st.error(err)
                tp_errs.append((i, err))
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
            st.session_state.setdefault(f"tp{i}_pct_{count}", split_defaults[i - 1])
            pct = st.number_input(f"% of position to close at TP{i}", min_value=0.0,
                                  max_value=100.0, step=5.0, key=f"tp{i}_pct_{count}")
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

# ------------------------------ actions: CALCULATE TRADE / CLEAR TRADE ------------------------------
b1, b2 = st.columns([3, 2])
with b1:
    calc_clicked = st.button("CALCULATE TRADE", type="primary", key="calc_btn", **stretch_kwargs())
with b2:
    st.button("CLEAR TRADE", key="clear_btn", on_click=clear_trade, **stretch_kwargs())

# Everything that feeds the calculation. Compared with the value stored at calculation time.
inputs_sig = (market_key, platform, is_spot, balance, risk_pct, loss_today, use_limits,
              limit_mode, firm, max_risk, daily_limit, (pair_text or "").strip(),
              direction_choice, entry_text.strip(), stop_text.strip(), leverage, margin_mode,
              conv_rate, fee_entry, fee_tp, fee_stop, fee_lot, qty_step, qty_min, avail_in,
              cap_margin, mmr_pct, tuple(tiers) if tiers else None, count,
              tuple(target_prices), tuple(target_pcts), move_be)

if calc_clicked:
    errors = [e for e in (entry_err, stop_err) if e] + [msg for _, msg in tp_errs]
    if entry is not None and stop is not None and entry == stop:
        errors.append("Entry and stop loss cannot be the same price.")
    if count > 1 and last_pct <= 0:
        errors.append("Allocations must leave something for the last target.")
    if tiers_err:
        errors.append(tiers_err)
    if direction_msg:
        errors.append(direction_msg)
    tp_err_idx = {i for i, _ in tp_errs}
    missing = []
    if balance is None:
        missing.append("account balance")
    if entry is None and not entry_err:
        missing.append("entry price")
    if stop is None and not stop_err:
        missing.append("stop-loss price")
    if uses_leverage and leverage is None:
        missing.append("leverage")
    if market["quote"] in ("cross_direct", "cross_inverse") and conv_rate is None:
        missing.append("conversion rate")
    if use_limits and limit_mode == "Prop firm" and firm is None:
        missing.append("prop firm daily loss limit")
    for index, price in enumerate(target_prices, 1):
        if price is None and index not in tp_err_idx:
            missing.append(f"TP{index}")

    had_previous = st.session_state.get("calc") is not None
    st.session_state["calc"] = None  # a failed calculation never leaves old numbers on screen
    st.session_state["calc_issue"] = None
    if errors or missing:
        st.session_state["calc_issue"] = {"errors": errors, "missing": missing,
                                          "cleared": had_previous}
    else:
        fees = {"entry_pct": fee_entry, "tp_pct": fee_tp, "stop_pct": fee_stop,
                "per_lot": fee_lot}
        priced_market = {**pmarket, "fees": fees, "step": qty_step, "min_size": qty_min,
                         "leveraged": uses_leverage, "spot": is_spot}
        targets = list(zip(target_prices, target_pcts))
        try:
            r = calculate(priced_market, balance, risk_pct, entry, stop, targets,
                          conv_rate, float(leverage or 1), max_risk, daily_limit, loss_today,
                          move_be, mmr_pct / 100.0,
                          available_margin=avail_in, cap_to_margin=cap_margin, liq_tiers=tiers,
                          direction=None if direction_choice == "Auto" else direction_choice,
                          margin_mode=margin_mode)
        except ValueError as error:
            st.session_state["calc_issue"] = {"errors": [str(error)], "missing": [],
                                              "cleared": had_previous}
        else:
            dp = max(decimals_of(entry_text.strip().replace(",", "")),
                     decimals_of(stop_text.strip().replace(",", "")), tp_dp)
            pair_label = (pair_text or "").strip().upper() or SHORT_NAMES[market_key]
            unit_label = (base_asset_from_pair((pair_text or "").strip())
                          if market_key == "6" else market["unit"])
            ctx_notes = []
            if market_key == "6":
                ctx_notes.append(f"Quantity step {qty_step:g} and minimum {qty_min:g} are "
                                 "user-entered settings, not verified for the exchange. "
                                 "Confirm them in the terminal.")
                if platform == "Bitfunded":
                    ctx_notes.append("Bitfunded order-entry fields, quantity precision and "
                                     "margin mode support were not verified from official "
                                     "documentation.")
            ctx = {"exchange": platform if market_key == "6" else None,
                   "pair": (pair_text or "").strip().upper() or None,
                   "margin_mode": margin_mode.capitalize() if market_key == "6"
                   and uses_leverage else None,
                   "leverage": float(leverage) if uses_leverage else None,
                   "unit_label": unit_label, "ccy": ccy, "dp": dp, "step": qty_step,
                   "notes": ctx_notes}
            st.session_state["calc"] = {
                "r": r, "ccy": ccy, "market_key": market_key, "platform": platform,
                "is_spot": is_spot, "uses_leverage": uses_leverage, "leverage": leverage,
                "margin_mode": margin_mode, "qty_step": qty_step, "unit_label": unit_label,
                "pair_label": pair_label, "dp": dp, "entry": entry, "stop": stop,
                "balance": balance, "risk_pct": risk_pct, "daily_limit": daily_limit,
                "loss_today": loss_today, "avail_supplied": avail_in is not None,
                "summary": trade_summary_text(r, ctx),
                "qty_plain": quantity_plain(r["size"], qty_step),
                "sig": inputs_sig,
            }

# ------------------------------ results: drawn from the stored calculation ------------------------------
st.markdown("<div class='rtitle'>Results</div>", unsafe_allow_html=True)
issue = st.session_state.get("calc_issue")
snap = st.session_state.get("calc")
if issue:
    items = list(issue["errors"])
    if issue["missing"]:
        items.append("Still needed: " + ", ".join(issue["missing"]) + ".")
    st.error("Please fix the following before calculating:\n\n"
             + "\n".join(f"- {item}" for item in items))
    if issue["cleared"]:
        st.caption("Your previous results were cleared because this calculation was not valid.")
elif snap is None:
    st.info("Fill in the trade inputs and press CALCULATE TRADE.")
else:
    if snap["sig"] != inputs_sig:
        st.warning("Inputs have changed since your last successful calculation, so the results "
                   "below are out of date. Press CALCULATE TRADE to recalculate.")
    else:
        st.info("These results are from your last successful calculation. If you change any "
                "input, press CALCULATE TRADE again to update them.")
    render_results(snap)

# Numeric keyboard on Android for the price boxes only.
if hasattr(st, "iframe"):
    st.iframe(KEYBOARD_JS, height=1)
else:  # older Streamlit
    import streamlit.components.v1 as components
    components.html(KEYBOARD_JS, height=0)