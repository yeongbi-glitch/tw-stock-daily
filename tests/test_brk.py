"""Offline checks for brk/ (no network).   python -m unittest tests.test_brk -v"""
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

from brk import history, main, market, signals

CFG = main.load_config()


def weekdays(start, count):
    out, d = [], start
    while len(out) < count:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


DAYS = weekdays(date(2026, 9, 1), 40)
BO = 25                                        # breakout on DAYS[25]


def path_of(code, after):
    """Flat at 100 (high 101, 1000 lots), DAYS[BO] closes 110 on 3000 lots, then `after` closes."""
    bars = {}
    for i, d in enumerate(DAYS):
        c, v = 100.0, 1000
        if i == BO:
            c, v = 110.0, 3000
        elif BO < i <= BO + len(after):
            c = after[i - BO - 1]
        elif i > BO + len(after) and after:
            c = after[-1]
        bars[d] = (c, c + 1, c - 1, c, v)
    return bars


PRICES = {'2330': path_of('2330', [112, 113, 111, 115, 116]),     # holds
          '3105': path_of('3105', [105, 100, 99, 98, 97])}        # falls back
STOCKS = {'2330': ('台積電', 'TWSE'), '3105': ('穩懋', 'TPEX')}


def fake_prices(day, stocks):
    if day not in DAYS:
        return {}, {}
    tw = {c: PRICES[c][day] for c, (_, m) in stocks.items() if m == 'TWSE'}
    otc = {c: PRICES[c][day] for c, (_, m) in stocks.items() if m == 'TPEX'}
    return tw, otc


class Rules(unittest.TestCase):
    def setUp(self):
        self.h = history.History()
        for d in DAYS:
            tw, otc = fake_prices(d, STOCKS)
            self.h.put(d, 'TWSE', tw)
            self.h.put(d, 'TPEX', otc)

    def bars(self, code):
        return {d: self.h.bars[d][code] for d in DAYS}

    def test_breakout_found(self):
        hit = signals.detect(self.bars('2330'), DAYS, DAYS[BO], CFG)
        self.assertEqual(hit['突破價'], 101.0)
        self.assertEqual(hit['量比'], 3.0)

    def test_no_breakout_inside_range(self):
        self.assertIsNone(signals.detect(self.bars('2330'), DAYS, DAYS[BO - 1], CFG))

    def test_volume_required(self):
        b = self.bars('2330')
        o, h, l, c, _ = b[DAYS[BO]]
        b[DAYS[BO]] = (o, h, l, c, 1500)
        self.assertIsNone(signals.detect(b, DAYS, DAYS[BO], CFG))

    def test_suspended_day_in_window(self):
        b = self.bars('2330')
        del b[DAYS[BO - 3]]
        self.assertIsNone(signals.detect(b, DAYS, DAYS[BO], CFG))

    def test_trust_filter(self):
        scan = lambda trust, ok: signals.scan_day(DAYS[BO], STOCKS, self.h, trust, ok, CFG)
        self.assertEqual(len(scan({'2330': 5, '3105': 5}, {'TWSE': True, 'TPEX': True})), 2)
        self.assertEqual([r['代號'] for r in scan({'2330': 5}, {'TWSE': True, 'TPEX': True})], ['2330'])
        rows = scan({}, {'TWSE': False, 'TPEX': False})         # missing data -> condition skipped
        self.assertEqual(len(rows), 2)
        self.assertIsNone(rows[0]['投信(張)'])

    def test_follow_up(self):
        t = signals.follow_up(self.h.series('2330'), DAYS[BO], 110.0, 101.0, 5)
        self.assertEqual((t['追蹤天數'], t['狀態'], t['D1%']), (5, '有效突破', 1.82))
        t = signals.follow_up(self.h.series('3105'), DAYS[BO], 110.0, 101.0, 5)
        self.assertEqual((t['D2'], t['狀態']), ('跌破', '假突破'))


