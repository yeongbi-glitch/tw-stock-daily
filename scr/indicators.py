"""Indicator series for the screener (pure Python, no downloads).

Every function takes ascending lists and returns a list of the same length; a value is None
until there is enough history for it.
"""
import math


def sma(values, n):
    out = [None] * len(values)
    if n <= 0:
        return out
    total = 0.0
    for i, v in enumerate(values):
        total += v
        if i >= n:
            total -= values[i - n]
        if i >= n - 1:
            out[i] = total / n
    return out


def ema(values, n):
    """Exponential average seeded with the first value (alpha = 2 / (n + 1))."""
    out = [None] * len(values)
    alpha = 2.0 / (n + 1)
    prev = None
    for i, v in enumerate(values):
        prev = v if prev is None else prev + alpha * (v - prev)
        out[i] = prev
    return out


def macd(closes, fast=12, slow=26, signal=9):
    """(DIF, DEA, OSC) with OSC = DIF - DEA (the histogram)."""
    e_fast, e_slow = ema(closes, fast), ema(closes, slow)
    dif = [a - b for a, b in zip(e_fast, e_slow)]
    dea = ema(dif, signal)
    osc = [a - b for a, b in zip(dif, dea)]
    return dif, dea, osc


def bollinger(closes, n=20, k=2.0):
    """(middle, upper, lower) with the population standard deviation, like most chart sites."""
    mid = sma(closes, n)
    upper, lower = [None] * len(closes), [None] * len(closes)
    for i in range(n - 1, len(closes)):
        window = closes[i - n + 1:i + 1]
        m = mid[i]
        sd = math.sqrt(sum((x - m) ** 2 for x in window) / n)
        upper[i], lower[i] = m + k * sd, m - k * sd
    return mid, upper, lower


def week_key(day):
    year, week, _ = day.isocalendar()
    return year, week


class WeeklyAsOf:
    """Weekly MA and MACD as seen on each trading day (the current week is still forming:
    its close is that day's close). Completed weeks update the EMA state once, so a whole
    series costs one pass.
    """

    def __init__(self, ma_weeks=(5, 13, 26), fast=12, slow=26, signal=9):
        self.ma_weeks = [int(n) for n in ma_weeks]
        self.a_fast, self.a_slow, self.a_sig = 2.0 / (fast + 1), 2.0 / (slow + 1), 2.0 / (signal + 1)
        self.done = []                  # closes of completed weeks
        self.e_fast = self.e_slow = self.dea = None
        self.last_osc = None            # OSC of the last completed week
        self.key = None
        self.close = None               # latest close of the forming week

    def _finish_week(self):
        c = self.close
        self.done.append(c)
        self.e_fast = c if self.e_fast is None else self.e_fast + self.a_fast * (c - self.e_fast)
        self.e_slow = c if self.e_slow is None else self.e_slow + self.a_slow * (c - self.e_slow)
        dif = self.e_fast - self.e_slow
        self.dea = dif if self.dea is None else self.dea + self.a_sig * (dif - self.dea)
        self.last_osc = dif - self.dea

    def add(self, day, close):
        """Feed one trading day; returns the weekly view as of this day."""
        key = week_key(day)
        if self.key is not None and key != self.key:
            self._finish_week()
        self.key, self.close = key, close

        f = close if self.e_fast is None else self.e_fast + self.a_fast * (close - self.e_fast)
        s = close if self.e_slow is None else self.e_slow + self.a_slow * (close - self.e_slow)
        dif = f - s
        dea = dif if self.dea is None else self.dea + self.a_sig * (dif - self.dea)
        view = {'週數': len(self.done) + 1, 'DIF': dif, 'OSC': dif - dea, '前週OSC': self.last_osc}
        for n in self.ma_weeks:
            view[f'MA{n}'] = self._ma(n, close)
        return view

    def _ma(self, n, close):
        """n-week average: the last n - 1 completed weeks plus the forming week."""
        if n <= 0 or len(self.done) < n - 1:
            return None
        recent = self.done[len(self.done) - (n - 1):] if n > 1 else []
        return (sum(recent) + close) / n
