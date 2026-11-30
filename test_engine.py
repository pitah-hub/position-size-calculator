import math, copy
from position_size_calculator import (MARKETS, PLATFORMS, apply_platform, calculate, decimals_of, fmt_price, parse_tiers,
    quantity_plain, format_quantity, format_rr, base_asset_from_pair, trade_summary_text)

def run(key, bal, risk, entry, stop, tps, conv=None, lev=100, maxr=None, daily=None, today=0.0, be=True, fees=None, over=None, **kw):
    m = copy.deepcopy(MARKETS[key])
    if over: m.update(over)
    if fees: m["fees"].update(fees)
    return calculate(m, bal, risk, entry, stop, tps, conv, lev, maxr, daily, today, be, **kw)

def close(a, b, tol=1e-6): return abs(a-b) <= tol*max(1, abs(b))
n = 0
def check(name, cond):
    global n; n += 1
    print(("PASS " if cond else "FAIL ") + name)
    assert cond, name

# forex long
r = run("1", 10000, 1, 1.1500, 1.1450, [(1.1600, 100)])
check("EURUSD long size 0.20", close(r["size"], 0.20)); check("direction long", r["direction"]=="LONG")
check("EURUSD loss $100", close(r["actual_loss"], 100)); check("EURUSD 2R profit 200", close(r["stages"][0]["profit"], 200))
check("EURUSD margin 1:100", close(r["margin"], 0.2*100000*1.15/100))
# short
r = run("1", 10000, 1, 1.1450, 1.1500, [(1.1350, 100)])
check("short direction", r["direction"]=="SHORT"); check("short profit 200", close(r["stages"][0]["profit"], 200))
# JPY
r = run("2", 10000, 1, 150.0, 149.5, [(151.0, 100)])
check("USDJPY size 0.29 (rounded down)", close(r["size"], 0.29)); check("USDJPY loss <= 100", r["actual_loss"] <= 100+1e-9)
check("USDJPY margin = size*100000/lev", close(r["margin"], 0.29*1000))
# crosses
r = run("3", 10000, 1, 0.8500, 0.8450, [(0.8600, 100)], conv=1.35)
check("EURGBP loss <=100", r["actual_loss"] <= 100+1e-9 and r["actual_loss"] > 90)
r = run("4", 10000, 1, 165.0, 164.5, [(166.0, 100)], conv=150.0)
check("EURJPY loss <=100", r["actual_loss"] <= 100+1e-9 and r["actual_loss"] > 90)
# gold
r = run("5", 10000, 1, 4000, 3990, [(4020, 100)])
check("gold size 0.10", close(r["size"], 0.10)); check("gold loss 100", close(r["actual_loss"], 100))
# BTC with fees
r = run("6", 10000, 1, 80000, 79000, [(82000, 100)])
exp = 100/(1000 + 0.0006*80000 + 0.0006*79000)
check("BTC size 0.091", close(r["size"], 0.091)); check("BTC fees included in loss", r["actual_loss"] > 0.091*1000)
check("BTC loss <= risk", r["actual_loss"] <= 100)
# stocks
r = run("7", 10000, 1, 100, 98, [(104, 100)], lev=1)
check("stocks 50 shares", close(r["size"], 50)); check("stocks no liquidation", r["liquidation"] is None)
# caps
r = run("1", 10000, 1, 1.1500, 1.1450, [(1.16, 100)], maxr=50)
check("cap per trade", close(r["dollar_risk"], 50) and "max loss per trade" in r["capped_by"])
r = run("1", 10000, 1, 1.1500, 1.1450, [(1.16, 100)], daily=300, today=280)
check("cap daily room 20", close(r["dollar_risk"], 20) and r["actual_loss"] <= 20)
r = run("1", 10000, 1, 1.1500, 1.1450, [(1.16, 100)], daily=300, today=300)
check("daily limit reached -> size 0", r["size"] == 0 and r["actual_loss"] == 0)
r = run("5", 100, 1, 4000, 3900, [(4200, 100)])
check("risk below min lot -> size 0", r["size"] == 0)
# splits
r = run("1", 10000, 1, 1.1500, 1.1450, [(1.155, 40), (1.16, 30), (1.17, 30)])
check("split sums to size", close(sum(s["size"] for s in r["stages"]), r["size"]))
check("split last gets remainder", close(r["stages"][2]["size"], 0.06))
check("BE scenario: TP1 then entry is positive", r["scenarios"][1][1] > 0)
r2 = run("1", 10000, 1, 1.1500, 1.1450, [(1.155, 50), (1.16, 50)], be=False)
check("no BE: TP1 then stop = TP1 profit - remaining loss", close(r2["scenarios"][1][1], r2["stages"][0]["profit"] - r2["actual_loss"]/2))
check("stop scenario equals -loss", close(r["scenarios"][0][1], -r["actual_loss"]))
# fees reduce profit
r = run("1", 10000, 1, 1.1500, 1.1450, [(1.16, 100)], fees={"per_lot": 3.5})
check("per-lot commission raises loss and lowers profit", r["size"] < 0.2 and r["stages"][0]["profit"] < 200*r["size"]/0.2)
# liquidation
r = run("6", 10000, 1, 80000, 79000, [(82000, 100)], lev=100)
check("liq before stop at 100x", r["liq_before_stop"])
r = run("6", 10000, 1, 80000, 70000, [(90000, 100)], lev=5)
check("liq after stop at 5x", not r["liq_before_stop"] and r["liquidation"] < 70000)
# errors
for name, kw in [("same price", dict(entry=1.1, stop=1.1, tps=[(1.2,100)])),
                 ("TP wrong side long", dict(entry=1.15, stop=1.14, tps=[(1.14,100)])),
                 ("alloc not 100", dict(entry=1.15, stop=1.14, tps=[(1.16,60),(1.17,30)]))]:
    try:
        run("1", 10000, 1, kw["entry"], kw["stop"], kw["tps"]); ok = False
    except ValueError: ok = True
    check("error: " + name, ok)
