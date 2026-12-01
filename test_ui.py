"""Headless UI checks (Streamlit AppTest). Run: python test_ui.py"""
import copy
from streamlit.testing.v1 import AppTest
from position_size_calculator import (MARKETS, apply_platform, calculate, format_quantity, format_rr,
                                      quantity_plain, trade_summary_text)

passed = 0
def check(name, cond):
    global passed
    print(("PASS " if cond else "FAIL ") + name)
    assert cond, name
    passed += 1

def app():
    at = AppTest.from_file("streamlit_app.py", default_timeout=40); at.run(); return at

def calc(at):
    """Results appear only after CALCULATE TRADE is clicked."""
    at.button(key="calc_btn").click().run()
    return at

def clear(at):
    at.button(key="clear_btn").click().run()
    return at

def html_blob(at):
    return " ".join(m.value for m in at.markdown)

def crypto(at, bal, entry, stop, tps, lev=None, platform="Bitfunded", extra=None):
    at.selectbox(key="market").set_value("6").run()
    if platform != "Bitfunded": at.radio(key="platform").set_value(platform).run()
    n = len(tps)
    if n > 1: at.radio(key="n_targets").set_value(n).run()
    at.number_input(key="balance").set_value(bal)
    at.text_input(key="entry").set_value(entry); at.text_input(key="stop").set_value(stop)
    if lev: at.number_input(key="leverage_bf" if platform == "Bitfunded" else "leverage_ot").set_value(lev)
    for i, t in enumerate(tps, 1): at.text_input(key=f"tp{i}_price").set_value(t)
    if extra: extra(at)
    return calc(at)

# ---- empty state and header ----
at = app()
check("empty state renders with no exception", not at.exception)
check("header shows title, subtitle and profile chip", "Position Size Calculator" in html_blob(at) and "Plan risk. Calculate exposure. Execute with precision." in html_blob(at))
at.selectbox(key="market").set_value("6").run()
check("crypto header chip names Bitfunded and Perpetual", "Crypto · Bitfunded · Perpetual" in html_blob(at))

# ---- wording ----
labels = [w.label for w in at.number_input] + [w.label for w in at.text_input]
for want in ("Account Balance (USDT)", "Risk Per Trade (%)", "Trading Pair", "Entry Price (USDT)", "Stop-Loss Price (USDT)"):
    check(f"label present: {want}", want in labels)
check("Direction and Margin Mode controls present", any(r.label == "Direction" for r in at.radio) and any(r.label == "Margin Mode" for r in at.radio))
check("Trading Pair input does not match the numeric-keyboard filter", all("price" not in w.label.lower() for w in at.text_input if w.label == "Trading Pair"))
check("all price text inputs match the numeric-keyboard filter", all("price" in w.label.lower() for w in at.text_input if w.key in ("entry", "stop", "tp1_price")))

# ---- Bitfunded preset ----
lev = at.number_input(key="leverage_bf")
check("Bitfunded leverage capped at 5", lev.max == 5 and lev.min == 1)
check("Bitfunded fee defaults are 0.04 / 0.04 / 0.04", [at.number_input(key=k).value for k in ("fee_entry_6_bf", "fee_tp_6_bf", "fee_stop_6_bf")] == [0.04, 0.04, 0.04])
check("Bitfunded margin mode defaults to Isolated", at.radio(key="margin_mode").value == "Isolated")
at2 = app(); at2.selectbox(key="market").set_value("6").run(); at2.radio(key="platform").set_value("Custom / Other").run()
check("Custom / Other: leverage not capped at 5 and fees are the crypto defaults", at2.number_input(key="leverage_ot").max == 5000 and [at2.number_input(key=k).value for k in ("fee_entry_6_ot", "fee_tp_6_ot", "fee_stop_6_ot")] == [0.06, 0.02, 0.06])
at3 = app(); at3.selectbox(key="market").set_value("1").run()
check("forex has no platform choice and no Bitfunded leverage cap", not any(r.key == "platform" for r in at3.radio) and at3.number_input(key="leverage").max == 5000)

