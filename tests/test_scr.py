"""Offline checks for scr/ (no network).   python -m unittest tests.test_scr -v"""
import os
import tempfile
import unittest
from datetime import date, timedelta
from unittest import mock

from brk import history
from common import baseline
from scr import indicators as ind
from scr import main, rules

CFG = main.load_config()


def weekdays(start, count):
    out, d = [], start
    while len(out) < count:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


DAYS = weekdays(date(2026, 1, 5), 215)
BO = 200                       # breakout day index
PB = 200                       # pullback day index


def breakout_series():
    """Up from 50 to 100 over 180 days, 20 quiet days at 100, then a +6 % long red candle on 3x volume."""
    rows = []
    for i, d in enumerate(DAYS):
        if i < 180:
            c = 50 + 50 * i / 179
            o, h, lo, v = c - 0.2, c + 0.5, c - 0.6, 1000
        elif i < BO:
            c = 100 + (0.3 if i % 2 else -0.3)
            o, h, lo, v = c, c + 0.4, c - 0.4, 800
        elif i == BO:
            o, c, h, lo, v = 100.0, 106.0, 106.5, 99.8, 3000
        else:
            c = 106 + (i - BO)
            o, h, lo, v = c - 0.5, c + 0.5, c - 1, 1500
        rows.append((d, o, h, lo, c, v))
    return rows


def pullback_series():
    """Steady rise of 0.3 a day; on PB the low dips to MA20 and the close holds above it on low volume."""
    rows = []
    for i, d in enumerate(DAYS):
        c = 40 + 0.3 * i
        o, h, lo, v = c - 0.1, c + 0.3, c - 0.3, 1000
        if i == PB:
            o, h, lo, c, v = c, c + 0.2, c - 3.5, c - 0.5, 500
        rows.append((d, o, h, lo, c, v))
    return rows


class Indicators(unittest.TestCase):
    def test_sma_and_ema(self):
        self.assertEqual(ind.sma([1, 2, 3, 4], 2), [None, 1.5, 2.5, 3.5])
        e = ind.ema([10.0, 20.0], 3)                   # alpha 0.5
        self.assertEqual(e, [10.0, 15.0])

    def test_bollinger_flat_series_has_zero_width(self):
        mid, up, lo = ind.bollinger([5.0] * 25, 20)
        self.assertEqual((mid[-1], up[-1], lo[-1]), (5.0, 5.0, 5.0))
        self.assertIsNone(up[18])

    def test_weekly_as_of_uses_forming_week(self):
        w = ind.WeeklyAsOf(ma_weeks=(2,))
        days = weekdays(date(2026, 3, 2), 7)            # Mon..Fri, then Mon, Tue of next week
        closes = [10, 11, 12, 13, 14, 20, 22]
        views = [w.add(d, c) for d, c in zip(days, closes)]
        self.assertIsNone(views[4]['MA2'])              # only the first week so far
        self.assertEqual(views[5]['MA2'], (14 + 20) / 2)  # last completed week closed at 14
        self.assertEqual(views[6]['MA2'], (14 + 22) / 2)  # same week, newer close
        self.assertEqual(views[6]['週數'], 2)


class Rules(unittest.TestCase):
    def test_breakout_found_with_stop(self):
        hits = {h['日期']: h for h in rules.scan_series(breakout_series(), CFG)}
        h = hits.get(DAYS[BO])
        self.assertIsNotNone(h)
        self.assertEqual(h['型態'], rules.BREAKOUT)
        # MA20 including the breakout day = 100.31 is above the candle low 99.8 -> MA20 is the stop
        self.assertEqual((h['停損'], h['停損說明']), (100.31, 'MA20'))
        self.assertEqual(h['量比'], 3.75)                                    # 3000 / 800
        self.assertEqual(h['壓力說明'], '創高')

    def test_breakout_stop_is_candle_low_when_higher(self):
        series = breakout_series()
        d, _, h, _, c, v = series[BO]
        series[BO] = (d, 100.5, h, 100.5, c, v)          # opens at its low 100.5, above MA20 (100.31)
        hit = {x['日期']: x for x in rules.scan_series(series, CFG)}[DAYS[BO]]
        self.assertEqual((hit['停損'], hit['停損說明']), (100.5, '長紅低點'))

    def test_breakout_needs_volume(self):
        series = breakout_series()
        d, o, h, lo, c, _ = series[BO]
        series[BO] = (d, o, h, lo, c, 900)
        hits = {x['日期']: x for x in rules.scan_series(series, CFG)}
        self.assertNotEqual((hits.get(DAYS[BO]) or {}).get('型態'), rules.BREAKOUT)

    def test_breakout_needs_long_red(self):
        series = breakout_series()
        d, _, h, lo, c, v = series[BO]
        series[BO] = (d, c - 1.0, h, lo, c, v)          # body 1 % only
        hits = {x['日期']: x for x in rules.scan_series(series, CFG)}
        self.assertNotEqual((hits.get(DAYS[BO]) or {}).get('型態'), rules.BREAKOUT)

    def test_pullback_found(self):
        hits = {h['日期']: h for h in rules.scan_series(pullback_series(), CFG)}
        h = hits.get(DAYS[PB])
        self.assertIsNotNone(h)
        self.assertEqual(h['型態'], rules.PULLBACK)
        self.assertEqual(h['停損說明'], '當日低點')                          # low is under MA20
        self.assertLess(h['停損'], h['收盤'])

    def test_pullback_needs_low_volume(self):
        series = pullback_series()
        d, o, h, lo, c, _ = series[PB]
        series[PB] = (d, o, h, lo, c, 1000)
        self.assertNotIn(DAYS[PB], {x['日期'] for x in rules.scan_series(series, CFG)})

    def test_liquidity_filter(self):
        thin = [(d, o, h, lo, c, v / 10) for d, o, h, lo, c, v in breakout_series()]
        self.assertEqual(rules.scan_series(thin, CFG), [])

    def test_not_enough_weeks(self):
        self.assertEqual(rules.scan_series(breakout_series()[-120:], CFG), [])