check("decimals_of", decimals_of("1.1500")==4 and decimals_of("4000")==0 and decimals_of("80,000.5")==1)
check("fmt_price", fmt_price(80000, 2) == "80,000.00")

def raises(fn, text=None):
    try: fn()
    except ValueError as e: return text is None or text in str(e)
    return False

# ---- TP ordering ----
check("TP order long: TP2 closer than TP1 rejected", raises(lambda: run("1", 10000, 1, 1.15, 1.145, [(1.16, 50), (1.155, 50)]), "TP2 must be farther"))
check("TP order short: TP2 closer than TP1 rejected", raises(lambda: run("1", 10000, 1, 1.145, 1.15, [(1.135, 50), (1.14, 50)]), "TP2 must be farther"))
check("TP order: equal TPs rejected", raises(lambda: run("1", 10000, 1, 1.15, 1.145, [(1.16, 50), (1.16, 50)])))
check("TP order: TP3 before TP2 rejected", raises(lambda: run("1", 10000, 1, 1.15, 1.145, [(1.155, 40), (1.17, 30), (1.16, 30)]), "TP3 must be farther"))
check("0% target rejected", raises(lambda: run("1", 10000, 1, 1.15, 1.145, [(1.155, 0), (1.16, 100)])))

# ---- zero-size stages / splitting ----
r = run("6", 350, 1, 80000, 79000, [(82000, 100)])
check("setup: 0.003 BTC position", close(r["size"], 0.003))
r = run("6", 350, 1, 80000, 79000, [(81000, 40), (82000, 30), (83000, 30)])
sz = [s["size"] for s in r["stages"]]
check("0.003 BTC across 3 targets gives 0.001 each", all(close(x, 0.001) for x in sz) and close(sum(sz), r["size"]))
r = run("6", 350, 1, 80000, 79000, [(81000, 50), (82000, 50)])
check("0.003 BTC 50/50 keeps min size each and sums", all(s["size"] >= 0.001 - 1e-12 for s in r["stages"]) and close(sum(s["size"] for s in r["stages"]), 0.003))
try:
    run("6", 230, 1, 80000, 79000, [(81000, 40), (82000, 30), (83000, 30)]); ok = False
except ValueError as e:
    ok = "too small to split into 3 targets" in str(e) and "Use 2 targets" in str(e)
check("0.002 BTC into 3 targets: split error says use 2", ok)
r = run("6", 230, 1, 80000, 79000, [(81000, 50), (82000, 50)])
check("0.002 BTC into 2 targets: 0.001 each", all(close(x["size"], 0.001) for x in r["stages"]))
try:
    run("6", 120, 1, 80000, 79000, [(81000, 50), (82000, 50)]); ok = False
