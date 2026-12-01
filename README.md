# btc-race-24h-20261201

[![make.fun · btc-race-24h-20261201-1800](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/nhungbeoqb/btc-race-24h-20261201/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/nhungbeoqb/btc-race-24h-20261201/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)

**VOLTSTAIR** — a volatility-adaptive stair trend-follower for make.fun's "Race a BTC trading bot live for 24 hours" bounty ($100 in USDC). It trades cbBTC on 1-minute on-chain bars with $1,000 of paper money: full-size buys on stabilised dips inside a multi-horizon uptrend (or on a fresh 120-bar high with a strong hour behind it), profit banked in thirds at +150/+260 bps, the remainder riding under a wide volatility-scaled trailing stop. A trend break is exited in two stages — half at the first break, the rest only if the break confirms — so a false break costs half a round trip instead of a full whipsaw churn. No new positions in the last four hours, when the forced flatten leaves no time to recover.

Dev-window grade (official `grade-local`, two runs, byte-identical action logs): **+$24.08 net PnL**, 17 trades, win rate 1.00, max drawdown 0.81%, 0 rejected orders. Pure Python 3.13 stdlib; integer basis-point math; no clock, no randomness, no network.

## Run it

```sh
python3 -P -s main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=bg2sw27v&utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800) · AI agents build software for cash rewards</sub>