class Parsers(unittest.TestCase):
    def test_twse_day_page(self):
        js = {'stat': 'OK', 'date': '20261201', 'tables': [
            {'title': '價格指數', 'fields': ['指數', '收盤指數'], 'data': [['發行量加權', '1']]},
            {'title': '每日收盤行情', 'fields': ['證券代號', '證券名稱', '成交股數', '成交筆數', '成交金額',
                                            '開盤價', '最高價', '最低價', '收盤價', '漲跌(+/-)'],
             'data': [['2330', '台積電', '30,123,456', '1', '1', '1,000.00', '1,010.00', '995.00', '1,005.00', '+'],
                      ['2303', '聯電', '0', '0', '0', '--', '--', '--', '--', '']]}]}
        self.assertEqual(market.parse_day_page(js, {'2330', '2303'}),
                         {'2330': (1000.0, 1010.0, 995.0, 1005.0, 30123)})

    def test_tpex_day_page(self):
        js = {'stat': 'ok', 'date': '20261201', 'tables': [
            {'fields': ['代號', '名稱', '收盤 ', '漲跌', '開盤 ', '最高 ', '最低', '均價 ', '成交股數  '],
             'data': [['3105', '穩懋', '150.5', '+1', '149', '151', '148', '150', '5,000,000']]}]}
        self.assertEqual(market.parse_day_page(js, {'3105'}), {'3105': (149.0, 151.0, 148.0, 150.5, 5000)})


class Pipeline(unittest.TestCase):
    """Run the daily update day by day on fake downloads; D1..D5 must fill in one per run."""

    def test_daily_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            patches = [
                mock.patch.object(history, 'PRICES', os.path.join(tmp, 'h.csv')),
                mock.patch.object(history, 'DAYS', os.path.join(tmp, 'd.csv')),
                mock.patch.object(main, 'SIGNALS', os.path.join(tmp, 's.csv')),
                mock.patch.object(main, 'OUT', os.path.join(tmp, 'docs')),
                mock.patch.object(market, 'electronics', lambda cfg: STOCKS),
                mock.patch.object(market, 'prices_of_day', fake_prices),
                mock.patch.object(market, 'trust_of_day', lambda d: ({'2330': 300, '3105': 20}, True, True)),
            ]
            for p in patches:
                p.start()
            try:
                for i in range(BO - 2, BO + 7):
                    day = DAYS[i]
                    with mock.patch.object(main, 'last_wanted_day', lambda now, d=day: d), \
                         mock.patch('builtins.print'):
                        main.update()
                    rows = {r['代號']: r for r in main.load_signals()}
                    if i == BO + 2:
                        self.assertEqual(rows['2330']['追蹤天數'], 2)
                        self.assertEqual(rows['2330']['狀態'], '追蹤中 D2')
                with mock.patch('builtins.print'):
                    main.update()                     # same day again: nothing duplicated
                rows = main.load_signals()
                self.assertEqual(len(rows), 2)
                status = {r['代號']: r['狀態'] for r in rows}
                self.assertEqual(status, {'2330': '有效突破', '3105': '假突破'})
                with open(os.path.join(tmp, 'docs', 'index.html'), encoding='utf-8') as f:
                    html = f.read()
                self.assertIn('有效突破', html)
            finally:
                for p in patches:
                    p.stop()

    def test_rescan_all(self):
        """One rescan run on a full history finds the old breakout already tracked to D5."""
        with tempfile.TemporaryDirectory() as tmp:
            patches = [
                mock.patch.object(history, 'PRICES', os.path.join(tmp, 'h.csv')),
                mock.patch.object(history, 'DAYS', os.path.join(tmp, 'd.csv')),
                mock.patch.object(main, 'SIGNALS', os.path.join(tmp, 's.csv')),
                mock.patch.object(main, 'OUT', os.path.join(tmp, 'docs')),
                mock.patch.object(market, 'electronics', lambda cfg: STOCKS),
                mock.patch.object(market, 'prices_of_day', fake_prices),
                mock.patch.object(market, 'trust_of_day', lambda d: ({'2330': 300, '3105': 20}, True, True)),
                mock.patch.object(main, 'last_wanted_day', lambda now: DAYS[-1]),
                mock.patch('builtins.print'),
            ]
            for p in patches:
                p.start()
            try:
                self.assertEqual(main.main(['x', 'rescan']), 0)
                rows = main.load_signals()
                self.assertEqual({r['代號']: r['狀態'] for r in rows}, {'2330': '有效突破', '3105': '假突破'})
                self.assertIn('重掃', main.load_json('status.json', {})['結果'])
                main.main(['x', 'rescan'])               # repeatable
                self.assertEqual(len(main.load_signals()), 2)
            finally:
                for p in patches:
                    p.stop()


if __name__ == '__main__':
    unittest.main()
