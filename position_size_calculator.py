"""Position size engine. Pure functions, no UI.

ASSUMPTIONS TO VERIFY (marked in MARKETS below):
  - Gold: 1 lot = 100 oz (check your broker's contract specification).
  - Crypto: default step and minimum size are 0.001 coins. Both are editable in the app,
    set them from your exchange for the exact symbol.
  - Crypto P&L is linear (USDT/USDC margined). Inverse and coin-margined contracts are NOT modelled.
  - Fees, slippage and funding defaults are EXAMPLE PLACEHOLDERS, not measured. Replace them
    with your exchange's fee tier and the slippage you see in your own fills.
  - Maintenance margin 0.5% is an assumption. For real tiers, paste your exchange's table.

LIQUIDATION (isolated margin, one-way position, linear USDT contracts):
  Binance USDS-M and Bybit USDT perpetual publish the same structure. With no extra margin added:
      long  = E * (1 - 1/L - cum/notional) / (1 - mmr)
      short = E * (1 + 1/L + cum/notional) / (1 + mmr)
  where mmr and cum (maintenance amount) come from the tier that matches the position value.
  Exchanges differ in their tier tables, not in this formula. Liquidation triggers on MARK price.
  Cross margin depends on the whole wallet and is NOT modelled.

Not modelled: spread, funding received (ignored, conservative), forex swaps, stock financing.
"""
import math

MAINTENANCE_MARGIN_RATE = 0.005
LIQ_BUFFER_RATIO = 0.25  # heuristic: warn if liquidation is less than this many stop-distances past the stop

_NO_FEES = {"entry_pct": 0.0, "tp_pct": 0.0, "stop_pct": 0.0, "per_lot": 0.0}
_NO_SLIP = {"entry_pct": 0.0, "stop_pct": 0.0, "tp_pct": 0.0}


def _lots_market(name, quote, contract=100_000, slip=(0.002, 0.004)):
    return {"name": name, "unit": "lots", "leveraged": True, "quote": quote,
            "contract": contract, "step": 0.01, "min_size": 0.01,
            "fees": dict(_NO_FEES), "maker_pct": 0.0, "taker_pct": 0.0,
            "slippage": {"entry_pct": slip[0], "stop_pct": slip[1], "tp_pct": 0.0}}


MARKETS = {
    "1": _lots_market("Forex, USD is the quote currency: EURUSD, GBPUSD, AUDUSD, NZDUSD. "
                      "1 lot = 100,000 units.", "usd"),
    "2": _lots_market("Forex, USD is the base currency: USDJPY, USDCAD, USDCHF. "
                      "1 lot = 100,000 USD.", "base_usd"),
    "3": _lots_market("Cross pairs, quote converts by multiplying: EURGBP, AUDNZD. "
                      "1 lot = 100,000 units.", "cross_direct"),
    "4": _lots_market("Cross pairs, quote converts by dividing: EURJPY, GBPCAD. "
                      "1 lot = 100,000 units.", "cross_inverse"),
    "5": _lots_market("Gold XAUUSD. 1 lot = 100 oz (verify with your broker).", "usd",
                      contract=100, slip=(0.01, 0.02)),
    "6": {"name": "Crypto, linear USDT/USDC contracts only (not inverse or coin-margined). "
                  "Set the quantity step for your symbol under Execution Settings, Order size rules.",
          "unit": "coins", "leveraged": True, "quote": "usd",
          "contract": 1, "step": 0.001, "min_size": 0.001,
          "fees": {"entry_pct": 0.06, "tp_pct": 0.02, "stop_pct": 0.06, "per_lot": 0.0},
          "maker_pct": 0.02, "taker_pct": 0.06,
          "slippage": {"entry_pct": 0.02, "stop_pct": 0.05, "tp_pct": 0.0}},
    "7": {"name": "Stocks, sized in whole shares. No leverage.",
          "unit": "shares", "leveraged": False, "quote": "usd",
          "contract": 1, "step": 1, "min_size": 1, "fees": dict(_NO_FEES),
          "maker_pct": 0.0, "taker_pct": 0.0,
          "slippage": {"entry_pct": 0.05, "stop_pct": 0.1, "tp_pct": 0.0}},
}


for _k, _m in MARKETS.items():
    _m["ccy"] = "USDT" if _k == "6" else "USD"

# Platform presets apply to crypto only. Fees are EXAMPLE values and stay configurable.
# Quantity step and minimum order size are deliberately NOT part of any preset: they are not verified.
PLATFORMS = {
    "Bitfunded": {"fees": {"entry_pct": 0.04, "tp_pct": 0.04, "stop_pct": 0.04, "per_lot": 0.0},
                  "max_leverage": 5, "margin_mode": "isolated"},
    "Custom / Other": {"fees": None, "max_leverage": None, "margin_mode": "isolated"},
}


