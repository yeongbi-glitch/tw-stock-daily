"""Offline checks for common/baseline.py.   python -m unittest tests.test_baseline -v"""
import os
import tempfile
import unittest
from datetime import date, timedelta

from brk import history, signals
from common import baseline


def weekdays(start, count):
    out, d = [], start
    while len(out) < count:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


DAYS = weekdays(date(2026, 6, 1), 30)


def make_history():
    """A: +1 % a day; B: flat at 100; C: thin (100 lots) so it is outside the universe."""
    h = history.History()
    for i, d in enumerate(DAYS):
        a = 100 * 1.01 ** i
        h.put(d, 'TWSE', {'A': (a, a, a, a, 1000), 'B': (100.0, 100.0, 100.0, 100.0, 1000),
                          'C': (50.0, 50.0, 50.0, 50.0 * (1 + i), 100)})
    return h


class Compute(unittest.TestCase):
    def test_average_of_liquid_stocks(self):
        base = baseline.compute(make_history(), 2, 500, 10, avg_days=5)
        day = DAYS[10].isoformat()
        # A: +1 % (D1), +2.01 % (D2); B: 0 -> averages 0.5 and 1.005; C excluded (thin)
        self.assertEqual(base[day][:2], [0.5, 1.005])
        self.assertEqual(base[day][2], 2)                 # sample size
        self.assertNotIn(DAYS[4].isoformat(), base)       # not enough days for the volume average
        last = base[DAYS[-1].isoformat()]
        self.assertEqual(last[:2], [None, None])          # too recent for D1

    def test_save_load_round_trip(self):
        base = baseline.compute(make_history(), 2, 500, 10, avg_days=5)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'b.csv')
            baseline.save(base, 2, path)
            self.assertEqual(baseline.load(path), base)
            self.assertEqual(baseline.load(os.path.join(tmp, 'none.csv')), {})


class Excess(unittest.TestCase):
    def test_excess_and_t(self):
        base = {'2026-06-01': [1.0, None, 5], '2026-06-02': [-1.0, None, 5], '2026-06-03': [0.0, None, 5]}
        rows = [{'日期': '2026-06-01', 'D1%': 3.0}, {'日期': '2026-06-01', 'D1%': 1.0},
                {'日期': '2026-06-02', 'D1%': 0.0}, {'日期': '2026-06-03', 'D1%': 1.5},
                {'日期': '2026-05-01', 'D1%': 9.0}]                       # no baseline -> ignored
        mean_base, mean_ex, beat, t, days = baseline.excess(rows, base, 1)
        # excess: +2, 0, +1, +1.5 -> mean 1.125. Day sums of deviations: -0.25, -0.125, 0.375
        # var = (0.0625 + 0.015625 + 0.140625) / 16 x 3 / 2 = 0.020508 -> t = 1.125 / 0.14321
        self.assertEqual((mean_base, mean_ex, beat, days), (0.25, 1.12, 75.0, 3))
        self.assertAlmostEqual(t, 7.86, places=2)
        self.assertIsNone(baseline.excess(rows, base, 2))                 # D2 baseline missing

    def test_summary_columns(self):
        rows = [{'日期': '2026-06-01', '追蹤天數': 1, 'D1%': 3.0, 'D1': signals.HOLD}]
        s = signals.summary(rows, 1, {'2026-06-01': [1.0, 4]})[0]
        self.assertEqual((s['基準%'], s['超額%'], s['贏基準%'], s['t值']), (1.0, 2.0, 100.0, None))
        s = signals.summary(rows, 1)[0]                                   # without a baseline
        self.assertIsNone(s['超額%'])


if __name__ == '__main__':
    unittest.main()