except ValueError as e:
    ok = "too small to split into 2 targets" in str(e) and "Use 1 target" in str(e)
check("0.001 BTC into 2 targets: split error says use 1", ok)
r = run("6", 120, 1, 80000, 79000, [(82000, 100)])
check("0.001 BTC with 1 target works", close(r["size"], 0.001) and close(r["stages"][0]["size"], 0.001))
r = run("6", 105, 1, 80000, 79000, [(81000, 50), (82000, 50)])
check("risk below min size gives size 0, not a split error", r["size"] == 0 and all(x["size"] == 0 for x in r["stages"]))
check("more than 3 targets rejected", raises(lambda: run("6", 350, 1, 80000, 79000, [(81000,25),(82000,25),(83000,25),(84000,25)]), "1 to 3"))
# big-position splits always sum exactly and respect step
r = run("6", 100000, 1, 80000, 79000, [(81000, 33), (82000, 33), (83000, 34)])
check("large split sums exactly", close(sum(s["size"] for s in r["stages"]), r["size"], 1e-9))
check("large split is on step", all(abs(s["size"]/0.001 - round(s["size"]/0.001)) < 1e-6 for s in r["stages"]))

# ---- per-symbol step and minimum ----
r = run("6", 10000, 1, 3000, 2950, [(3100, 100)], over={"step": 0.01, "min_size": 0.01})
check("ETH-like step 0.01 -> multiple of 0.01", abs(r["size"]/0.01 - round(r["size"]/0.01)) < 1e-6 and r["size"] > 0)
r = run("6", 10000, 1, 150, 145, [(160, 100)], over={"step": 1, "min_size": 1})
check("SOL-like whole-coin step", close(r["size"], round(r["size"])) and r["size"] >= 1)
r = run("6", 10000, 1, 80000, 79000, [(82000, 100)], over={"step": 0.0001, "min_size": 0.0001})
check("finer step 0.0001 gives 4dp size", close(r["size"], 0.0912) and r["actual_loss"] <= 100)
r = run("6", 10000, 1, 80000, 79000, [(82000, 100)], over={"step": 0.25, "min_size": 0.25})
check("step 0.25 handled (size 0 since 0.25 coin risk exceeds budget)", r["size"] == 0)
r = run("6", 1000000, 1, 80000, 79000, [(82000, 100)], over={"step": 0.25, "min_size": 0.25})
check("step 0.25 gives multiples of 0.25", abs(r["size"]/0.25 - round(r["size"]/0.25)) < 1e-9 and r["size"] > 0)
check("min below step rejected", raises(lambda: run("6", 10000, 1, 80000, 79000, [(82000, 100)], over={"step": 0.01, "min_size": 0.001}), "Minimum"))
check("step 0 rejected", raises(lambda: run("6", 10000, 1, 80000, 79000, [(82000, 100)], over={"step": 0, "min_size": 0})))
r = run("6", 10000, 1, 80000, 79000, [(82000, 100)], over={"step": 0.001, "min_size": 0.1})
check("min size larger than risk allows -> size 0", r["size"] == 0)

# ---- spot vs perpetual ----
check("spot short rejected", raises(lambda: run("6", 10000, 1, 79000, 80000, [(78000, 100)], lev=1, over={"spot": True, "leveraged": False}), "Spot cannot be shorted"))
r = run("6", 10000, 1, 80000, 79000, [(82000, 100)], lev=1, over={"spot": True, "leveraged": False})
check("spot long: no liquidation estimate", r["liquidation"] is None and r["liq_before_stop"] is False)
r = run("6", 10000, 1, 80000, 79000, [(82000, 100)], lev=1, over={"spot": True, "leveraged": False})
check("spot margin equals full trade value", close(r["margin"], r["notional"]))
r = run("6", 10000, 1, 79000, 80000, [(78000, 100)], lev=10)
check("perp short works with liquidation above entry", r["liquidation"] > 79000)