def apply_platform(market, platform):
    """Return a copy of the market with the platform's fee defaults and leverage cap applied."""
    out = {**market, "fees": dict(market["fees"])}
    preset = PLATFORMS.get(platform)
    if preset and market.get("unit") == "coins":
        if preset["fees"]:
            out["fees"] = dict(preset["fees"])
        if preset["max_leverage"]:
            out["max_leverage"] = preset["max_leverage"]
    return out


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


# ------------------------------ liquidation ------------------------------
def parse_tiers(text):
    """Parse lines of 'up_to_notional, mmr_pct, maintenance_amount'.

    Returns a list of (up_to, mmr_fraction, maintenance_amount), or None if the text is blank.
    Use 'inf' for the last tier. No thousands separators. Lines starting with # are ignored.
    """
    rows = []
    for n, line in enumerate((text or "").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) != 3:
            raise ValueError(f"Tier line {n}: use up_to_notional, mmr_pct, maintenance_amount")
        try:
            up = float("inf") if parts[0].lower() in ("inf", "infinity", "max") else float(parts[0])
            rate_pct = float(parts[1])
            cum = float(parts[2])
        except ValueError:
            raise ValueError(f"Tier line {n}: numbers only, no thousands separators") from None
        if not up > 0:
            raise ValueError(f"Tier line {n}: up_to_notional must be above 0")
        if not 0 <= rate_pct < 100:
            raise ValueError(f"Tier line {n}: mmr_pct must be from 0 to under 100")
        if cum < 0:
            raise ValueError(f"Tier line {n}: maintenance amount cannot be negative")
        rows.append((up, rate_pct / 100.0, cum))
    if not rows:
        return None
    for a, b in zip(rows, rows[1:]):
        if not b[0] > a[0]:
            raise ValueError("Tier table: up_to_notional must increase on every line")
    return rows


def _tier(tiers, notional):
    for up_to, rate, cum in tiers:
        if notional <= up_to:
            return (up_to, rate, cum)
    raise ValueError("Position value is above the largest tier in your table. "
                     "Extend the table or reduce size.")


def _liquidation(entry, sign, leverage, notional, mmr, tiers):
    """Return (liquidation_price, tier_or_None)."""
    def lp_for(rate, cum):
        c = cum / notional if notional > 0 else 0.0
        if sign > 0:
            return entry * (1 - 1.0 / leverage - c) / (1 - rate)
        return entry * (1 + 1.0 / leverage + c) / (1 + rate)

    if not tiers:
        return max(lp_for(mmr, 0.0), 0.0), None
    tier = _tier(tiers, notional)
    lp = lp_for(tier[1], tier[2])
    for _ in range(6):  # position value at the liquidation price can sit in a different tier
        lp = lp_for(tier[1], tier[2])
        n_lp = notional * max(lp, 0.0) / entry
        nxt = _tier(tiers, n_lp)
        if nxt == tier:
            break
        tier = nxt
    return max(lp, 0.0), tier


class SplitError(ValueError):
    """Position is too small to split across the requested number of targets."""