# ---- full calculation: displayed values equal engine values ----
at = crypto(app(), 10000.0, "80000", "79000", ["81000", "83000"], lev=5)
check("full BTC case renders without exception", not at.exception and not at.error)
pm = apply_platform(MARKETS["6"], "Bitfunded"); pm = {**pm, "fees": {"entry_pct": .04, "tp_pct": .04, "stop_pct": .04, "per_lot": 0.0}, "step": 0.001, "min_size": 0.001, "leveraged": True, "spot": False}
r = calculate(pm, 10000.0, 1.0, 80000.0, 79000.0, [(81000.0, 50.0), (83000.0, 50.0)], None, 5.0, 100.0, 300.0, 0.0, True, 0.005, available_margin=None, cap_to_margin=True, liq_tiers=None, direction=None, margin_mode="isolated")
blob = html_blob(at)
check("quantity shown equals engine", format_quantity(r["size"], 0.001, "BTC") in blob)
check("notional, margin, fee, funds shown equal engine", all(f"{v:,.2f} USDT" in blob for v in (r["notional"], r["initial_margin"], r["entry_fee"], r["funds_required"])))
check("net RR shown equals engine", format_rr(r["net_rr"]) in blob and format_rr(r["gross_rr"]) in blob and format_rr(r["price_rr"]) in blob)
check("net profit and loss shown equal engine", f"+{r['net_profit']:,.2f} USDT" in blob and f"-{r['actual_loss']:,.2f} USDT" in blob)
check("all section titles present", all(t in blob for t in ("Trade overview", "Margin &amp; capital requirement", "Entry &amp; exit levels", "Risk &amp; reward analysis", "Liquidation estimate", "READY FOR TRADE ENTRY")))
check("hero label and sentence present", "Quantity to enter" in blob and "calculated BTC quantity to enter in the trading terminal" in blob)
check("liquidation labelled as simplified margin model", "simplified margin model" in blob and "may differ due to maintenance-margin tiers" in blob)
check("fee and cost disclaimer shown", "exclude costs this calculator does not model" in blob)
check("requested vs actual allocation shown", "requested 50%" in blob and "actual 50.0%" in blob)
check("terms explanation present", any("What do these terms mean" in e.label for e in at.expander))
codes = [c.value for c in at.code]
ctx = {"exchange": "Bitfunded", "pair": "BTCUSDT", "margin_mode": "Isolated", "leverage": 5.0, "unit_label": "BTC", "ccy": "USDT", "dp": 0, "step": 0.001}
check("copy text block contains the engine quantity and net RR", any(f"Quantity: {quantity_plain(r['size'], 0.001)} BTC" in c and f"Net RR: {format_rr(r['net_rr'])}" in c for c in codes))
check("copy text names Bitfunded and says which value goes where", any("Exchange: Bitfunded" in c and "MARGIN or COST in USDT" in c and "order VALUE in USDT" in c for c in codes))
check("copy text flags unverified settings", any("not verified" in c for c in codes))

# ---- direction ----
at = crypto(app(), 10000.0, "80000", "79000", ["82000"], lev=5, extra=lambda a: a.radio(key="direction").set_value("SHORT"))
check("direction SHORT with stop below entry shows an error and no results", any("You chose SHORT" in e.value for e in at.error) and "READY FOR TRADE ENTRY" not in html_blob(at))
at = crypto(app(), 10000.0, "79000", "80000", ["78000"], lev=5, extra=lambda a: a.radio(key="direction").set_value("SHORT"))
check("direction SHORT with stop above entry calculates", not at.error and "READY FOR TRADE ENTRY" in html_blob(at))

# ---- margin feasibility messaging ----
at = crypto(app(), 10000.0, "80000", "79000", ["82000"], lev=5, extra=lambda a: a.number_input(key="avail_margin").set_value(3.0))
check("insufficient margin explained", any("cannot support the minimum order" in e.value for e in at.error) and "Not feasible" in html_blob(at))
at = crypto(app(), 10000.0, "80000", "79000", ["82000"], lev=5, extra=lambda a: a.number_input(key="avail_margin").set_value(200.0))
check("partial margin: size cut and explained", any("risk budget" in w.value for w in at.warning) and "Size reduced to fit margin" in html_blob(at))

