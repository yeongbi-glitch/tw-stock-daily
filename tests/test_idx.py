"""Offline checks for idx/ and the pinned charts of tri/ (no network).   python -m unittest tests.test_idx -v"""
import os
import tempfile
import unittest
from datetime import date, timedelta
from unittest import mock

from idx import fetch
from idx import main as idx_main
from tri import main as tri_main

# answers as the real sites returned them (shortened)
TAIEX_JS = {'stat': 'OK', 'title': '115年11月 發行量加權股價指數歷史資料', 'date': '20261101',
            'fields': ['日期', '開盤指數', '最高指數', '最低指數', '收盤指數'],
            'data': [['115/11/02', '45,034.53', '45,156.17', '44,399.10', '44,920.14'],
                     ['115/11/03', '44,481.59', '44,614.64', '43,191.58', '43,307.54']]}

TAIFEX_CSV = '\n'.join([
    '交易日期,契約,到期月份(週別),開盤價,最高價,最低價,收盤價,漲跌價,漲跌%,成交量,結算價,未沖銷契約數,最後最佳買價,最後最佳賣價,歷史最高價,歷史最低價,是否因訊息面暫停交易,交易時段,價差對單式委託成交量',
    '2026/11/24,TX,202612  ,40124,40324,39966,40324,3665,10.00%,18862,40324,131335,40324,-,50560,27382,,一般,,',
    '2026/11/24,TX,202612  ,36671,40324,36280,39829,3170,8.65%,92939,-,-,39829,39845,50560,27382,,盤後,,',
    '2026/11/24,TX,202701  ,40253,40464,40253,40464,3678,10.00%,1615,40464,1994,40464,-,47604,33839,,一般,,',
    '2026/11/24,TX,202612W4,40100,40300,39900,40300,3600,9.9%,5000,-,-,-,-,-,-,,一般,,',
    '2026/11/25,TX,202612  ,38450,38890,36500,38062,-2262,-5.61%,125455,38123,131341,38049,38062,50560,27382,,一般,,',
    '2026/11/25,TX,202612  ,40772,40900,37730,38482,-1842,-4.57%,95642,-,-,38483,38487,50560,27382,,盤後,,',
    '2026/11/26,TX,202612  ,-,-,-,-,-,-,0,-,-,-,-,50560,27382,,一般,,',
    '2026/11/26,TX,202612  ,37868,38397,35933,38397,274,0.72%,79451,-,-,38345,38397,50560,27382,,盤後,,',
])


class Parsers(unittest.TestCase):
    def test_taiex(self):
        bars = fetch.parse_taiex(TAIEX_JS)
        self.assertEqual(bars[date(2026, 11, 2)], (45034.53, 45156.17, 44399.10, 44920.14, 0))
        self.assertEqual(len(bars), 2)
        with self.assertRaises(fetch.FetchError):
            fetch.parse_taiex({'stat': '很抱歉，沒有符合條件的資料!'})

    def test_taiex_tables_layout(self):
        js = {'stat': 'OK', 'tables': [{'fields': TAIEX_JS['fields'], 'data': TAIEX_JS['data']}]}
        self.assertEqual(len(fetch.parse_taiex(js)), 2)

    def test_tx_full_day(self):
        bars = fetch.parse_taifex(TAIFEX_CSV)
        # 11/24: near month 202612 (most day volume; weekly W4 ignored); open from the night before,
        # high / low across both sessions, close from the day session, volume summed
        self.assertEqual(bars[date(2026, 11, 24)], (36671, 40324, 36280, 40324, 18862 + 92939))
        self.assertEqual(bars[date(2026, 11, 25)], (40772, 40900, 36500, 38062, 125455 + 95642))
        self.assertNotIn(date(2026, 11, 26), bars)            # no day session yet: no bar

    def test_tx_bad_answer(self):
        with self.assertRaises(fetch.FetchError):
            fetch.parse_taifex('<html>查無資料</html>')


class History(unittest.TestCase):
    def test_months(self):
        today = date(2026, 12, 5)
        self.assertEqual(idx_main.month_starts(today, 3), [date(2026, 10, 1), date(2026, 11, 1), date(2026, 12, 1)])
        self.assertEqual(len(idx_main.months_to_fetch({}, today)), idx_main.BACKFILL_MONTHS)
        full = {date(2026, 1, 1) + timedelta(days=i): (1, 1, 1, 1, 0) for i in range(idx_main.KEEP_DAYS)}
        self.assertEqual(idx_main.months_to_fetch(full, today), [date(2026, 11, 1), date(2026, 12, 1)])
        self.assertEqual(idx_main.months_to_fetch(full, date(2026, 12, 20)), [date(2026, 12, 1)])
        self.assertEqual(idx_main.month_end(date(2026, 12, 1)), date(2026, 12, 31))

    def test_update_keeps_old_data_when_a_source_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'ix.csv')
            with mock.patch.object(idx_main, 'PATH', path), mock.patch('builtins.print'):
                idx_main.save({'TAIEX': {date(2026, 10, 1): (1.0, 2.0, 0.5, 1.5, 0)}, 'TX': {}})
                with mock.patch.object(fetch, 'fetch_taiex_month', side_effect=fetch.FetchError('down')), \
                     mock.patch.object(fetch, 'fetch_tx_month', return_value={date(2026, 12, 1): (5.0, 6.0, 4.0, 5.5, 9)}):
                    idx_main.update(date(2026, 12, 2))
                h = idx_main.load()
                self.assertEqual(h['TAIEX'], {date(2026, 10, 1): (1.0, 2.0, 0.5, 1.5, 0)})
                self.assertEqual(h['TX'][date(2026, 12, 1)], (5.0, 6.0, 4.0, 5.5, 9))
                self.assertEqual(idx_main.series('TX')[0][0], date(2026, 12, 1))


class Pinned(unittest.TestCase):
    def test_pinned_charts_with_and_without_triangle(self):
        from tests.test_tri import ascending                   # a known ascending-triangle breakout
        tri_bars = ascending()
        flat_days = [tri_bars[0]['t'] + timedelta(days=i) for i in range(70)]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'ix.csv')
            idx_main.save({'TAIEX': {b['t']: (b['o'] * 400, b['h'] * 400, b['l'] * 400, b['c'] * 400, 0) for b in tri_bars},
                           'TX': {d: (100.0 + i, 101.0 + i, 99.0 + i, 100.5 + i, 10) for i, d in enumerate(flat_days)}},
                          path)
            pins = tri_main.pinned(tri_main.load_config(), path)
        self.assertEqual([p['代號'] for p in pins], ['TAIEX', 'TX'])
        self.assertEqual(pins[0]['1d']['狀態'], 'breakout_up')         # triangle found: lines drawn
        self.assertTrue(pins[0]['1d']['阻力線'])
        self.assertIsNone(pins[1]['1d']['狀態'])                        # steady trend: K lines only
        self.assertEqual(pins[1]['1d']['狀態名稱'], '目前沒有收斂三角')
        self.assertEqual(len(pins[1]['1d']['bars']), 70)
        self.assertEqual(pins[1]['1w']['週期'], '1w')


if __name__ == '__main__':
    unittest.main()