# ================= SLIPPAGE =================
base = run("1", 10000, 1, 1.1500, 1.1450, [(1.1600, 100)])
r = run("1", 10000, 1, 1.1500, 1.1450, [(1.1600, 100)], slippage={"entry_pct": 0.01, "stop_pct": 0.02})
check("slippage: long entry fills higher", r["entry_fill"] > 1.15 and close(r["entry_fill"], 1.15*1.0001))
check("slippage: long stop fills lower", r["stop_fill"] < 1.145 and close(r["stop_fill"], 1.145*0.9998))
check("slippage shrinks size", r["size"] < base["size"])
check("slippage: worst-case loss stays within risk", r["actual_loss"] <= 100 + 1e-9 and r["actual_loss"] > 90)
check("slippage cost reported", r["slippage_in_loss"] > 0 and r["slippage_all_hit"] > 0)
rs = run("1", 10000, 1, 1.1450, 1.1500, [(1.1350, 100)], slippage={"entry_pct": 0.01, "stop_pct": 0.02})
check("slippage short: entry fills lower, stop fills higher", rs["entry_fill"] < 1.145 and rs["stop_fill"] > 1.15)
check("slippage: TP too close rejected", raises(lambda: run("1", 10000, 1, 1.1500, 1.1450, [(1.1502, 100)], slippage={"entry_pct": 0.02}), "too close to entry"))
check("slippage: negative rejected", raises(lambda: run("1", 10000, 1, 1.15, 1.145, [(1.16, 100)], slippage={"entry_pct": -1})))
r = run("1", 10000, 1, 1.15, 1.145, [(1.155, 50), (1.16, 50)], slippage={"entry_pct": 0.01, "stop_pct": 0.02})
check("slippage: BE exit after TP1 costs money", r["scenarios"][1][1] < r["stages"][0]["profit"])
check("slippage: stop scenario equals -loss", close(r["scenarios"][0][1], -r["actual_loss"]))
r = run("1", 10000, 1, 1.15, 1.145, [(1.16, 100)], slippage={"tp_pct": 0.01})
check("slippage: TP fill lower for long", r["stages"][0]["fill"] < 1.16)

# ================= FUNDING =================
nf = run("6", 10000, 1, 80000, 79000, [(82000, 100)])
fl = run("6", 10000, 1, 80000, 79000, [(82000, 100)], funding={"rate_pct_8h": 0.01, "hours": 8})
check("funding long pays: size not larger", fl["size"] <= nf["size"])
check("funding: cost = rate * notional * hours/8", close(fl["funding_all_hit"], fl["size"]*80000*0.0001))
check("funding: worst-case loss still within risk", fl["actual_loss"] <= 100 + 1e-9)
check("funding: stop scenario equals -loss", close(fl["scenarios"][0][1], -fl["actual_loss"]))
f24 = run("6", 10000, 1, 80000, 79000, [(82000, 100)], funding={"rate_pct_8h": 0.01, "hours": 24})
check("funding scales with holding time", close(f24["funding_all_hit"]/f24["size"], 3*fl["funding_all_hit"]/fl["size"], 1e-9))
fneg = run("6", 10000, 1, 80000, 79000, [(82000, 100)], funding={"rate_pct_8h": -0.01, "hours": 8})
check("funding received (long, negative rate) is ignored", close(fneg["size"], nf["size"]) and fneg["funding_all_hit"] == 0)
fs = run("6", 10000, 1, 79000, 80000, [(77000, 100)], funding={"rate_pct_8h": 0.01, "hours": 8})
check("funding received (short, positive rate) is ignored", fs["funding_all_hit"] == 0)
fs2 = run("6", 10000, 1, 79000, 80000, [(77000, 100)], funding={"rate_pct_8h": -0.01, "hours": 8})
check("short pays when rate negative", fs2["funding_all_hit"] > 0)
check("funding ignored on spot", run("6", 10000, 1, 80000, 79000, [(82000, 100)], lev=1, over={"spot": True, "leveraged": False}, funding={"rate_pct_8h": 0.5, "hours": 48})["funding_all_hit"] == 0)
check("funding negative hours rejected", raises(lambda: run("6", 10000, 1, 80000, 79000, [(82000, 100)], funding={"rate_pct_8h": 0.01, "hours": -1})))