class Streaks(unittest.TestCase):
    def test_new_and_kept(self):
        days = weekdays(date(2026, 3, 2), 5)
        rows = [{'代號': 'A', '日期': d.isoformat()} for d in days[:3]] + \
               [{'代號': 'A', '日期': days[4].isoformat()}, {'代號': 'B', '日期': days[1].isoformat()}]
        main.mark_streaks(rows, days)
        got = {(r['代號'], r['日期']): r['連續天數'] for r in rows}
        self.assertEqual([got[('A', d.isoformat())] for d in (days[0], days[1], days[2], days[4])], [1, 2, 3, 1])
        self.assertEqual(got[('B', days[1].isoformat())], 1)


class Pipeline(unittest.TestCase):
    def test_update_writes_page_and_is_repeatable(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = history.History()
            for i, d in enumerate(DAYS):
                b, p = breakout_series()[i], pullback_series()[i]
                h.put(d, 'TWSE', {'2330': b[1:]})
                h.put(d, 'TPEX', {'3105': p[1:]})
            patches = [
                mock.patch.object(history, 'PRICES', os.path.join(tmp, 'h.csv')),
                mock.patch.object(history, 'DAYS', os.path.join(tmp, 'd.csv')),
                mock.patch.object(history, 'STOCKS', os.path.join(tmp, 'k.csv')),
                mock.patch.object(baseline, 'PATH', os.path.join(tmp, 'b.csv')),
                mock.patch.object(main, 'SIGNALS', os.path.join(tmp, 's.csv')),
                mock.patch.object(main, 'OUT', os.path.join(tmp, 'docs')),
                mock.patch('builtins.print'),
            ]
            for p in patches:
                p.start()
            try:
                h.save(400)
                history.save_stocks({'2330': ('台積電', 'TWSE'), '3105': ('穩懋', 'TPEX')})
                self.assertEqual(main.main(['x']), 0)
                rows = main.load_signals()
                kinds = {(r['代號'], r['日期']): r['型態'] for r in rows}
                self.assertEqual(kinds[('2330', DAYS[BO].isoformat())], rules.BREAKOUT)
                self.assertEqual(kinds[('3105', DAYS[PB].isoformat())], rules.PULLBACK)
                bo = [r for r in rows if r['代號'] == '2330' and r['日期'] == DAYS[BO].isoformat()][0]
                self.assertEqual((bo['追蹤天數'], bo['狀態']), (5, '守住停損'))
                self.assertTrue(main.load_json('status.json', {})['結果'].startswith('OK'))
                with open(os.path.join(tmp, 'docs', 'index.html'), encoding='utf-8') as f:
                    self.assertIn('電子股技術篩選', f.read())
                main.main(['x'])                         # same data again: same rows
                self.assertEqual(len(main.load_signals()), len(rows))
            finally:
                for p in patches:
                    p.stop()

    def test_no_stock_list_keeps_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(history, 'STOCKS', os.path.join(tmp, 'none.csv')), \
                 mock.patch.object(history, 'PRICES', os.path.join(tmp, 'h.csv')), \
                 mock.patch.object(history, 'DAYS', os.path.join(tmp, 'd.csv')), \
                 mock.patch.object(main, 'OUT', os.path.join(tmp, 'docs')), \
                 mock.patch.object(main, 'SIGNALS', os.path.join(tmp, 's.csv')), \
                 mock.patch('builtins.print'):
                self.assertEqual(main.main(['x']), 0)
                self.assertTrue(main.load_json('status.json', {})['結果'].startswith('FAIL'))


if __name__ == '__main__':
    unittest.main()
