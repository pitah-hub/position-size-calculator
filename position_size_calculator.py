"""Position size engine. Pure functions, no UI.

ASSUMPTIONS TO VERIFY (marked in MARKETS below):
  - Gold: 1 lot = 100 oz (check your broker's contract specification).
  - Crypto: default step and minimum size are 0.001 coins. Both are editable in the app,
    set them from your exchange for the exact symbol.
  - Crypto P&L is linear (USDT/USDC margined). Inverse and coin-margined contracts are NOT modelled.
  - Crypto fees are examples. Replace with your exchange's fees.
  - Maintenance margin 0.5% is an assumption.
Spread, funding and slippage are not modelled.
"""
import math

MAINTENANCE_MARGIN_RATE = 0.005

_NO_FEES = {"entry_pct": 0.0, "tp_pct": 0.0, "stop_pct": 0.0, "per_lot": 0.0}

MARKETS = {
    "1": {"name": "Forex, USD is the quote currency: EURUSD, GBPUSD, AUDUSD, NZDUSD. 1 lot = 100,000 units.",
          "unit": "lots", "leveraged": True, "quote": "usd",
          "contract": 100_000, "step": 0.01, "min_size": 0.01, "fees": dict(_NO_FEES)},
    "2": {"name": "Forex, USD is the base currency: USDJPY, USDCAD, USDCHF. 1 lot = 100,000 USD.",
          "unit": "lots", "leveraged": True, "quote": "base_usd",
          "contract": 100_000, "step": 0.01, "min_size": 0.01, "fees": dict(_NO_FEES)},
    "3": {"name": "Cross pairs, quote converts by multiplying: EURGBP, AUDNZD. 1 lot = 100,000 units.",
          "unit": "lots", "leveraged": True, "quote": "cross_direct",
          "contract": 100_000, "step": 0.01, "min_size": 0.01, "fees": dict(_NO_FEES)},
    "4": {"name": "Cross pairs, quote converts by dividing: EURJPY, GBPCAD. 1 lot = 100,000 units.",
          "unit": "lots", "leveraged": True, "quote": "cross_inverse",
          "contract": 100_000, "step": 0.01, "min_size": 0.01, "fees": dict(_NO_FEES)},
    "5": {"name": "Gold XAUUSD. 1 lot = 100 oz (verify with your broker).",
          "unit": "lots", "leveraged": True, "quote": "usd",
          "contract": 100, "step": 0.01, "min_size": 0.01, "fees": dict(_NO_FEES)},
    "6": {"name": "Crypto, linear USDT/USDC contracts only (not inverse or coin-margined). "
                  "Set the quantity step for your symbol under Fees and order settings.",
          "unit": "coins", "leveraged": True, "quote": "usd",
          "contract": 1, "step": 0.001, "min_size": 0.001,
          "fees": {"entry_pct": 0.06, "tp_pct": 0.02, "stop_pct": 0.06, "per_lot": 0.0}},
    "7": {"name": "Stocks, sized in whole shares. No leverage.",
          "unit": "shares", "leveraged": False, "quote": "usd",
          "contract": 1, "step": 1, "min_size": 1, "fees": dict(_NO_FEES)},
}


# ----------------------------- formatting -----------------------------
def decimals_of(text):
    """Number of decimals typed in a price string. '1.1500' -> 4, '4000' -> 0."""
    text = str(text).strip().replace(",", "")
    if "." not in text:
        return 0
    return len(text.split(".")[1])


def fmt_price(price, dp):
    return f"{price:,.{dp}f}"


# ----------------------------- money maths -----------------------------
def _factor(m, price, conv):
    """Converts a price difference in the quote currency to USD."""
    q = m["quote"]
    if q == "base_usd":
        return 1.0 / price
    if q == "cross_direct":
        return conv
    if q == "cross_inverse":
        return 1.0 / conv
    return 1.0