# ================= AVAILABLE MARGIN =================
r = run("7", 3000, 5, 100, 99, [(110, 100)], lev=1)
check("stocks: size capped to what balance can buy", close(r["size"], 30) and r["margin_capped"] and r["margin_ok"])
check("stocks: risk-based size reported", close(r["size_risk"], 150))
check("stocks: loss after cap below budget", close(r["actual_loss"], 30) and r["actual_loss"] < r["dollar_risk"])
r = run("7", 3000, 5, 100, 99, [(110, 100)], lev=1, cap_to_margin=False)
check("cap off: size kept, margin flagged not ok", close(r["size"], 150) and not r["margin_ok"] and not r["margin_capped"])
r = run("7", 3000, 5, 100, 99, [(110, 100)], lev=1, fees={"entry_pct": 1.0})
check("margin cap includes the entry fee (29 not 30)", close(r["size"], 29))
r = run("6", 10000, 1, 80000, 79000, [(82000, 100)], lev=10, available_margin=500)
check("available margin (other positions) limits size", r["margin_capped"] and r["margin_needed"] <= 500 and r["size"] > 0)
r = run("6", 10000, 1, 80000, 79000, [(82000, 100)], lev=10, available_margin=0)
check("zero available margin gives size 0", r["size"] == 0 and r["margin_ok"])
r = run("6", 10000, 1, 80000, 79000, [(82000, 100)], lev=10)
check("normal case not capped", not r["margin_capped"] and r["margin_ok"] and close(r["available_margin"], 10000))

# ================= TP ALLOCATION REPORTING =================
r = run("6", 350, 1, 80000, 79000, [(81000, 40), (82000, 30), (83000, 30)])
check("req_pct kept as requested", [st["req_pct"] for st in r["stages"]] == [40, 30, 30])
check("actual_pct shows rounding effect", all(close(st["actual_pct"], 33.3333333, 1e-6) for st in r["stages"]))
check("actual_pct sums to 100", close(sum(st["actual_pct"] for st in r["stages"]), 100))
r = run("1", 10000, 1, 1.15, 1.145, [(1.155, 50), (1.16, 50)])
check("clean split: actual equals requested", all(close(st["actual_pct"], st["req_pct"]) for st in r["stages"]))

# ================= R:R =================
r = run("1", 10000, 1, 1.15, 1.145, [(1.16, 100)])
check("gross R:R = 2.0, net equals gross with zero costs", close(r["gross_rr"], 2.0) and close(r["blended_rr"], 2.0) and close(r["stages"][0]["net_r"], 2.0))
r = run("6", 10000, 1, 80000, 79000, [(82000, 100)], slippage={"entry_pct": 0.02, "stop_pct": 0.05}, funding={"rate_pct_8h": 0.01, "hours": 8})
check("net R below gross R once costs exist", r["blended_rr"] < r["gross_rr"] and r["stages"][0]["net_r"] < r["stages"][0]["r"])
r = run("6", 100000, 1, 80000, 79000, [(81000, 50), (83000, 50)])
check("price-based RR uses requested allocation exactly", close(r["price_rr"], 0.5*1 + 0.5*3, 1e-9))
check("gross RR is profit/loss in money and close to price RR (allocation rounding only)", abs(r["gross_rr"] - r["price_rr"]) < 0.01)
r = run("6", 100, 1, 80000, 79000, [(82000, 100)])
check("size 0 still reports a gross R:R", r["size"] == 0 and close(r["gross_rr"], 2.0))

