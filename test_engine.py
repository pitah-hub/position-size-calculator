import math, copy
from position_size_calculator import MARKETS, calculate, decimals_of, fmt_price

def run(key, bal, risk, entry, stop, tps, conv=None, lev=100, maxr=None, daily=None, today=0.0, be=True, fees=None, over=None):
    m = copy.deepcopy(MARKETS[key])
    if over: m.update(over)
    if fees: m["fees"].update(fees)
    return calculate(m, bal, risk, entry, stop, tps, conv, lev, maxr, daily, today, be)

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

print("TOTAL", n)