# ---- cross margin, spot, tiers ----
at = crypto(app(), 10000.0, "80000", "79000", ["82000"], lev=5, extra=lambda a: a.radio(key="margin_mode").set_value("Cross"))
check("cross margin: no liquidation price, note shown", "not estimated" in html_blob(at) and "simplified margin model" not in html_blob(at))
at = app(); at.selectbox(key="market").set_value("6").run(); at.radio(key="crypto_type").set_value("Spot").run()
check("spot hides leverage and margin mode", not any(w.label.startswith("Leverage") for w in at.number_input) and not any(r.key == "margin_mode" for r in at.radio))
at.number_input(key="balance").set_value(10000.0); at.text_input(key="entry").set_value("80000"); at.text_input(key="stop").set_value("79000"); at.text_input(key="tp1_price").set_value("82000"); calc(at)
check("spot calculates with no liquidation section", not at.exception and "READY FOR TRADE ENTRY" in html_blob(at) and "Liquidation estimate" not in html_blob(at))
at = crypto(app(), 100000.0, "80000", "79000", ["82000"], lev=5, extra=lambda a: a.text_area(key="tiers_6").set_value("50000, 0.5, 0\n250000, 1.0, 250\ninf, 2.0, 2750"))
check("tier table used: rate shown", "Maintenance rate used" in html_blob(at))
at = crypto(app(), 10000.0, "80000", "79000", ["82000"], lev=5, extra=lambda a: a.text_area(key="tiers_6").set_value("50000, 0.5"))
check("bad tier table: error and no results", any("Tier line 1" in e.value for e in at.error) and "READY FOR TRADE ENTRY" not in html_blob(at))

# ---- TP split reporting ----
at = crypto(app(), 350.0, "80000", "79000", ["81000", "82000", "83000"], lev=5)
check("TP split rounding warning when allocation shifts more than 5 points", any("Quantity rounding changed your TP split" in w.value for w in at.warning))

# ---- other markets unaffected ----
def simple(key, bal, entry, stop, tp, lev=None, conv=None):
    at = app(); at.selectbox(key="market").set_value(key).run()
    at.number_input(key="balance").set_value(bal)
    at.text_input(key="entry").set_value(entry); at.text_input(key="stop").set_value(stop)
    if lev: at.number_input(key="leverage").set_value(lev)
    if conv: at.number_input(key="conv").set_value(conv)
    at.text_input(key="tp1_price").set_value(tp); return calc(at)
for key, args in {"1": (10000.0, "1.1500", "1.1450", "1.1600", 100, None), "2": (10000.0, "150.00", "149.50", "151.00", 100, None),
                  "3": (10000.0, "0.8500", "0.8450", "0.8600", 100, 1.35), "4": (10000.0, "165.00", "164.50", "166.00", 100, 150.0),
                  "5": (10000.0, "4000", "3990", "4020", 100, None)}.items():
    at = simple(key, *args)
    check(f"market {key} renders results with no exception", not at.exception and not at.error and "READY FOR TRADE ENTRY" in html_blob(at))
at = simple("1", 10000.0, "1.1500", "1.1450", "1.1600", 100)
check("forex shows USD labels and lots", "Account Balance (USD)" in [w.label for w in at.number_input] and "lots" in html_blob(at))
at = simple("7", 3000.0, "100", "98", "104")
check("stocks render, size capped by available balance", not at.exception and "READY FOR TRADE ENTRY" in html_blob(at))

# ================= CALCULATE TRADE / CLEAR TRADE BUTTONS =================
def no_state_warnings(at):
    texts = [w.value for w in at.warning] + [str(e.value) for e in at.exception]
    return not at.exception and not any("Session State API" in t for t in texts)

at = app()
cb, xb = at.button(key="calc_btn"), at.button(key="clear_btn")
check("CALCULATE TRADE is the primary button", cb.label == "CALCULATE TRADE" and cb.proto.type == "primary")
check("CLEAR TRADE is a secondary button, not primary", xb.label == "CLEAR TRADE" and xb.proto.type == "secondary")
check("both buttons render without exceptions (width is checked in the browser, AppTest cannot see it)", not at.exception)
check("initial results area is empty and asks for a click", any("press CALCULATE TRADE" in i.value for i in at.info) and "READY FOR TRADE ENTRY" not in html_blob(at))

