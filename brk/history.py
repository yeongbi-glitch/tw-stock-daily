"""Local price history for the breakout scan (official daily data, electronics only).

data/brk_history.csv  日期,代號,開,高,低,收,量(張)
data/brk_days.csv     日期,上市,上櫃     1 = that market's prices are stored for the day
"""
import csv
import os
from datetime import date

ROOT = os.path.join(os.path.dirname(__file__), '..')
PRICES = os.path.join(ROOT, 'data', 'brk_history.csv')
DAYS = os.path.join(ROOT, 'data', 'brk_days.csv')


class History:
    def __init__(self):
        self.bars = {}        # {date: {code: (o, h, l, c, lots)}}
        self.days = {}        # {date: [twse_ok, tpex_ok]}

    # -------------------------------------------------------------- load / save
    @classmethod
    def load(cls):
        h = cls()
        if os.path.exists(DAYS):
            with open(DAYS, encoding='utf-8-sig', newline='') as f:
                for r in csv.DictReader(f):
                    h.days[date.fromisoformat(r['日期'])] = [r['上市'] == '1', r['上櫃'] == '1']
        if os.path.exists(PRICES):
            with open(PRICES, encoding='utf-8-sig', newline='') as f:
                for r in csv.DictReader(f):
                    d = date.fromisoformat(r['日期'])
                    h.bars.setdefault(d, {})[r['代號']] = (
                        float(r['開']), float(r['高']), float(r['低']), float(r['收']), int(r['量(張)']))
        return h

    def save(self, keep_days):
        keep = sorted(self.days, reverse=True)[:keep_days]
        os.makedirs(os.path.dirname(PRICES), exist_ok=True)
        with open(DAYS, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f)
            w.writerow(['日期', '上市', '上櫃'])
            for d in keep:
                w.writerow([d.isoformat(), int(self.days[d][0]), int(self.days[d][1])])
        with open(PRICES, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f)
            w.writerow(['日期', '代號', '開', '高', '低', '收', '量(張)'])
            for d in keep:
                for code in sorted(self.bars.get(d, {})):
                    o, hi, lo, c, v = self.bars[d][code]
                    w.writerow([d.isoformat(), code, f'{o:g}', f'{hi:g}', f'{lo:g}', f'{c:g}', v])

    # -------------------------------------------------------------- update
    def put(self, day, market, bars):
        """Store one market's bars for `day` (replaces that market's earlier rows of the day)."""
        flags = self.days.setdefault(day, [False, False])
        flags[0 if market == 'TWSE' else 1] = True
        self.bars.setdefault(day, {}).update(bars)

    # -------------------------------------------------------------- queries
    def trade_days(self, market=None):
        """Ascending dates; with `market`, only dates where that market is complete."""
        if market is None:
            return sorted(d for d, f in self.days.items() if f[0])
        i = 0 if market == 'TWSE' else 1
        return sorted(d for d, f in self.days.items() if f[i])

    def series(self, code):
        """Ascending [(date, o, h, l, c, lots)] of one stock."""
        return [(d, *self.bars[d][code]) for d in sorted(self.bars) if code in self.bars[d]]