# ================= LIQUIDATION =================
r = run("6", 100000, 0.5, 80000, 79000, [(82000, 100)], lev=10)
check("liquidation long matches published formula (mmr 0.5%)", close(r["liquidation"], 80000*(1-0.1)/(1-0.005), 1e-9))
r = run("6", 100000, 0.5, 79000, 80000, [(77000, 100)], lev=10)
check("liquidation short matches published formula", close(r["liquidation"], 79000*(1+0.1)/(1+0.005), 1e-9))
tiers = parse_tiers("50000, 0.5, 0\n250000, 1.0, 250\ninf, 2.0, 2750")
check("parse_tiers sample", tiers == [(50000.0, 0.005, 0.0), (250000.0, 0.01, 250.0), (float("inf"), 0.02, 2750.0)])
r = run("6", 100000, 1, 80000, 79000, [(82000, 100)], lev=10, liq_tiers=tiers)
ntl = r["notional"]; up, rate, cum = r["liq_tier"]
exp = 80000*(1 - 1/10 - cum/ntl)/(1 - rate)
check("tiered liquidation uses tier mmr and maintenance amount", close(r["liquidation"], exp, 1e-9) and rate == 0.01 and cum == 250)
r = run("6", 360000, 1, 80000, 79000, [(82000, 100)], lev=10, liq_tiers=tiers)
n_lp = r["notional"]*r["liquidation"]/80000
check("tier re-evaluated at liquidation value (entry in tier 3, liq in tier 2)", r["notional"] > 250000 and 50000 < n_lp <= 250000 and r["liq_tier"][1] == 0.01)
check("position above top tier rejected", raises(lambda: run("6", 100000, 1, 80000, 79000, [(82000, 100)], lev=10, liq_tiers=[(50000.0, 0.005, 0.0)]), "largest tier"))
check("parse_tiers blank gives None", parse_tiers("") is None and parse_tiers("# only a comment") is None)
check("parse_tiers wrong column count", raises(lambda: parse_tiers("50000, 0.5"), "Tier line 1"))
check("parse_tiers non-number", raises(lambda: parse_tiers("50,000, 0.5, 0"), "Tier line 1"))
check("parse_tiers not increasing", raises(lambda: parse_tiers("100000, 0.5, 0\n50000, 1, 250"), "increase"))
check("parse_tiers negative rate", raises(lambda: parse_tiers("50000, -1, 0"), "mmr_pct"))
r = run("6", 10000, 1, 80000, 70000, [(90000, 100)], lev=5)
lp = 80000*(1-1/5)/(1-0.005)
check("liq gap at 5x equals (stop - liq) / stop distance and clears the buffer", close(r["liq_gap"], (70000-lp)/10000, 1e-9) and r["liq_gap"] > 0.25 and not r["liq_before_stop"])
r = run("6", 10000, 1, 80000, 79000, [(82000, 100)], lev=100)
check("liq gap not positive at 100x", r["liq_gap"] <= 0 and r["liq_before_stop"])
r = run("6", 10000, 1, 80000, 79000, [(82000, 100)], lev=1, over={"spot": True, "leveraged": False})
check("spot: no liq gap or tier", r["liq_gap"] is None and r["liq_tier"] is None)


# ================= BITFUNDED UPDATE =================
BF = apply_platform(MARKETS["6"], "Bitfunded")
OT = apply_platform(MARKETS["6"], "Custom / Other")
def runm(mkt, bal, risk, entry, stop, tps, lev=5, **kw):
    return calculate(copy.deepcopy(mkt), bal, risk, entry, stop, tps, None, lev, None, None, 0.0, True, **kw)

# --- preset ---
check("Bitfunded preset fees are 0.04 / 0.04 / 0.04", BF["fees"]["entry_pct"] == 0.04 and BF["fees"]["tp_pct"] == 0.04 and BF["fees"]["stop_pct"] == 0.04)
check("Bitfunded preset max leverage 5, isolated default", BF["max_leverage"] == 5 and PLATFORMS["Bitfunded"]["margin_mode"] == "isolated")
check("Custom preset keeps existing crypto fees and no cap", OT["fees"] == MARKETS["6"]["fees"] and "max_leverage" not in OT)
check("preset does not set quantity step or minimum (not verified)", BF["step"] == MARKETS["6"]["step"] and BF["min_size"] == MARKETS["6"]["min_size"])
check("preset not applied to non-crypto markets", all(apply_platform(MARKETS[k], "Bitfunded")["fees"] == MARKETS[k]["fees"] and "max_leverage" not in apply_platform(MARKETS[k], "Bitfunded") for k in "12345 7".replace(" ", "")))
check("leverage 5 allowed on Bitfunded", runm(BF, 10000, 1, 80000, 79000, [(82000, 100)], lev=5)["size"] > 0)
check("leverage 6 rejected on Bitfunded", raises(lambda: runm(BF, 10000, 1, 80000, 79000, [(82000, 100)], lev=6), "cannot exceed 5x"))
check("leverage 20 allowed on Custom / Other", runm(OT, 10000, 1, 80000, 79000, [(82000, 100)], lev=20)["size"] > 0)
check("no leverage cap on forex", run("1", 10000, 1, 1.15, 1.145, [(1.16, 100)], lev=500)["size"] > 0)

# --- fees at 0.04% ---
r = runm(BF, 10000, 1, 80000, 79000, [(82000, 100)], lev=5)
q = r["size"]
check("opening fee = notional * 0.04%", close(r["entry_fee"], q * 80000 * 0.0004))
check("TP closing fee = TP notional * 0.04%", close(r["fees_all_hit"] - r["entry_fee"], q * 82000 * 0.0004))
exp_loss = q * 1000 + q*80000*0.0004 + q*79000*0.0004
check("stop closing fee = stop notional * 0.04% (inside worst-case loss)", close(r["actual_loss"], exp_loss))
check("worst-case loss within risk budget", r["actual_loss"] <= 100 + 1e-9)