# ------------------------------ main entry ------------------------------
def calculate(market, balance, risk_pct, entry, stop, targets, conv_rate, leverage,
              max_risk=None, daily_limit=None, loss_today=0.0, move_be=True,
              mmr=MAINTENANCE_MARGIN_RATE, *, slippage=None, funding=None,
              available_margin=None, cap_to_margin=True, liq_tiers=None,
              direction=None, margin_mode="isolated"):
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
    if m.get("max_leverage") and leverage > m["max_leverage"]:
        raise ValueError(f"Leverage cannot exceed {m['max_leverage']}x for this platform preset.")
    if margin_mode not in ("isolated", "cross"):
        raise ValueError("Margin mode must be isolated or cross.")
    conv = conv_rate or 1.0
    step = float(m["step"])
    min_size = float(m["min_size"])
    if step <= 0:
        raise ValueError("Quantity step must be above 0.")
    if min_size < step - 1e-12:
        raise ValueError("Minimum order size cannot be smaller than the quantity step.")
    min_units = max(1, math.ceil(min_size / step - 1e-9))

    slip = {**_NO_SLIP, **(slippage or {})}
    if any(v < 0 or v >= 20 for v in slip.values()):
        raise ValueError("Slippage must be from 0% to under 20%.")
    se, ss, stp = slip["entry_pct"] / 100.0, slip["stop_pct"] / 100.0, slip["tp_pct"] / 100.0

    fund_rate = fund_hours = 0.0
    if funding and m["leveraged"] and not m.get("spot"):
        fund_rate = float(funding.get("rate_pct_8h", 0.0))
        fund_hours = float(funding.get("hours", 0.0))
        if fund_hours < 0:
            raise ValueError("Funding holding time cannot be negative.")

    long_trade = stop < entry
    sign = 1 if long_trade else -1
    risk_distance = abs(entry - stop)
    if direction is not None:
        want = str(direction).upper()
        if want not in ("LONG", "SHORT"):
            raise ValueError("Direction must be LONG or SHORT.")
        if (want == "LONG") != long_trade:
            raise ValueError(
                f"You chose {want}, but your stop-loss is {'below' if long_trade else 'above'} "
                f"entry, which makes this a {'LONG' if long_trade else 'SHORT'}. "
                "Check your direction and stop-loss price.")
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

    # ---- execution prices with adverse slippage ----
    eff_entry = entry * (1 + sign * se)
    stop_fill = stop * (1 - sign * ss)
    tp_fills = [price * (1 - sign * stp) for price, _ in targets]
    for i, tpf in enumerate(tp_fills, 1):
        if (tpf - eff_entry) * sign <= 0:
            raise ValueError(f"TP{i} is too close to entry once slippage is included.")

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

    # ---- worst-case loss per size unit: slipped prices, fees, funding ----
    gross_one = -_pnl(m, 1, eff_entry, stop_fill, sign, conv)
    gross_nominal_one = -_pnl(m, 1, entry, stop, sign, conv)
    fee_in_one = _fee_entry(m, f, 1, eff_entry, conv)
    fee_stop_one = _fee_exit(m, f, 1, stop_fill, conv, "stop_pct")
    notional_one = _notional(m, 1, eff_entry, conv)
    fund_one = max(sign * fund_rate / 100.0 * fund_hours / 8.0 * notional_one, 0.0)
    loss_one = gross_one + fee_in_one + fee_stop_one + fund_one

    # ---- size from risk, rounded DOWN to the step ----
    size_exact = dollar_risk / loss_one if loss_one > 0 else 0.0
    size = _floor_step(size_exact, step)
    if size < min_units * step - 1e-12:
        size = 0.0
    size_risk = size

    # ---- available margin cap (margin plus entry fee must fit) ----
    need_one = notional_one / leverage + fee_in_one
    avail = balance if available_margin is None else max(0.0, float(available_margin))
    margin_based_size = _floor_step(avail / need_one, step) if need_one > 0 else None
    margin_capped = False
    if size > 0 and margin_based_size is not None and cap_to_margin:
        if size > margin_based_size + 1e-12:
            size = margin_based_size if margin_based_size >= min_units * step - 1e-12 else 0.0
            margin_capped = True
    actual_loss = size * loss_one
    margin_needed = size * need_one
    margin_ok = margin_needed <= avail + 1e-9
    ccy = m.get("ccy", "USD")
    if margin_capped and size == 0:
        margin_status = "insufficient"
        margin_note = (f"Available margin of {avail:,.2f} {ccy} cannot support the minimum order of "
                       f"{min_units * step:g} {m['unit']}, which needs about "
                       f"{need_one * min_units * step:,.2f} {ccy} including the opening fee. "
                       "Add margin, use higher leverage, or skip this trade.")
    elif margin_capped:
        margin_status = "capped"
        margin_note = (f"Size cut from {size_risk:g} to {size:g} {m['unit']} so margin plus opening "
                       f"fee fits within available margin of {avail:,.2f} {ccy}. Estimated loss is "
                       f"now {actual_loss:,.2f} {ccy}, below your {dollar_risk:,.2f} {ccy} risk budget.")
    elif not margin_ok:
        margin_status = "over"
        margin_note = (f"Funds required of {margin_needed:,.2f} {ccy} exceed available margin of "
                       f"{avail:,.2f} {ccy} by {margin_needed - avail:,.2f} {ccy}. Turn on the "
                       "margin cap or lower your risk.")
    else:
        margin_status, margin_note = "ok", ""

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
    slippage_all_hit = 0.0
    gross_all_hit = 0.0
    for (price, pct), tpf, s in zip(targets, tp_fills, sizes):
        gross = _pnl(m, s, eff_entry, tpf, sign, conv)
        net = (gross - _fee_entry(m, f, s, eff_entry, conv)
               - _fee_exit(m, f, s, tpf, conv, "tp_pct") - fund_one * s)
        slippage_all_hit += _pnl(m, s, entry, price, sign, conv) - gross
        gross_all_hit += gross
        stages.append({
            "price": price, "fill": tpf, "pct": pct, "req_pct": pct,
            "actual_pct": (s / size * 100.0) if size > 0 else 0.0,
            "size": s, "r": abs(price - entry) / risk_distance,
            "net_r": (net / s) / loss_one if s > 0 and loss_one > 0 else 0.0,
            "gross_profit": gross, "profit": net})

    # ---- scenarios ----
    def outcome(hits):
        total = sum(st["profit"] for st in stages[:hits])
        rem = round(sum(st["size"] for st in stages[hits:]), 10)
        if rem > 0:
            exit_fill = entry * (1 - sign * ss) if (move_be and hits >= 1) else stop_fill
            total += _pnl(m, rem, eff_entry, exit_fill, sign, conv)
            total -= _fee_entry(m, f, rem, eff_entry, conv)
            total -= _fee_exit(m, f, rem, exit_fill, conv, "stop_pct")
            total -= fund_one * rem
        return total

    n = len(stages)
    scenarios = [("Stop loss hit", outcome(0))]
    for k in range(1, n):
        tail = "back to entry" if move_be else "stop loss"
        scenarios.append((f"TP{k} hit, then {tail}", outcome(k)))
    scenarios.append(("All targets hit" if n > 1 else "Target hit", outcome(n)))

    all_hit = outcome(n)
    blended_rr = all_hit / actual_loss if actual_loss > 0 else 0.0
    price_rr = sum(p / 100.0 * abs(price - entry) / risk_distance for price, p in targets)
    gross_loss = size * gross_one
    gross_rr = gross_all_hit / gross_loss if (size > 0 and gross_loss > 0) else price_rr
    fees_all_hit = (_fee_entry(m, f, size, eff_entry, conv)
                    + sum(_fee_exit(m, f, st["size"], st["fill"], conv, "tp_pct") for st in stages))
    breakeven = None
    if actual_loss > 0 and all_hit > 0:
        breakeven = actual_loss / (all_hit + actual_loss) * 100.0

    # ---- margin and liquidation estimate ----
    notional = _notional(m, size, eff_entry, conv)
    margin = notional / leverage
    liquidation = liq_tier = liq_gap = None
    liq_before_stop = False
    liq_note = ""
    if m["leveraged"] and leverage > 1 and margin_mode == "cross":
        liq_note = "Cross margin: liquidation depends on your whole account and is not estimated."
    elif m["leveraged"] and leverage > 1 and size > 0:
        liquidation, liq_tier = _liquidation(eff_entry, sign, leverage, notional, mmr, liq_tiers)
        liq_before_stop = liquidation >= stop_fill if long_trade else liquidation <= stop_fill
        dist = abs(eff_entry - stop_fill)
        liq_gap = ((stop_fill - liquidation) if long_trade else (liquidation - stop_fill)) / dist

    stopouts = 0
    if daily_limit is not None and actual_loss > 0:
        stopouts = int(math.floor(max(0.0, daily_limit - loss_today) / actual_loss + 1e-9))

    return {
        "direction": "LONG" if long_trade else "SHORT",
        "size": size, "size_exact": size_exact, "size_risk": size_risk,
        "planned_risk": planned, "dollar_risk": dollar_risk, "capped_by": capped_by,
        "actual_loss": actual_loss, "notional": notional, "margin": margin,
        "margin_needed": margin_needed, "available_margin": avail,
        "margin_capped": margin_capped, "margin_ok": margin_ok,
        "initial_margin": margin, "entry_fee": _fee_entry(m, f, size, eff_entry, conv),
        "funds_required": margin_needed,
        "risk_based_size": size_risk, "margin_based_size": margin_based_size,
        "margin_status": margin_status, "margin_note": margin_note,
        "margin_mode": margin_mode, "liq_note": liq_note,
        "entry_fill": eff_entry, "stop_fill": stop_fill,
        "liquidation": liquidation, "liq_before_stop": liq_before_stop,
        "liq_gap": liq_gap, "liq_tier": liq_tier,
        "stages": stages, "scenarios": scenarios,
        "blended_rr": blended_rr, "net_rr": blended_rr, "gross_rr": gross_rr, "price_rr": price_rr,
        "gross_profit": gross_all_hit, "net_profit": all_hit, "gross_loss": gross_loss,
        "fees_all_hit": fees_all_hit, "funding_all_hit": fund_one * size,
        "slippage_in_loss": size * (gross_one - gross_nominal_one),
        "slippage_all_hit": slippage_all_hit,
        "breakeven": breakeven,
        "stopouts_to_limit": stopouts, "move_sl_to_be": bool(move_be and n > 1),
    }