def _notional(m, size, price, conv):
    """Trade value in USD."""
    units = size * m["contract"]
    q = m["quote"]
    if q == "base_usd":
        return units
    if q == "cross_direct":
        return units * price * conv
    if q == "cross_inverse":
        return units * price / conv
    return units * price


def _pnl(m, size, entry, exit_price, sign, conv):
    """Gross profit in USD (negative = loss)."""
    units = size * m["contract"]
    return units * (exit_price - entry) * sign * _factor(m, exit_price, conv)


def _fee_entry(m, f, size, price, conv):
    return f["entry_pct"] / 100.0 * _notional(m, size, price, conv) + f["per_lot"] * size


def _fee_exit(m, f, size, price, conv, key):
    return f[key] / 100.0 * _notional(m, size, price, conv) + f["per_lot"] * size


def _dp(step):
    s = f"{step:.10f}".rstrip("0")
    return len(s.split(".")[1]) if "." in s else 0


def _floor_step(x, step):
    return round(math.floor(x / step + 1e-9) * step, _dp(step))


class SplitError(ValueError):
    """Position is too small to split across the requested number of targets."""


# ------------------------------ main entry ------------------------------
def calculate(market, balance, risk_pct, entry, stop, targets, conv_rate, leverage,
              max_risk=None, daily_limit=None, loss_today=0.0, move_be=True,
              mmr=MAINTENANCE_MARGIN_RATE):
    m = market
    f = m["fees"]

    if balance is None or balance <= 0:
        raise ValueError("Account balance must be above 0.")
    if entry <= 0 or stop <= 0:
        raise ValueError("Prices must be above 0.")
    if entry == stop:
        raise ValueError("Entry and stop loss cannot be the same price.")
    if not 1 <= len(targets) <= 3:
        raise ValueError("Use 1 to 3 take profits.")
    if m["quote"] in ("cross_direct", "cross_inverse") and not conv_rate:
        raise ValueError("A conversion rate is needed for this pair.")
    if leverage < 1:
        raise ValueError("Leverage must be at least 1.")
    conv = conv_rate or 1.0
    step = float(m["step"])
    min_size = float(m["min_size"])
    if step <= 0:
        raise ValueError("Quantity step must be above 0.")
    if min_size < step - 1e-12:
        raise ValueError("Minimum order size cannot be smaller than the quantity step.")
    min_units = max(1, math.ceil(min_size / step - 1e-9))

    long_trade = stop < entry
    sign = 1 if long_trade else -1
    risk_distance = abs(entry - stop)
    if m.get("spot") and not long_trade:
        raise ValueError("Spot cannot be shorted. Choose Perpetual for short trades.")

    pcts = [p for _, p in targets]
    if any(p <= 0 for p in pcts):
        raise ValueError("Every target needs a share above 0%.")
    if abs(sum(pcts) - 100.0) > 0.01:
        raise ValueError("Target allocations must add up to 100%.")
    prev = entry
    for i, (price, _) in enumerate(targets, 1):
        if (price - entry) * sign <= 0:
            raise ValueError(f"TP{i} must be {'above' if long_trade else 'below'} entry for a "
                             f"{'long' if long_trade else 'short'}.")
        if i > 1 and (price - prev) * sign <= 0:
            raise ValueError(f"TP{i} must be farther from entry than TP{i - 1}.")
        prev = price

    # ---- risk budget ----
    planned = balance * risk_pct / 100.0
    dollar_risk = planned
    capped_by = []
    if max_risk is not None and max_risk < dollar_risk:
        dollar_risk = max_risk
        capped_by.append("max loss per trade")
    if daily_limit is not None:
        room = max(0.0, daily_limit - loss_today)
        if room < dollar_risk:
            dollar_risk = room
            capped_by.append("remaining daily limit" if room > 0 else "daily limit already reached")

    # ---- size from stop distance, fees included, rounded DOWN ----
    gross_one = -_pnl(m, 1, entry, stop, sign, conv)
    loss_one = (gross_one + _fee_entry(m, f, 1, entry, conv)
                + _fee_exit(m, f, 1, stop, conv, "stop_pct"))
    size_exact = dollar_risk / loss_one if loss_one > 0 else 0.0
    size = _floor_step(size_exact, step)
    if size < min_units * step - 1e-12:
        size = 0.0
    actual_loss = size * loss_one

    # ---- split across targets ----
    n_targets = len(pcts)
    if size <= 0:
        sizes = [0.0] * n_targets
    else:
        total_units = int(round(size / step))
        if total_units < n_targets * min_units:
            fit = max(1, total_units // min_units)
            raise SplitError(
                f"Position is {size:g} {m['unit']}, too small to split into {n_targets} targets "
                f"(minimum order {min_units * step:g}). Use {fit} target{'s' if fit > 1 else ''} "
                "or a bigger position.")
        units = [max(min_units, int(math.floor(total_units * p / 100.0 + 1e-9)))
                 for p in pcts[:-1]]
        last = total_units - sum(units)
        while last < min_units:
            j = max(range(len(units)), key=lambda k: units[k])
            units[j] -= 1
            last += 1
        units.append(last)
        sizes = [round(u * step, _dp(step)) for u in units]

    stages = []
    for (price, pct), s in zip(targets, sizes):
        gross = _pnl(m, s, entry, price, sign, conv)
        net = gross - _fee_entry(m, f, s, entry, conv) - _fee_exit(m, f, s, price, conv, "tp_pct")
        stages.append({"price": price, "pct": pct, "size": s,
                       "r": abs(price - entry) / risk_distance, "profit": net})

    # ---- scenarios ----
    def outcome(hits):
        total = sum(st["profit"] for st in stages[:hits])
        rem = round(sum(st["size"] for st in stages[hits:]), 10)
        if rem > 0:
            stop_at = entry if (move_be and hits >= 1) else stop
            total += _pnl(m, rem, entry, stop_at, sign, conv)
            total -= _fee_entry(m, f, rem, entry, conv)
            total -= _fee_exit(m, f, rem, stop_at, conv, "stop_pct")
        return total

    n = len(stages)
    scenarios = [("Stop loss hit", outcome(0))]
    for k in range(1, n):
        tail = "back to entry" if move_be else "stop loss"
        scenarios.append((f"TP{k} hit, then {tail}", outcome(k)))
    scenarios.append(("All targets hit" if n > 1 else "Target hit", outcome(n)))

    all_hit = outcome(n)
    blended_rr = all_hit / actual_loss if actual_loss > 0 else 0.0
    fees_all_hit = (_fee_entry(m, f, size, entry, conv)
                    + sum(_fee_exit(m, f, st["size"], st["price"], conv, "tp_pct") for st in stages))
    breakeven = None
    if actual_loss > 0 and all_hit > 0:
        breakeven = actual_loss / (all_hit + actual_loss) * 100.0

    # ---- margin and liquidation estimate ----
    notional = _notional(m, size, entry, conv)
    margin = notional / leverage
    liquidation = None
    liq_before_stop = False
    if m["leveraged"] and leverage > 1:
        buffer = max(1.0 / leverage - mmr, 0.0)
        liquidation = max(entry * (1 - sign * buffer), 0.0)
        liq_before_stop = liquidation >= stop if long_trade else liquidation <= stop

    stopouts = 0
    if daily_limit is not None and actual_loss > 0:
        stopouts = int(math.floor(max(0.0, daily_limit - loss_today) / actual_loss + 1e-9))

    return {
        "direction": "LONG" if long_trade else "SHORT",
        "size": size, "size_exact": size_exact,
        "planned_risk": planned, "dollar_risk": dollar_risk, "capped_by": capped_by,
        "actual_loss": actual_loss, "notional": notional, "margin": margin,
        "liquidation": liquidation, "liq_before_stop": liq_before_stop,
        "stages": stages, "scenarios": scenarios, "blended_rr": blended_rr,
        "fees_all_hit": fees_all_hit, "breakeven": breakeven,
        "stopouts_to_limit": stopouts, "move_sl_to_be": bool(move_be and n > 1),
    }