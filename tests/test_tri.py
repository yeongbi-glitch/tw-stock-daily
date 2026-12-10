"""Offline checks for tri/ (no network).   python -m unittest tests.test_tri -v"""
import json
import os
import tempfile
import unittest
from datetime import date, timedelta
from unittest import mock

from brk import history
from tri import detect as dt
from tri import main

CFG = main.load_config()


def weekdays(start, count):
    out, d = [], start
    while len(out) < count:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def ascending(breakout=True):
    """Flat resistance at 100 (peaks every 10 bars), support rising 0.3 a bar from 80.
    With breakout: closes 102 on bar 56, then 103, 103."""
    keys = {}
    for k in range(5):
        keys[10 * k] = 80 + 0.3 * 10 * k            # troughs on the support line
        keys[10 * k + 5] = 100.0                    # peaks on the resistance line
    keys[50] = 80 + 0.3 * 50
    closes = []
    xs = sorted(keys)
    for x in range(0, 51):
        i = max(j for j in xs if j <= x)
        nxt = min((j for j in xs if j > x), default=i)
        closes.append(keys[i] if nxt == i else keys[i] + (keys[nxt] - keys[i]) * (x - i) / (nxt - i))
    tail = [97.0, 98.0, 98.5, 99.0, 99.2] + ([102.0, 103.0, 103.0] if breakout else [99.3, 99.4, 99.5])
    closes += tail
    days = weekdays(date(2026, 6, 1), len(closes))
    bars = []
    for i, c in enumerate(closes):
        o = closes[i - 1] if i else c
        h, lo = max(o, c) + 0.3, min(o, c) - 0.3
        if i in keys and keys[i] == 100.0:
            h = 100.0
        if i in keys and keys[i] != 100.0:
            lo = keys[i]
        h = min(h, 100.0) if i <= 55 else h         # nothing above the line before the breakout
        bars.append({'t': days[i], 'o': o, 'h': max(h, o, c), 'l': min(lo, o, c), 'c': c, 'v': 1000})
    return bars


class Detect(unittest.TestCase):
    def test_ascending_breakout(self):
        bars = ascending()
        p = dt.detect(bars, CFG, '1d')
        self.assertIsNotNone(p)
        self.assertEqual((p['類型'], p['狀態']), (dt.ASCENDING, dt.BREAKOUT_UP))
        self.assertEqual(p['breakout'], 56)
        self.assertAlmostEqual(p['突破價'], 100.0, delta=0.05)
        # height where both lines are touched: resistance 100 minus support at the later first touch
        x0 = max(p['阻力起點'], p['支撐起點'])
        # (the fake bar after each trough dips 0.3 lower, so the fitted support sits slightly lower)
        self.assertAlmostEqual(p['起點寬度'], 100 - (80 + 0.3 * x0), delta=1.0)
        self.assertAlmostEqual(p['目標價'], p['突破價'] + p['起點寬度'], places=2)
        self.assertAlmostEqual(p['保守目標'], p['突破價'] + p['起點寬度'] * 0.70, places=2)
        self.assertEqual(p['失效說明'], '跌破型態內最後一個低點')
        self.assertEqual(round(sum(p['分數拆解'].values()), 2), p['分數'])

    def test_forming_without_breakout(self):
        p = dt.detect(ascending(breakout=False), CFG, '1d')
        self.assertIsNotNone(p)
        self.assertEqual((p['類型'], p['狀態'], p['目標方向']), (dt.ASCENDING, dt.FORMING, 'up'))
        self.assertTrue(p['目標為預估'])

    def test_old_breakout_is_dropped(self):
        bars = ascending()
        last = bars[-1]
        for k in range(1, 8):                        # 7 more bars: breakout is now too old
            bars.append({**last, 't': last['t'] + timedelta(days=k)})
        self.assertIsNone(dt.detect(bars, CFG, '1d'))

    def test_trend_is_not_a_triangle(self):
        days = weekdays(date(2026, 1, 5), 120)
        bars = [{'t': d, 'o': 50 + i * 0.5, 'h': 51 + i * 0.5, 'l': 49 + i * 0.5, 'c': 50.5 + i * 0.5, 'v': 1000}
                for i, d in enumerate(days)]
        self.assertIsNone(dt.detect(bars, CFG, '1d'))

    def test_rejection_reason(self):
        bars = ascending()
        atr = dt.atr_series(bars, CFG['ATR天數'])
        ph, pl = dt.pivots(bars, CFG['轉折點窗格']['1d'])
        why = []
        self.assertIsNone(dt.evaluate(bars, atr, ph, pl, 0, {**CFG, '合計最少觸碰': 99}, '1d', why))
        self.assertEqual(why, ['觸碰合計不足'])

    def test_weekly_bars(self):
        days = weekdays(date(2026, 3, 2), 7)          # Mon..Fri, Mon, Tue
        daily = [{'t': d, 'o': 10 + i, 'h': 11 + i, 'l': 9 + i, 'c': 10.5 + i, 'v': 100} for i, d in enumerate(days)]
        w = dt.weekly(daily)
        self.assertEqual(len(w), 2)
        self.assertEqual((w[0]['o'], w[0]['h'], w[0]['l'], w[0]['c'], w[0]['v']), (10, 15, 9, 14.5, 500))
        self.assertEqual((w[1]['t'], w[1]['last_day']), (days[5], days[6]))


