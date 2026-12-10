"""Offline checks for 頭肩底 (tri/hs.py and its records).   python -m unittest tests.test_hs -v"""
import json
import math
import unittest
from datetime import date, timedelta

from tri import hs
from tri import main

CFG = main.load_config()
HC = CFG['頭肩底']


def weekdays(start, count):
    out, d = [], start
    while len(out) < count:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


# textbook pattern on closes: decline 100 -> LS 80 (bar 20) -> N1 100 (35) -> H 70 (55)
# -> N2 100 (75) -> RS 82 (90) -> 100 (98) -> breakout 101 (99) -> 101.5, 102
KEYS = [(0, 100.0), (20, 80.0), (35, 100.0), (55, 70.0), (75, 100.0), (90, 82.0), (98, 100.0),
        (99, 101.0), (100, 101.5), (101, 102.0)]


def textbook(upto=101):
    closes = []
    for (x0, y0), (x1, y1) in zip(KEYS, KEYS[1:]):
        for x in range(x0, x1):
            closes.append(y0 + (y1 - y0) * (x - x0) / (x1 - x0))
    closes.append(KEYS[-1][1])
    days = weekdays(date(2026, 1, 5), len(closes))
    bars = [{'t': d, 'o': c, 'h': c + 0.5, 'l': c - 0.5, 'c': c, 'v': 1000} for d, c in zip(days, closes)]
    return bars[:upto + 1]


class Detect(unittest.TestCase):
    def test_breakout_is_confirmed(self):
        bars = textbook()
        p = hs.detect(bars, HC, '1d')
        self.assertIsNotNone(p)
        self.assertEqual(p['狀態'], hs.CONFIRMED)
        self.assertEqual(p['點'], {'LS': 20, 'N1': 35, 'H': 55, 'N2': 75, 'RS': 90})
        self.assertEqual(p['breakout'], 99)                      # high 101.5 > neckline 100.5 x 1.005
        self.assertEqual(p['頸線趨勢'], 'flat')
        # targets: TP1 = log Fibonacci 1.414 from H (69.5) to the neckline midpoint (100.5)
        tp1 = math.exp(math.log(69.5) + 1.414 * (math.log(100.5) - math.log(69.5)))
        self.assertAlmostEqual(p['TP1'], tp1, places=3)
        self.assertAlmostEqual(p['TP2'], 100.5 * (100.5 / 69.5), places=3)    # flat neckline
        self.assertEqual(p['失效價'], 69.5)
        self.assertTrue(all(v is None or v <= lim for _, v, lim in p['形狀驗證']))
        self.assertEqual(round(sum(p['分數拆解'].values()), 2), p['分數'])

    def test_right_shoulder_confirmed_before_breakout(self):
        p = hs.detect(textbook(97), HC, '1d')
        self.assertEqual((p['狀態'], p['暫定右肩'], p['點']['RS']), (hs.WATCHLIST, False, 90))
        self.assertLess(p['距頸線'], 0)

    def test_provisional_right_shoulder(self):
        p = hs.detect(textbook(92), HC, '1d')                     # only 2 bars after the low at 90
        self.assertEqual((p['狀態'], p['暫定右肩'], p['點']['RS']), (hs.FORMING, True, 90))

    def test_close_above_neckline_before_rs_fails_v3a(self):
        bars = textbook()
        for k in (60, 61):                                        # closes above the neckline after N1
            bars[k] = {**bars[k], 'c': 103.0, 'h': 103.5}
        why = []
        self.assertIsNone(hs.evaluate(bars, (20, 35, 55, 75, 90), False, HC, '1d', why))
        self.assertTrue(why[0].startswith('V'))

    def test_lower_low_after_rs_breaks_the_pattern(self):
        bars = textbook(97)
        bars[96] = {**bars[96], 'l': 80.0}                         # below RS 81.5
        why = []
        self.assertIsNone(hs.evaluate(bars, (20, 35, 55, 75, 90), False, HC, '1d', why))
        self.assertEqual(why, ['右肩不是 N2 之後的最低點'])

    def test_short_pattern_is_ignored(self):
        bars = [dict(b) for b in textbook()][::3]                  # 34 bars: LS→RS shorter than 最少根數
        self.assertIsNone(hs.detect(bars, HC, '1d'))


class Record(unittest.TestCase):
    def test_record_for_the_page(self):
        bars = textbook()
        p = hs.detect(bars, HC, '1d')
        rec = main.hs_record('2330', '台積電', 'TWSE', '1d', bars, p, CFG)
        self.assertEqual((rec['狀態名稱'], rec['頸線趨勢名稱']), ('已突破', '水平'))
        self.assertEqual(rec['點']['H'], [bars[55]['t'].isoformat(), 69.5])
        self.assertEqual(rec['突破日'], bars[99]['t'].isoformat())
        self.assertEqual(rec['訊號日'], rec['突破日'])
        self.assertEqual(rec['頸線'][-1][0], rec['未來K線'][-1])   # neckline reaches the last empty slot
        self.assertEqual([c['id'] for c in rec['形狀驗證']], ['V1', 'V2', 'V3a', 'V3b', 'V3c', 'V4'])
        json.dumps(rec)
        row = main.log_hs_breakouts([rec], [])
        self.assertEqual((row[0]['保守目標'], row[0]['失效價'], row[0]['類型']), (rec['TP1'], 69.5, 'ihs'))
        self.assertEqual(main.log_hs_breakouts([rec], row), [])   # logged once


if __name__ == '__main__':
    unittest.main()
