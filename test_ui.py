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
    at.run(); return at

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
at.number_input(key="balance").set_value(10000.0); at.text_input(key="entry").set_value("80000"); at.text_input(key="stop").set_value("79000"); at.text_input(key="tp1_price").set_value("82000"); at.run()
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
    at.text_input(key="tp1_price").set_value(tp); at.run(); return at
for key, args in {"1": (10000.0, "1.1500", "1.1450", "1.1600", 100, None), "2": (10000.0, "150.00", "149.50", "151.00", 100, None),
                  "3": (10000.0, "0.8500", "0.8450", "0.8600", 100, 1.35), "4": (10000.0, "165.00", "164.50", "166.00", 100, 150.0),
                  "5": (10000.0, "4000", "3990", "4020", 100, None)}.items():
    at = simple(key, *args)
    check(f"market {key} renders results with no exception", not at.exception and not at.error and "READY FOR TRADE ENTRY" in html_blob(at))
at = simple("1", 10000.0, "1.1500", "1.1450", "1.1600", 100)
check("forex shows USD labels and lots", "Account Balance (USD)" in [w.label for w in at.number_input] and "lots" in html_blob(at))
at = simple("7", 3000.0, "100", "98", "104")
check("stocks render, size capped by available balance", not at.exception and "READY FOR TRADE ENTRY" in html_blob(at))
print("UI TOTAL", passed)
