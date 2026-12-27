"""Sholdest Trend Perps: crypto perpetuals bot for predicted-perps-week-01.

Strategy (MPPM gamma=10: small gross, no leverage, variance is the enemy):
- Trend score per symbol from Hyperliquid 1h candles: 72h + 24h log returns,
  divided by realized hourly volatility. Long the strongest uptrends, short
  the strongest downtrends, only when |score| clears a threshold.
- Gross target 24% of equity, max 10% per symbol, top 3 symbols.
- Rebalance only when target drifts >2% of equity from current position,
  so fees (taker 0.045%) are not churned. Stop discipline: close a position
  whose unrealized loss exceeds 1.5% of its notional or whose trend flips.
Guards: perp symbols only (asset_class crypto, -PERP.HYPERLIQUID suffix,
must be in predicted.gg catalog), every order tagged mf1.<commit8>.<n>
with a persisted monotonic counter, max 4 orders per run.
Prices: Hyperliquid public info API (predicted.gg serves no quotes).
Env: CT_API_KEY, RACE_COMMIT8, STATE_FILE, DRY_RUN=1.
"""
from __future__ import annotations
import json, math, os, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE = os.environ.get("PREDICTED_API_URL", "https://predicted.gg").rstrip("/")
UA = {"User-Agent": "sholdest-trend-perps", "Accept": "application/json"}
SYMBOLS = ["BTC", "ETH", "SOL", "XRP", "NEAR", "HYPE", "ZEC"]
GROSS_FRAC = 0.24
MAX_SYMBOL_FRAC = 0.10
SCORE_MIN = 0.6
STOP_FRAC = 0.015
MAX_ORDERS = 4

def http(url, key=None, body=None):
    h = dict(UA)
    if key: h["Authorization"] = "Bearer " + key
    data = json.dumps(body).encode() if body is not None else None
    if data: h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h,
                                 method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def hl(body):
    return http("https://api.hyperliquid.xyz/info", body=body)

def trend(coin):
    now = int(time.time() * 1000)
    candles = hl({"type": "candleSnapshot", "req": {
        "coin": coin, "interval": "1h",
        "startTime": now - 8 * 24 * 3600 * 1000, "endTime": now}})
    closes = [float(c["c"]) for c in candles]
    if len(closes) < 80: return None
    rets = [math.log(closes[i] / closes[i-1]) for i in range(1, len(closes))]
    vol = math.sqrt(sum(r*r for r in rets[-72:]) / 72) or 1e-9
    r24 = math.log(closes[-1] / closes[-25])
    r72 = math.log(closes[-1] / closes[-73])
    score = (r72 + r24) / (vol * math.sqrt(72))
    return {"coin": coin, "price": closes[-1], "r24": r24, "r72": r72,
            "vol_h": vol, "score": score}

def main():
    key = os.environ["CT_API_KEY"]
    commit8 = os.environ["RACE_COMMIT8"].lower()
    assert len(commit8) == 8 and all(c in "0123456789abcdef" for c in commit8)
    state_path = os.environ.get("STATE_FILE", "state-perps.json")
    dry = os.environ.get("DRY_RUN") == "1"
    state = json.loads(Path(state_path).read_text()) if Path(state_path).exists() \
        else {"seq": 0, "orders": []}

    account = http(f"{BASE}/v1/account", key)
    equity = float(account["equity"])
    positions = http(f"{BASE}/v1/positions", key).get("items", [])
    held = {p["symbol"]: p for p in positions if float(p.get("qty") or 0) != 0}
    print(f"equity={equity:.2f} positions={len(held)}")

    inst = http(f"{BASE}/v1/instruments?asset_class=crypto&limit=500", key)["items"]
    catalog = {i["symbol"]: i for i in inst
               if i["tradable"] and i["symbol"].endswith("-PERP.HYPERLIQUID")}
    print("perp catalog", sorted(catalog))

    signals = [s for s in (trend(c) for c in SYMBOLS) if s]
    for s in sorted(signals, key=lambda x: -abs(x["score"])):
        print(f"{s['coin']} px={s['price']} r24={s['r24']*100:.2f}% "
              f"r72={s['r72']*100:.2f}% vol_h={s['vol_h']*100:.3f}% score={s['score']:.2f}")
    ranked = [s for s in signals if abs(s["score"]) >= SCORE_MIN]
    ranked.sort(key=lambda x: -abs(x["score"]))
    picks = ranked[:3]
    targets = {}
    if picks:
        wsum = sum(abs(s["score"]) for s in picks)
        for s in picks:
            frac = min(MAX_SYMBOL_FRAC, GROSS_FRAC * abs(s["score"]) / wsum)
            targets[f"{s['coin']}-PERP.HYPERLIQUID"] = (
                math.copysign(equity * frac, s["score"]), s)

    placed = 0
    def order(symbol, side, notional=None, qty=None, effect=None):
        nonlocal placed
        assert symbol in catalog, f"purity guard: {symbol} not a catalog perp"
        state["seq"] += 1
        cid = f"mf1.{commit8}.{state['seq']}"
        body = {"client_order_id": cid, "symbol": symbol, "asset_class": "crypto",
                "side": side, "type": "market", "time_in_force": "gtc"}
        if notional: body["notional"] = notional
        if qty: body["qty"] = qty
        if effect: body["position_effect"] = effect
        print("ORDER", json.dumps(body))
        if dry:
            state["orders"].append({"cid": cid, "dry": True, **body}); placed += 1; return
        resp = http(f"{BASE}/v1/orders", key, body)
        rec = {"cid": cid, "order_id": (resp.get("receipt") or {}).get("order_id"),
               "status": (resp.get("order") or {}).get("status"), **body,
               "at": datetime.now(timezone.utc).isoformat()}
        state["orders"].append(rec); placed += 1
        print("ACCEPTED", rec["order_id"], rec["status"])

    # Stops and flips first.
    for sym, p in list(held.items()):
        qty = float(p["qty"]); mv = float(p.get("market_value") or 0)
        upnl = float(p.get("unrealized_pnl") or p.get("unrealised_pnl") or 0)
        target = targets.get(sym, (0.0, None))[0]
        flip = target == 0 or (target > 0) != (qty > 0)
        stop = mv != 0 and upnl < -STOP_FRAC * abs(mv)
        if (flip or stop) and placed < MAX_ORDERS:
            print(f"CLOSE {sym} qty={qty} upnl={upnl:.2f} flip={flip} stop={stop}")
            order(sym, "sell" if qty > 0 else "buy", qty=str(abs(qty)), effect="close")
            held.pop(sym)

    # Open / top up toward targets.
    for sym, (target_notional, s) in targets.items():
        if placed >= MAX_ORDERS: break
        cur = float(held.get(sym, {}).get("market_value") or 0)
        delta = target_notional - cur
        if abs(delta) < equity * 0.02: continue
        side = "buy" if delta > 0 else "sell"
        print(f"TARGET {sym} target={target_notional:.0f} cur={cur:.0f} delta={delta:.0f}")
        order(sym, side, notional=f"{abs(delta):.2f}", effect="open")

    Path(state_path).write_text(json.dumps(state, indent=2))
    print(f"done placed={placed} seq={state['seq']}")

if __name__ == "__main__":
    main()
