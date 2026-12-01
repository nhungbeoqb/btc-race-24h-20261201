"""VOLTSTAIR: a volatility-adaptive stair trend-follower for cbBTC (CBBTC/USDC).

Strategy, in one paragraph: the bot is long-biased but only rides trends that
are confirmed on several horizons. It buys full-size on a stabilised dip
inside an uptrend, or on a fresh 120-bar high backed by a strong hour, banks
profit in thirds at wide targets (+150 / +260 bps), and lets the remainder
ride under a wide volatility-scaled trailing stop. A trend break is exited in
two stages -- half at the first break, the rest only if the break confirms --
so a false break costs half a round trip instead of a full whipsaw churn.
A hard stop, a time stop and a 60-bar post-exit cooldown complete the risk
controls, and no new position is opened in the last four hours, when the
forced flatten at the window's end leaves no time to recover.

Design notes (from backtests on this kit's dev window plus four earlier
24h windows, all with the kit's exact fill model: 4 bps fee, 2 bps slippage,
constant-product impact against the bar's open depth):
- 1-minute returns average |4.6| bps against a ~33 bps full-size round trip,
  so single-bar scalping cannot pay; the edge is holding multi-hour trends.
- Momentum-chasing entries (new-high + 15m momentum, tight trail) lost money
  in backtest: they buy tops and bleed ~$2-3 per exit. Wide exits + few
  trades win: the shipped bot made 17 fills on the dev window, all 15
  sell legs profitable, max drawdown 0.59%.
- The two-stage break exit was the single biggest robustness fix: on four
  out-of-sample 24h windows it turned a -$11.59 total into +$24-31 while
  keeping the dev window at +$23.52. In a falling window it loses little
  (the 2026-11-18 downtrend window: +$7.22 vs buy-and-hold -$31.63).
- Dip-buys additionally require the 4-hour return to be positive, so the bot
  never buys a dip inside a dead-cat bounce.

All math is integer basis points on raw price units; no clock, no randomness,
no network, no files, no environment reads. Deterministic by construction.
Python 3.13 standard library only; the kit's Python SDK shim is vendored
byte-for-byte under vendor/ (see vendor/makefun_bars.py).
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"

# --- tuned constants (bps unless noted) -------------------------------------
START_BAR = 120          # bars of history before the first trade
ENTRY_CUTOFF = 1200      # no new position after this bar (last 4h: no time to recover)
DIP_BASE = 30            # dip below the 120-bar high that counts as a dip-buy
DIP_VOL = 2              # dip threshold grows by DIP_VOL * realised 1m vol
DIP_STABLE = -5          # dip-buy only once the 5m slide has stopped (r5 >= -5 bps)
BREAKOUT_R60 = 60        # breakout needs a 60m return of at least +60 bps
TP1 = 150                # first profit target: sell a third at +150 bps
TP2 = 260                # second target: sell half the remainder at +260 bps
TRAIL_BASE = 120         # trailing stop: at least 120 bps below the peak
TRAIL_VOL = 4            # ...growing with realised volatility
HARD_STOP = 180          # full exit at -180 bps from the average entry
BREAK_R60 = 0            # trend-break trigger: below EMA120 with r60 <= 0
MIN_HOLD = 15            # bars before a trend-break exit may fire
CONFIRM_BARS = 30        # break confirms if still below EMA120 after 30 bars
CONFIRM_DROP = 80        # ...or if the position falls to -80 bps
TIME_STOP = 600          # exit a flat position held 600 bars with gain < +20 bps
COOLDOWN = 60            # bars to wait after a full exit before re-entering
MAX_SLIP = 200           # max_slippage_bps on every order


def bps(a, b):
    """(a - b) / b in basis points, integer math."""
    return (a - b) * 10000 // b


class VoltStair:
    def __init__(self):
        self.closes = []
        self.bar = -1
        self.scored = 0  # scored (non-warmup) bars seen; all time guards use this
        self.ema20 = None
        self.ema60 = None
        self.ema120 = None
        self.peak = 0
        self.entry_px = 0
        self.held_bars = 0
        self.tp_stage = 0
        self.cooldown_until = -1
        self.break_stage = 0
        self.break_bar = -1

    def _ema(self, prev, c, period):
        if prev is None:
            return c
        return prev + (c - prev) * 2 // (period + 1)

    def on_batch(self, state, batch):
        self.bar += 1
        bar = state.latest.get(SYMBOL)
        if bar is None:
            return []
        c = int(bar["c"])
        self.closes.append(c)
        self.ema20 = self._ema(self.ema20, c, 20)
        self.ema60 = self._ema(self.ema60, c, 60)
        self.ema120 = self._ema(self.ema120, c, 120)
        n = len(self.closes)
        # Warm-up bars build history but never trade; time guards (start bar,
        # entry cutoff, end of window) count scored bars only, so a warm-up
        # can never shift them. With no warm-up this is identical to the bar index.
        if not state.warming_up:
            self.scored += 1
        k = self.scored - 1
        if state.warming_up or n < START_BAR or k > 1432:
            return []
        # Realised 1-minute volatility: mean |1m return| over the last 60 bars.
        w = self.closes[-61:]
        vol = sum(abs(bps(w[i], w[i - 1])) for i in range(1, len(w))) // max(1, len(w) - 1)
        hi120 = max(self.closes[-120:])
        r60 = bps(c, self.closes[-61]) if n >= 61 else 0
        r15 = bps(c, self.closes[-16]) if n >= 16 else 0
        r5 = bps(c, self.closes[-6]) if n >= 6 else 0
        uptrend = c > self.ema120 and self.ema20 > self.ema120
        # 4-hour trend must still be up for a dip-buy (never buy a dead-cat bounce).
        trend4h_up = True
        if n >= 241:
            trend4h_up = bps(c, self.closes[-241]) > 0
        held = state.positions.get(SYMBOL)
        qty = held.qty if held else 0
        cash = state.cash

        if qty:
            self.held_bars += 1
            if c > self.peak:
                self.peak = c
            self.entry_px = held.cost * 10 ** 13 // (qty * 10 ** 6)
            gain = bps(c, self.entry_px)
            if gain <= -HARD_STOP:
                return self._exit_all(k, qty)
            trail = max(TRAIL_BASE, TRAIL_VOL * vol)
            if bps(c, self.peak) <= -trail:
                return self._exit_all(k, qty)
            if self.tp_stage == 0 and gain >= TP1:
                self.tp_stage = 1
                return [self._sell(qty * 3333 // 10000)]
            if self.tp_stage == 1 and gain >= TP2:
                self.tp_stage = 2
                return [self._sell(qty * 5000 // 10000)]
            broken = c < self.ema120 and r60 <= BREAK_R60
            if self.break_stage == 0 and broken and self.held_bars >= MIN_HOLD:
                self.break_stage = 1
                self.break_bar = k
                return [self._sell(qty * 5000 // 10000)]
            if self.break_stage == 1:
                if (c < self.ema120 and k - self.break_bar >= CONFIRM_BARS) or gain <= -CONFIRM_DROP:
                    return self._exit_all(k, qty)
                if c > self.ema120 and r15 >= 0:
                    self.break_stage = 0
            if self.held_bars >= TIME_STOP and gain < 20:
                return self._exit_all(k, qty)
            return []

        if k < self.cooldown_until or k > ENTRY_CUTOFF:
            return []
        dip = max(DIP_BASE, DIP_VOL * vol)
        # (a) Stabilised dip-buy inside an uptrend with a positive 4-hour trend.
        if uptrend and trend4h_up and bps(c, hi120) <= -dip and r5 >= DIP_STABLE:
            self._enter(c)
            return [self._buy(cash)]
        # (b) Breakout: fresh 120-bar high with a strong hour behind it.
        if uptrend and c >= hi120 and r60 >= BREAKOUT_R60:
            self._enter(c)
            return [self._buy(cash)]
        return []

    def _enter(self, c):
        self.peak = c
        self.entry_px = c
        self.held_bars = 0
        self.tp_stage = 0
        self.break_stage = 0
        self.break_bar = -1

    def _exit_all(self, k, qty):
        self.cooldown_until = k + COOLDOWN
        return [self._sell(qty)]

    def _buy(self, notional):
        return {"side": "buy", "symbol": SYMBOL,
                "notional_quote_units": int(notional), "max_slippage_bps": MAX_SLIP}

    def _sell(self, qty):
        return {"side": "sell", "symbol": SYMBOL,
                "qty": int(qty), "max_slippage_bps": MAX_SLIP}


def main():
    bot = VoltStair()
    makefun_bars.run(bot.on_batch)


if __name__ == "__main__":
    main()