# --- margin ---
a = runm(BF, 10000, 1, 80000, 79000, [(82000, 100)], lev=1)
b = runm(BF, 10000, 1, 80000, 79000, [(82000, 100)], lev=5)
check("margin at 1x equals position notional", close(a["initial_margin"], a["notional"]))
check("margin at 5x equals notional / 5", close(b["initial_margin"], b["notional"] / 5))
check("risk-based quantity unchanged when leverage changes", close(a["size"], b["size"]) and close(a["risk_based_size"], b["risk_based_size"]))
check("higher leverage lowers initial margin", b["initial_margin"] < a["initial_margin"] and close(b["initial_margin"]*5, a["initial_margin"]))
check("notional = quantity * entry", close(b["notional"], b["size"] * 80000))
check("funds required = initial margin + opening fee", close(b["funds_required"], b["initial_margin"] + b["entry_fee"]) and close(b["funds_required"], b["margin_needed"]))
check("margin based on final rounded quantity", close(b["initial_margin"], b["size"] * 80000 / 5))
check("final size is min of risk-based and margin-based", close(b["size"], min(b["risk_based_size"], b["margin_based_size"])))

# --- insufficient margin ---
r = runm(BF, 10000, 1, 80000, 79000, [(82000, 100)], lev=5, available_margin=3)
check("insufficient margin: size 0, status and explanation", r["size"] == 0 and r["margin_status"] == "insufficient" and "cannot support the minimum order" in r["margin_note"])
r = runm(BF, 10000, 1, 80000, 79000, [(82000, 100)], lev=5, available_margin=200)
check("partial margin: capped, never above risk, explained", r["margin_status"] == "capped" and r["actual_loss"] < 100 and r["margin_needed"] <= 200 and "risk budget" in r["margin_note"])
check("margin cap never increases risk budget", r["dollar_risk"] <= 100 + 1e-9 and r["size"] <= r["risk_based_size"] + 1e-12)
r = runm(BF, 10000, 1, 80000, 79000, [(82000, 100)], lev=5, available_margin=200, cap_to_margin=False)
check("cap off: risk size kept, status over, shortfall explained", r["margin_status"] == "over" and close(r["size"], r["risk_based_size"]) and "exceed available margin" in r["margin_note"])
check("normal case status ok, no note", b["margin_status"] == "ok" and b["margin_note"] == "")

# --- rounding ---
r = runm(BF, 10000, 1, 80000, 79000, [(82000, 100)], lev=5)
exact = r["size_exact"]
check("quantity rounded DOWN to step", r["size"] <= exact and exact - r["size"] < 0.001 and abs(r["size"]/0.001 - round(r["size"]/0.001)) < 1e-9)
r2 = calculate(copy.deepcopy({**BF, "step": 0.01, "min_size": 0.01}), 10000, 1, 80000, 79000, [(82000, 100)], None, 5, None, None, 0.0, True)
check("custom step 0.01 rounds down to 0.09", close(r2["size"], 0.09))

# --- direction and margin mode ---
check("direction LONG with stop below entry accepted", runm(BF, 10000, 1, 80000, 79000, [(82000, 100)], direction="LONG")["direction"] == "LONG")
check("direction SHORT with stop above entry accepted", runm(BF, 10000, 1, 79000, 80000, [(78000, 100)], direction="SHORT")["direction"] == "SHORT")
check("direction LONG with stop above entry rejected", raises(lambda: runm(BF, 10000, 1, 79000, 80000, [(78000, 100)], direction="LONG"), "You chose LONG"))
check("direction SHORT with stop below entry rejected", raises(lambda: runm(BF, 10000, 1, 80000, 79000, [(82000, 100)], direction="short"), "You chose SHORT"))
check("direction None keeps auto-detect", runm(BF, 10000, 1, 79000, 80000, [(78000, 100)])["direction"] == "SHORT")
check("direction invalid value rejected", raises(lambda: runm(BF, 10000, 1, 80000, 79000, [(82000, 100)], direction="UP")))
r = runm(BF, 10000, 1, 80000, 79000, [(82000, 100)], margin_mode="cross")
check("cross margin: no liquidation estimate, note given", r["liquidation"] is None and "not estimated" in r["liq_note"] and r["size"] > 0)
r = runm(BF, 10000, 1, 80000, 79000, [(82000, 100)], margin_mode="isolated")
check("isolated margin: estimate present, no note", r["liquidation"] is not None and r["liq_note"] == "")
check("margin mode invalid rejected", raises(lambda: runm(BF, 10000, 1, 80000, 79000, [(82000, 100)], margin_mode="portfolio")))