def fill_btc(at):
    at.selectbox(key="market").set_value("6").run()
    at.number_input(key="balance").set_value(10000.0); at.text_input(key="entry").set_value("80000")
    at.text_input(key="stop").set_value("79000"); at.number_input(key="leverage_bf").set_value(5)
    at.text_input(key="tp1_price").set_value("82000")
    return at

at = fill_btc(app()); at.run()
check("filling the inputs does not calculate until the button is clicked", "READY FOR TRADE ENTRY" not in html_blob(at))
calc(at)
check("clicking CALCULATE TRADE shows results below the buttons", not at.error and "READY FOR TRADE ENTRY" in html_blob(at))
check("results are stored in session state with their display context", at.session_state["calc"]["ccy"] == "USDT" and "Quantity:" in at.session_state["calc"]["summary"] and at.session_state["calc"]["unit_label"] == "BTC")
check("notice says results are from the last successful calculation", any("last successful calculation" in i.value and "press CALCULATE TRADE again" in i.value for i in at.info))
size1 = at.session_state["calc"]["r"]["size"]
at.run()
check("results survive an unrelated rerun", "READY FOR TRADE ENTRY" in html_blob(at) and at.session_state["calc"]["r"]["size"] == size1)
check("copy-text box still present after the rerun", any("Quantity:" in c.value for c in at.code))
at.number_input(key="risk_pct").set_value(0.5).run()
check("changing an input does not change the stored result", at.session_state["calc"]["r"]["size"] == size1 and "READY FOR TRADE ENTRY" in html_blob(at))
check("changed input shows an out-of-date notice that asks for recalculation", any("Inputs have changed since your last successful calculation" in w.value and "Press CALCULATE TRADE to recalculate" in w.value for w in at.warning))
calc(at)
check("recalculating uses the new input and restores the normal notice", at.session_state["calc"]["r"]["size"] < size1 and not any("Inputs have changed" in w.value for w in at.warning))

# failed validation clears the previous results
at.text_input(key="stop").set_value("80000"); calc(at)
check("failed calculation clears previous results and lists the problem", "READY FOR TRADE ENTRY" not in html_blob(at) and at.session_state["calc"] is None and any("Please fix the following" in e.value and "cannot be the same price" in e.value for e in at.error))
check("failed calculation says the previous results were cleared", any("previous results were cleared" in c.value for c in at.caption))
at.text_input(key="stop").set_value("abc"); calc(at)
check("non-numeric stop is reported without a duplicate 'still needed' entry", any("Stop loss: numbers only" in e.value and "stop-loss price" not in e.value.split("Stop loss: numbers only")[-1] for e in at.error))
at.text_input(key="stop").set_value("79000"); at.text_input(key="tp1_price").set_value("78000"); calc(at)
check("engine validation errors are shown in the same block", any("TP1 must be above entry" in e.value for e in at.error))
at.text_input(key="tp1_price").set_value("82000"); calc(at)
check("fixing the input and recalculating recovers", not any("Please fix" in e.value for e in at.error) and "READY FOR TRADE ENTRY" in html_blob(at))
at = app(); calc(at)
check("clicking with nothing entered lists what is still needed", any("Still needed" in e.value and "account balance" in e.value and "entry price" in e.value for e in at.error))

# ---- CLEAR TRADE ----
at = fill_btc(app())
at.number_input(key="risk_pct").set_value(0.75)
at.radio(key="direction").set_value("LONG")
at.number_input(key="fee_entry_6_bf").set_value(0.05); at.number_input(key="qty_step_6").set_value(0.0001); at.number_input(key="qty_min_6").set_value(0.0001)
at.radio(key="margin_mode").set_value("Cross")
calc(at)
check("setup for clear: a result exists", at.session_state["calc"] is not None and "READY FOR TRADE ENTRY" in html_blob(at))
clear(at)
check("clear: no exception and no session-state API warning", no_state_warnings(at))
check("clear: trading symbol emptied", at.text_input(key="pair_6").value == "")
check("clear: entry and stop emptied", at.text_input(key="entry").value == "" and at.text_input(key="stop").value == "")
check("clear: TP price emptied", at.text_input(key="tp1_price").value == "")
check("clear: direction back to Auto", at.radio(key="direction").value == "Auto")
check("clear: results, errors and copy summary gone", at.session_state["calc"] is None and at.session_state["calc_issue"] is None and "READY FOR TRADE ENTRY" not in html_blob(at) and not any("Quantity:" in c.value for c in at.code) and not at.error)
check("clear: results area back to its initial empty state", any("press CALCULATE TRADE" in i.value for i in at.info) and not at.warning)
check("clear keeps account balance and risk %", at.number_input(key="balance").value == 10000.0 and at.number_input(key="risk_pct").value == 0.75)
check("clear keeps market and platform", at.selectbox(key="market").value == "6" and at.radio(key="platform").value == "Bitfunded")
check("clear keeps leverage and margin mode", at.number_input(key="leverage_bf").value == 5 and at.radio(key="margin_mode").value == "Cross")
check("clear keeps fees and order-size rules", at.number_input(key="fee_entry_6_bf").value == 0.05 and at.number_input(key="qty_step_6").value == 0.0001 and at.number_input(key="qty_min_6").value == 0.0001)

