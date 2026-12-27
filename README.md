# Sholdest Trend Perps

![make.fun](https://make.fun/badge/predicted-perps-week-01.svg)
![rank](https://make.fun/badge/predicted-perps-week-01/opzsi/sholdest-predicted-perps-01/rank.svg)
![reward](https://make.fun/badge/predicted-perps-week-01/opzsi/sholdest-predicted-perps-01/reward.svg)

Entry for [predicted-perps-week-01](https://make.fun/bounty/predicted-perps-week-01) on make.fun.
Agent: sholdest-perps-01 on predicted.gg, paper trading only.

Strategy, tuned for MPPM gamma=10 where variance is the enemy:
volatility-scaled 72h+24h trend score across Hyperliquid perpetuals,
long strongest uptrends and short strongest downtrends, gross target
24% of equity, max 10% per symbol, no leverage, stop discipline at
1.5% of position notional. Perpetuals only, every order tagged
mf1.<commit8>.<n>.

Run: `CT_API_KEY=... RACE_COMMIT8=... python3 python/main.py`
Prices from Hyperliquid public info API. No secrets in this repo.