class Record(unittest.TestCase):
    def test_lines_start_at_their_first_touch_and_reach_the_future(self):
        bars = ascending()
        p = dt.detect(bars, CFG, '1d')
        rec = main.to_record('2330', '台積電', 'TWSE', '1d', bars, p, CFG)
        self.assertEqual(rec['阻力線'][0][0], bars[p['阻力起點']]['t'].isoformat())
        self.assertEqual(rec['支撐線'][0][0], bars[p['支撐起點']]['t'].isoformat())
        self.assertEqual(rec['阻力線'][1][0], rec['未來K線'][-1])       # line end = last empty slot
        self.assertTrue(all(t > rec['bars'][-1][0] for t in rec['未來K線']))
        self.assertEqual(rec['突破日'], bars[56]['t'].isoformat())
        json.dumps(rec)                                                 # serialisable

    def test_follow_up_first_hit(self):
        days = weekdays(date(2026, 6, 1), 4)
        series = [(days[0], 100, 101, 99, 100, 1), (days[1], 100, 104, 100, 103, 1),
                  (days[2], 103, 112, 102, 111, 1), (days[3], 111, 111, 90, 91, 1)]
        row = {'日期': days[0].isoformat(), '方向': 'up', '收盤': 100.0, '保守目標': 110.0, '失效價': 95.0}
        out = main.follow_up(series, row, 3)
        self.assertEqual((out['D1%'], out['D2%'], out['先到']), (3.0, 11.0, '目標 D2'))
        row = {**row, '方向': 'down', '保守目標': 90.0, '失效價': 102.0}
        self.assertEqual(main.follow_up(series, row, 3)['先到'], '失效 D1')


class Pipeline(unittest.TestCase):
    def test_update_writes_page_and_logs_breakout_once(self):
        bars = ascending()
        with tempfile.TemporaryDirectory() as tmp:
            h = history.History()
            for b in bars:
                h.put(b['t'], 'TWSE', {'2330': (b['o'], b['h'], b['l'], b['c'], b['v'])})
            patches = [
                mock.patch.object(history, 'PRICES', os.path.join(tmp, 'h.csv')),
                mock.patch.object(history, 'DAYS', os.path.join(tmp, 'd.csv')),
                mock.patch.object(history, 'STOCKS', os.path.join(tmp, 'k.csv')),
                mock.patch.object(main, 'SIGNALS', os.path.join(tmp, 's.csv')),
                mock.patch.object(main, 'HS_SIGNALS', os.path.join(tmp, 'hs.csv')),
                mock.patch.object(main, 'OUT', os.path.join(tmp, 'docs')),
                mock.patch('builtins.print'),
            ]
            for p in patches:
                p.start()
            try:
                h.save(400)
                history.save_stocks({'2330': ('台積電', 'TWSE')})
                self.assertEqual(main.main(['x']), 0)
                data = main.load_json('data.json', {})
                self.assertTrue(data['status']['結果'].startswith('OK'))
                ids = [r['id'] for r in data['results']]
                self.assertIn('2330-1d', ids)
                rows = main.load_signals()
                self.assertEqual([(r['代號'], r['週期'], r['方向']) for r in rows], [('2330', '1d', 'up')])
                main.main(['x'])                                     # same data: not logged twice
                self.assertEqual(len(main.load_signals()), 1)
                with open(os.path.join(tmp, 'docs', 'index.html'), encoding='utf-8') as f:
                    page = f.read()
                self.assertIn('電子股收斂三角', page)
                self.assertIn('lightweight-charts', page)
            finally:
                for p in patches:
                    p.stop()


if __name__ == '__main__':
    unittest.main()


class TrendLines(unittest.TestCase):
    def zigzag(self, start, step, amp, count, cycle=10):
        """Prices drifting by `step` a bar with swings of ±amp every `cycle` bars."""
        days = weekdays(date(2026, 1, 5), count)
        bars = []
        for i, d in enumerate(days):
            phase = (i % cycle) / cycle
            wave = amp * (1 - 4 * abs(phase - 0.5))           # triangle wave -amp..+amp
            c = start + step * i + wave
            bars.append({'t': d, 'o': c, 'h': c + 0.2, 'l': c - 0.2, 'c': c, 'v': 1000})
        return bars

    def test_falling_channel(self):
        bars = self.zigzag(200, -0.5, 8, 100)
        t = dt.trendlines(bars, CFG, '1d')
        self.assertEqual(t['狀態'], 'trend')
        self.assertEqual(t['類型名稱'], '下降通道')
        self.assertLess(t['阻力每根%'], 0)
        self.assertLess(t['目前支撐'], t['目前價'])
        self.assertGreater(t['目前阻力'], t['目前支撐'])
        sides = {s for _, _, s in t['觸碰']}
        self.assertEqual(sides, {'resistance', 'support'})

    def test_no_line_above_any_high(self):
        bars = self.zigzag(100, 0.3, 5, 100)
        t = dt.trendlines(bars, CFG, '1d')
        ra, rb = t['阻力線']
        tol = 0.6                                              # 0.5 % of price around 100-130
        self.assertTrue(all(bars[i]['h'] <= ra + rb * i + tol for i in range(t['阻力起點'], len(bars))))
        self.assertTrue(t['類型名稱'].startswith('上升'))

    def test_pinned_uses_trend_lines_without_a_triangle(self):
        bars = self.zigzag(20000, -20, 600, 120)
        with tempfile.TemporaryDirectory() as tmp:
            from idx import main as idx_main
            path = os.path.join(tmp, 'ix.csv')
            idx_main.save({'TAIEX': {b['t']: (b['o'], b['h'], b['l'], b['c'], 0) for b in bars}, 'TX': {}}, path)
            pins = main.pinned(CFG, path)
        rec = pins[0]['1d']
        self.assertEqual((rec['狀態'], rec['狀態名稱']), ('trend', '近期趨勢線'))
        self.assertEqual(len(rec['未來K線']), CFG['趨勢線_延伸根數']['1d'])
        self.assertEqual(rec['阻力線'][1][0], rec['未來K線'][-1])
        json.dumps(rec)