# clear resets R:R inputs and allocations but keeps the target setup
at = app(); at.selectbox(key="market").set_value("6").run(); at.radio(key="n_targets").set_value(3).run()
at.radio(key="tp1_mode").set_value("R:R").run()
at.number_input(key="tp1_rr").set_value(2.0); at.number_input(key="tp1_pct_3").set_value(20.0); at.number_input(key="tp2_pct_3").set_value(20.0)
at.text_input(key="tp2_price").set_value("83000"); at.text_input(key="tp3_price").set_value("84000"); at.run()
clear(at)
check("clear: R:R input emptied", at.number_input(key="tp1_rr").value is None)
check("clear: all TP prices emptied", all(at.text_input(key=f"tp{i}_price").value == "" for i in (2, 3)))
check("clear: allocations back to the 40 / 30 split", at.number_input(key="tp1_pct_3").value == 40.0 and at.number_input(key="tp2_pct_3").value == 30.0)
check("clear keeps the number of targets and each Price or R:R choice", at.radio(key="n_targets").value == 3 and at.radio(key="tp1_mode").value == "R:R")
check("clear: no session-state API warning with three targets", no_state_warnings(at))

# clear removes validation errors; a new trade can start straight away
at = fill_btc(app()); at.text_input(key="stop").set_value("80000"); calc(at)
check("setup for clear: validation error is showing", any("Please fix" in e.value for e in at.error))
clear(at)
check("clear removes the validation error block", not at.error and at.session_state["calc_issue"] is None)
at.text_input(key="pair_6").set_value("ethusdt"); at.text_input(key="entry").set_value("3000"); at.text_input(key="stop").set_value("2950"); at.text_input(key="tp1_price").set_value("3100"); calc(at)
check("a second trade calculates without reconfiguring balance, market, platform or leverage", not at.error and "READY FOR TRADE ENTRY" in html_blob(at) and at.session_state["calc"]["unit_label"] == "ETH" and at.session_state["calc"]["balance"] == 10000.0 and at.session_state["calc"]["leverage"] == 5)

# a blank symbol must not break the quantity unit
at = fill_btc(app()); at.text_input(key="pair_6").set_value(""); calc(at)
check("blank symbol falls back to 'coins' as the unit", at.session_state["calc"]["unit_label"] == "coins" and "READY FOR TRADE ENTRY" in html_blob(at))
check("blank symbol is left out of the copy text", not any("\nPair:" in c.value for c in at.code))

# forex: clear works for a non-crypto market and keeps its settings
at = app(); at.selectbox(key="market").set_value("1").run()
at.number_input(key="balance").set_value(10000.0); at.text_input(key="entry").set_value("1.1500"); at.text_input(key="stop").set_value("1.1450"); at.number_input(key="leverage").set_value(100); at.text_input(key="tp1_price").set_value("1.1600"); calc(at)
check("forex calculates after a click", not at.error and "READY FOR TRADE ENTRY" in html_blob(at))
clear(at)
check("forex clear empties the trade and keeps market, balance and leverage", at.text_input(key="entry").value == "" and at.text_input(key="pair_1").value == "" and at.selectbox(key="market").value == "1" and at.number_input(key="balance").value == 10000.0 and at.number_input(key="leverage").value == 100 and no_state_warnings(at))

print("UI TOTAL", passed)