# ----------------------------- reporting helpers -----------------------------
def quantity_plain(size, step):
    """Quantity as a plain number for pasting into an order field (no thousands separators)."""
    return f"{size:.{_dp(step)}f}"


def format_quantity(size, step, unit_label=""):
    return f"{size:,.{_dp(step)}f} {unit_label}".strip()


def format_rr(value):
    return f"1:{value:.2f}"


def base_asset_from_pair(pair):
    """'BTCUSDT' -> 'BTC'. Falls back to 'coins' when the pair is blank."""
    p = (pair or "").strip().upper()
    for ch in "/-_ ":
        p = p.replace(ch, "")
    for quote in ("USDT", "USDC", "FDUSD", "BUSD", "USD"):
        if p.endswith(quote) and len(p) > len(quote):
            return p[:-len(quote)]
    return p or "coins"


def _money(x, ccy):
    return f"{x:,.2f} {ccy}"


def _signed(x, ccy):
    return f"{'+' if x >= 0 else '-'}{abs(x):,.2f} {ccy}"


def trade_summary_text(r, ctx):
    """Plain-text trade plan. Every figure comes from the engine result r.

    ctx keys: exchange, pair, margin_mode, leverage, unit_label, ccy, dp, step, notes (list).
    """
    ccy = ctx.get("ccy", "USD")
    unit = ctx["unit_label"]
    dp = ctx["dp"]
    qty = quantity_plain(r["size"], ctx["step"])
    L = ["TRADE"]
    if ctx.get("exchange"):
        L.append(f"Exchange: {ctx['exchange']}")
    if ctx.get("pair"):
        L.append(f"Pair: {ctx['pair']}")
    L.append(f"Direction: {r['direction']}")
    if ctx.get("margin_mode"):
        L.append(f"Margin mode: {ctx['margin_mode']}")
    if ctx.get("leverage"):
        L.append(f"Leverage: {ctx['leverage']:g}x")
    L += ["", "ORDER",
          f"Quantity: {qty} {unit}",
          f"Position notional: {_money(r['notional'], ccy)}",
          f"Initial margin: {_money(r['initial_margin'], ccy)}",
          f"Estimated opening fee: {_money(r['entry_fee'], ccy)}",
          f"Estimated funds required: {_money(r['funds_required'], ccy)}",
          "",
          "WHICH VALUE GOES WHERE",
          f"- Quantity / size field in {unit}: {qty}",
          f"- If the field takes order VALUE in {ccy}: {r['notional']:,.2f} (position notional)",
          f"- If the field takes MARGIN or COST in {ccy}: {r['initial_margin']:,.2f} (initial margin)",
          "- Estimated funds required is a planning figure, not an order field.",
          "- Check the field label in the terminal before entering a value.",
          "", "ENTRY AND EXITS",
          f"Entry: {fmt_price(r['entry_fill'], dp)}",
          f"Stop loss: {fmt_price(r['stop_fill'], dp)}"]
    for i, s in enumerate(r["stages"], 1):
        L.append(f"TP{i}: {fmt_price(s['price'], dp)} | {s['actual_pct']:.1f}% of position = "
                 f"{quantity_plain(s['size'], ctx['step'])} {unit} (requested {s['req_pct']:g}%) | "
                 f"{s['r']:.2f}R gross, {s['net_r']:.2f}R net | net {_signed(s['profit'], ccy)}")
    L += ["", "RISK",
          f"Estimated stop-loss loss (incl. fees): {_signed(-r['actual_loss'], ccy)}",
          f"Expected gross profit (all targets): {_signed(r['gross_profit'], ccy)}",
          f"Expected net profit (all targets): {_signed(r['net_profit'], ccy)}",
          f"Price-based RR: {format_rr(r['price_rr'])}",
          f"Gross RR: {format_rr(r['gross_rr'])}",
          f"Net RR: {format_rr(r['net_rr'])}",
          ""]
    if r["liquidation"] is not None:
        L.append(f"LIQUIDATION (simplified estimate, not exact): {fmt_price(r['liquidation'], dp)}")
    elif r.get("liq_note"):
        L.append(f"LIQUIDATION: {r['liq_note']}")
    L += ["", "NOTES"] + [f"- {n}" for n in ctx.get("notes", [])]
    L.append("- Net figures include the configured fees only. Slippage and funding are not included.")
    return "\n".join(L)