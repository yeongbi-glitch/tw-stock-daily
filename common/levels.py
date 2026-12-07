"""停損／壓力建議 (pure functions, no downloads), shared by brk/ and rev/.

bars = ascending [(high, low, close), ...]; the last bar is the day being evaluated.

壓力 (resistance) = the nearest of these that is ABOVE today's close:
    - highest high of the previous 壓力_高點天數 trading days (today excluded)
    - each moving average in 壓力_均線 (e.g. MA60, MA240)
  When none is above the close the stock is at a new high: 壓力 = close + 創高_ATR倍數 x ATR,
  labelled 「創高」 (a volatility-based reference, not a real price level).

停損 (stop) for the watch list = the highest of these that is BELOW today's close:
    - lowest low of the last 停損_低點天數 trading days (today included)
    - moving average 停損_均線 (e.g. MA60)
    - close - 停損_ATR倍數 x ATR (caps the distance after a V-shaped drop; 0 = off)
  The breakout page passes its own stop (the breakout level) instead.

報酬風險比 = (壓力 - 收盤) / (收盤 - 停損); below 1 means less room above than risk below.
"""

DEFAULTS = {
    '壓力_高點天數': 120,
    '壓力_均線': [60, 240],
    '停損_低點天數': 20,
    '停損_均線': 60,
    '停損_ATR倍數': 2.0,
    'ATR天數': 14,
    '創高_ATR倍數': 2.0,
}

NEW_HIGH = '創高'


def param(cfg, key):
    """Config value, or the default when the key is missing (old config files keep working)."""
    if cfg is not None and key in cfg:
        return cfg[key]
    return DEFAULTS[key]


def moving_average(closes, n):
    if n <= 0 or len(closes) < n:
        return None
    return sum(closes[-n:]) / n


def atr(bars, n):
    """Simple average of the true range over the last n bars (needs n + 1 bars)."""
    if n <= 0 or len(bars) < n + 1:
        return None
    total = 0.0
    for i in range(len(bars) - n, len(bars)):
        high, low, _ = bars[i]
        prev_close = bars[i - 1][2]
        total += max(high - low, abs(high - prev_close), abs(low - prev_close))
    return total / n


def pressure(bars, cfg=None):
    """(price, label). price is None only when there is too little history for any estimate."""
    if not bars:
        return None, None
    close = bars[-1][2]
    closes = [b[2] for b in bars]
    candidates = []

    days = int(param(cfg, '壓力_高點天數'))
    prior = bars[-days - 1:-1]
    if prior:
        candidates.append((max(b[0] for b in prior), f'{len(prior)}日高'))
    for n in param(cfg, '壓力_均線'):
        value = moving_average(closes, int(n))
        if value is not None:
            candidates.append((value, f'MA{int(n)}'))

    above = [c for c in candidates if c[0] > close]
    if above:
        return min(above, key=lambda c: c[0])

    width = atr(bars, int(param(cfg, 'ATR天數')))
    if width is None:
        return None, NEW_HIGH
    return close + float(param(cfg, '創高_ATR倍數')) * width, NEW_HIGH


def stop(bars, cfg=None):
    """(price, label) for the watch list; (None, None) when nothing lies below the close."""
    if not bars:
        return None, None
    close = bars[-1][2]
    closes = [b[2] for b in bars]
    candidates = []

    days = int(param(cfg, '停損_低點天數'))
    recent = bars[-days:]
    candidates.append((min(b[1] for b in recent), f'{len(recent)}日低'))
    n = int(param(cfg, '停損_均線'))
    value = moving_average(closes, n)
    if value is not None:
        candidates.append((value, f'MA{n}'))
    mult = float(param(cfg, '停損_ATR倍數'))
    width = atr(bars, int(param(cfg, 'ATR天數'))) if mult > 0 else None
    if width is not None:
        candidates.append((close - mult * width, f'{mult:g}ATR'))

    below = [c for c in candidates if c[0] < close]
    if not below:
        return None, None
    return max(below, key=lambda c: c[0])


def ratio(close, stop_price, pressure_price):
    if close is None or stop_price is None or pressure_price is None or close <= stop_price:
        return None
    return round((pressure_price - close) / (close - stop_price), 2)


def distance(price, close):
    """Signed % from close to price (stop < 0, pressure > 0)."""
    if price is None or not close:
        return None
    return round((price / close - 1) * 100, 2)


def levels(bars, cfg=None, stop_price=None, stop_label=None):
    """All suggestion columns as a dict. Pass stop_price to use your own stop (e.g. the breakout level)."""
    close = bars[-1][2] if bars else None
    if stop_price is None:
        stop_price, stop_label = stop(bars, cfg)
    p_price, p_label = pressure(bars, cfg)
    return {
        '停損': None if stop_price is None else round(stop_price, 2),
        '停損說明': stop_label,
        '停損%': distance(stop_price, close),
        '壓力': None if p_price is None else round(p_price, 2),
        '壓力說明': p_label,
        '壓力%': distance(p_price, close),
        '報酬風險比': ratio(close, stop_price, p_price),
    }
