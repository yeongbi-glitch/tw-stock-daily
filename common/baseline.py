"""同日基準: the average D1..Dn return of every liquid electronics stock on each trading day.

A signal's 超額 (excess) Dk% = its Dk% minus the baseline Dk% of its signal day, so a market-wide
rise or fall does not look like skill. The universe uses the same liquidity filter as the
breakout scan (previous 均量天數-day average volume >= 最低均量_張, close >= 最低股價), and Dk
means the stock's own k-th next trading day, the same as brk/signals.follow_up().

data/baseline.csv  日期,樣本,D1%,...,Dn%   (written by brk/ and scr/, read when a page is rebuilt)
"""
import csv
import math
import os

ROOT = os.path.join(os.path.dirname(__file__), '..')
PATH = os.path.join(ROOT, 'data', 'baseline.csv')


def compute(hist, n, min_lots, min_price, avg_days=20):
    """{date_iso: [D1%, ..., Dn%]} (None where the day is too recent for Dk) from a brk History."""
    sums = {}        # date -> [sum_k ...]
    counts = {}      # date -> [count_k ...]
    codes = set()
    for day_bars in hist.bars.values():
        codes.update(day_bars)
    for code in codes:
        series = hist.series(code)
        lots = [s[5] for s in series]
        total = 0.0
        for i, s in enumerate(series):
            if i > 0:
                total += lots[i - 1]
            if i > avg_days:
                total -= lots[i - avg_days - 1]
            if i < avg_days:
                continue
            close = s[4]
            if total / avg_days < min_lots or close < min_price or close <= 0:
                continue
            key = s[0].isoformat()
            sm = sums.setdefault(key, [0.0] * n)
            ct = counts.setdefault(key, [0] * n)
            for k in range(1, n + 1):
                if i + k >= len(series):
                    break
                sm[k - 1] += (series[i + k][4] / close - 1) * 100
                ct[k - 1] += 1
    out = {}
    for key, sm in sums.items():
        ct = counts[key]
        out[key] = [round(sm[k] / ct[k], 3) if ct[k] else None for k in range(n)]
        out[key].append(max(ct))                         # last item: sample size (largest k count)
    return out


def save(base, n, path=None):
    path = path or PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['日期', '樣本'] + [f'D{k}%' for k in range(1, n + 1)])
        for key in sorted(base):
            vals = base[key]
            w.writerow([key, vals[n]] + ['' if v is None else v for v in vals[:n]])


def load(path=None):
    """{date_iso: [D1%, ..., Dn%, 樣本]}; empty when the file does not exist."""
    path = path or PATH
    if not os.path.exists(path):
        return {}
    out = {}
    with open(path, encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f)
        head = next(reader, None)
        if not head:
            return {}
        n = len(head) - 2
        for row in reader:
            vals = [float(v) if v != '' else None for v in row[2:2 + n]]
            out[row[0]] = vals + [int(row[1])]
    return out


def excess(rows, base, k):
    """(mean baseline %, mean excess %, % of signals beating the baseline, t, days) for Dk.

    t = mean excess / its standard error, with the error clustered by signal day: signals of the
    same day move together, so ten of them on one strong day do not count as ten independent
    observations. Same sign as the mean. |t| < 2 usually means the gap could be luck.
    """
    per_day = {}
    bases, diffs = [], []
    for r in rows:
        v = r.get(f'D{k}%')
        b = base.get(r.get('日期'))
        if not isinstance(v, (int, float)) or b is None or b[k - 1] is None:
            continue
        bases.append(b[k - 1])
        diffs.append(v - b[k - 1])
        per_day.setdefault(r['日期'], []).append(v - b[k - 1])
    if not diffs:
        return None
    mean = sum(diffs) / len(diffs)
    groups = len(per_day)
    t = None
    if groups > 2:
        # cluster-robust variance of the mean: sum over days of (sum of deviations)^2 / N^2,
        # with the small-sample factor G / (G - 1)
        var = sum(sum(x - mean for x in day) ** 2 for day in per_day.values()) / len(diffs) ** 2
        var *= groups / (groups - 1)
        if var > 0:
            t = round(mean / math.sqrt(var), 2)
    return (round(sum(bases) / len(bases), 2), round(mean, 2),
            round(sum(1 for d in diffs if d > 0) / len(diffs) * 100, 1), t, groups)