# --- RR / profit keys ---
r = runm(BF, 10000, 1, 80000, 79000, [(81000, 50), (83000, 50)], lev=5)
net_by_hand = sum(st["profit"] for st in r["stages"])
check("net profit equals sum of per-target net profits", close(r["net_profit"], net_by_hand))
check("net RR = net profit / worst-case loss", close(r["net_rr"], net_by_hand / r["actual_loss"]) and close(r["net_rr"], r["blended_rr"]))
check("gross profit = sum of per-target gross profits", close(r["gross_profit"], sum(st["gross_profit"] for st in r["stages"])))
check("gross RR = gross profit / gross loss", close(r["gross_rr"], r["gross_profit"] / r["gross_loss"]))
check("net RR below gross RR when fees apply", r["net_rr"] < r["gross_rr"])
check("price RR from requested allocation", close(r["price_rr"], 2.0, 1e-9))
check("TP net profit is net of opening and closing fee", close(r["stages"][0]["profit"], r["stages"][0]["gross_profit"] - r["stages"][0]["size"]*80000*0.0004 - r["stages"][0]["size"]*81000*0.0004))

# --- helpers and copy summary ---
check("quantity_plain has no thousands separators and uses step precision", quantity_plain(1234.5, 0.001) == "1234.500" and quantity_plain(0.08, 0.001) == "0.080")
check("format_quantity", format_quantity(0.08, 0.001, "BTC") == "0.080 BTC" and format_quantity(3, 1, "shares") == "3 shares")
check("base_asset_from_pair", base_asset_from_pair("BTCUSDT") == "BTC" and base_asset_from_pair("eth/usdc") == "ETH" and base_asset_from_pair("") == "coins" and base_asset_from_pair("SOL-USDT") == "SOL")
check("format_rr", format_rr(1.8571) == "1:1.86")
ctx = {"exchange": "Bitfunded", "pair": "BTCUSDT", "margin_mode": "Isolated", "leverage": 5.0, "unit_label": "BTC",
       "ccy": "USDT", "dp": 0, "step": 0.001, "notes": ["Quantity step 0.001 is an unverified placeholder."]}
r = runm(BF, 10000, 1, 80000, 79000, [(81000, 50), (83000, 50)], lev=5)
txt = trade_summary_text(r, ctx)
check("summary: quantity matches engine", f"Quantity: {quantity_plain(r['size'], 0.001)} BTC" in txt)
check("summary: notional, margin, fee, funds match engine", all(f"{v:,.2f} USDT" in txt for v in (r["notional"], r["initial_margin"], r["entry_fee"], r["funds_required"])))
check("summary: loss, gross and net profit match engine", f"-{r['actual_loss']:,.2f} USDT" in txt and f"+{r['net_profit']:,.2f} USDT" in txt and f"+{r['gross_profit']:,.2f} USDT" in txt)
check("summary: RR lines match engine", format_rr(r["net_rr"]) in txt and format_rr(r["gross_rr"]) in txt and format_rr(r["price_rr"]) in txt)
check("summary: per-target lines include requested and actual allocation", "requested 50%" in txt and "TP2: 83,000" in txt)
check("summary separates quantity, order value and margin fields", "order VALUE in USDT" in txt and "MARGIN or COST in USDT" in txt and "not an order field" in txt)
check("summary: liquidation flagged as simplified", "simplified estimate, not exact" in txt)
check("summary: notes and fee/slippage disclaimer present", "unverified placeholder" in txt and "Slippage and funding are not included" in txt)
rc = runm(BF, 10000, 1, 80000, 79000, [(82000, 100)], margin_mode="cross")
check("summary: cross margin shows note instead of a price", "not estimated" in trade_summary_text(rc, ctx) and "simplified estimate" not in trade_summary_text(rc, ctx))

# --- engine features kept but not exposed in the UI this update ---
check("slippage and funding still off by default", runm(BF, 10000, 1, 80000, 79000, [(82000, 100)])["slippage_in_loss"] == 0 and runm(BF, 10000, 1, 80000, 79000, [(82000, 100)])["funding_all_hit"] == 0)

print("TOTAL", n)