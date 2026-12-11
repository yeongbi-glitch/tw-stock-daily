"""結算區間（opz）：模型計算、資料解析、每日流程。全部離線。"""
import os
import tempfile
import unittest
from datetime import date

from opz import fetch, main, model as oz


# ------------------------------------------------------------------ 合成資料
def opt_csv(days, contract='202612F2', expiry='20261211', spot=39000):
    """每天一組履約價：Call 牆 39500、Put 牆 38500，權利金以距離粗估。"""
    lines = ['交易日期,契約,到期月份(週別),履約價,買賣權,收盤價,結算價,未沖銷契約數,交易時段,契約到期日']
    for d in days:
        for k in range(38000, 40001, 100):
            c_oi = 3000 if k == 39500 else 100
            p_oi = 2500 if k == 38500 else 100
            c_px = max(spot - k, 0) + 20
            p_px = max(k - spot, 0) + 20
            lines.append(f'{d:%Y/%m/%d},TXO,{contract}  ,{k}.0000,買權,{c_px},{c_px},{c_oi},一般,{expiry}')
            lines.append(f'{d:%Y/%m/%d},TXO,{contract}  ,{k}.0000,賣權,{p_px},{p_px},{p_oi},一般,{expiry}')
            lines.append(f'{d:%Y/%m/%d},TXO,{contract}  ,{k}.0000,買權,1,-,1,盤後,{expiry}')
    return '\n'.join(lines)


def fut_csv(bars):
    """bars: [(date, close, oi)]。"""
    lines = ['交易日期,契約,到期月份(週別),開盤價,最高價,最低價,收盤價,成交量,結算價,未沖銷契約數,交易時段']
    for d, c, oi in bars:
        lines.append(f'{d:%Y/%m/%d},TX,202612  ,{c},{c + 100},{c - 100},{c},90000,{c},{oi},一般')
        lines.append(f'{d:%Y/%m/%d},TX,202612/202701,1,1,1,1,10,1,0,一般')
    return '\n'.join(lines)


def tick_csv(prices):
    lines = ['成交日期,商品代號,到期月份(週別),成交時間,成交價格,成交數量(B+S)']
    for i, p in enumerate(prices):
        lines.append(f'20261210,TX     ,202612     ,{90000 + i:06d},{p},4')
    return '\n'.join(lines)


# ------------------------------------------------------------------ 模型
class TestModel(unittest.TestCase):
    def chain(self):
        S = oz.Strike
        return [S(100, call_oi=0, put_oi=50, call_px=25, put_px=3),
                S(110, call_oi=10, put_oi=20, call_px=15, put_px=8),
                S(120, call_oi=40, put_oi=5, call_px=6, put_px=18),
                S(130, call_oi=60, put_oi=0, call_px=2, put_px=30)]

    def test_max_pain_by_hand(self):
        # S=100: put (10*20 + 20*5) = 300；S=110: put 10*5 = 50；S=120: call 10*10 = 100；
        # S=130: call 20*10 + 10*40 = 600
        mp, pain = oz.max_pain(self.chain())
        self.assertEqual(pain, [300, 50, 100, 600])
        self.assertEqual(mp, 110)

    def test_oi_zone_breakeven_and_near_filter(self):
        z, _, ck, ck2, pk, pk2 = oz.oi_model(self.chain())
        self.assertEqual((ck, ck2, pk, pk2), (130, 120, 100, 110))
        self.assertEqual((z.lo, z.hi), (97, 132))
        # 只看收盤 115 ± 10：Call 牆限 [115,125] → 120；Put 牆限 [105,115] → 110
        z, _, ck, _, pk, _ = oz.oi_model(self.chain(), ref=115, near=10)
        self.assertEqual((ck, pk, z.lo, z.hi), (120, 110, 102, 126))

    def test_tick_rule_and_filters(self):
        text = ('成交日期,商品代號,到期月份(週別),成交時間,成交價格,成交數量(B+S)\n'
                '20261201,TX,202612,084500,100,2\n'         # 第一筆無方向
                '20261201,TX,202612,084501,101,4\n'         # 外盤 2
                '20261201,TX,202612,084502,101,2\n'         # 平盤沿用外盤 1
                '20261201,TX,202612,084503,99,6\n'          # 內盤 3
                '20261201,TX,202612/202701,084504,5,99\n'   # 價差單
                '20261201,TX,202612,150000,1,99\n')         # 夜盤
        f = oz.parse_ticks(text)
        self.assertEqual((f.buy, f.sell), (3, 3))
        self.assertAlmostEqual(f.buy_vwap, 101)
        self.assertAlmostEqual(f.sell_vwap, 99)

    def test_regimes(self):
        y = oz.FutDay(close=100, oi=1000, high=0, low=0)
        buy = oz.Flow(buy=6, sell=4, buy_val=6 * 105, sell_val=4 * 104)
        sell = oz.Flow(buy=4, sell=6, buy_val=4 * 96, sell_val=6 * 95)
        cases = [(oz.FutDay(110, 1100, 112, 99), buy, ('new_long', 105, 130)),
                 (oz.FutDay(110, 900, 112, 99), buy, ('short_cover', 105, 112)),
                 (oz.FutDay(90, 1100, 101, 88), sell, ('new_short', 80, 95)),
                 (oz.FutDay(90, 900, 101, 88), sell, ('long_stop', 88, 95)),
                 (oz.FutDay(110, 1100, 112, 99), sell, ('mixed', 99, 112))]
        for today, flow, want in cases:
            z, r = oz.flow_model(today, y, flow, call_k=130, put_k=80, mp=97)
            self.assertEqual((r, z.lo, z.hi), want)

    def test_zone_overlap_matches_reference_image(self):
        a, b = oz.Zone(36994, 39453), oz.Zone(38680, 41000)
        o = a.intersect(b)
        self.assertEqual((o.lo, o.hi), (38680, 39453))
        self.assertAlmostEqual(o.mid, 39066.5)
        self.assertAlmostEqual(1 - o.width / a.width, 0.686, places=3)     # 原圖 68.6%
        self.assertIsNone(oz.Zone(1, 2).intersect(oz.Zone(3, 4)))
        self.assertEqual(a.miss(36000), 994)

    def test_futures_same_month_on_roll(self):
        """換月日：今天量最大的是 202612，前一天要拿 202612 比 OI，不是前一天的 202611。"""
        text = ('交易日期,契約,到期月份(週別),開盤價,最高價,最低價,收盤價,成交量,結算價,未沖銷契約數,交易時段\n'
                '2026/11/18,TX,202611,1,1,1,100,90000,1,50000,一般\n'
                '2026/11/18,TX,202612,1,1,1,101,30000,1,70000,一般\n'
                '2026/11/19,TX,202612,1,1,1,105,95000,1,80000,一般\n')
        code, today, prev = oz.futures_pair(oz.parse_futures(text), date(2026, 11, 19))
        self.assertEqual((code, today.oi - prev.oi), ('202612', 10000))


# ------------------------------------------------------------------ 下載解析
class TestFetchParsers(unittest.TestCase):
    def test_parse_fsp(self):
        page = ('<tr><td>2026/12/09</td><td>202612W2</td><td>38626</td><td>-</td></tr>'
                '<tr><td>2026/11/18</td><td>202611</td><td>40024</td><td>2453.4</td></tr>')
        got = fetch.parse_fsp(page)
        self.assertEqual(got['202612W2'], (date(2026, 12, 9), 38626.0))
        self.assertEqual(got['202611'], (date(2026, 11, 18), 40024.0))

    def test_filter_ticks(self):
        text = ('成交日期,商品代號,到期月份(週別),成交時間,成交價格,成交數量(B+S)\n'
                '20261210,TX     ,202612,090000,39000,2\n'
                '20261210,MTX    ,202612,090000,39000,2\n'
                '20261209,TX     ,202612,160000,39000,2\n')
        self.assertEqual(fetch.filter_ticks(text).count('\n'), 1)


# ------------------------------------------------------------------ 每日流程
class TestPipeline(unittest.TestCase):
    D1, D2, D3 = date(2026, 12, 8), date(2026, 12, 9), date(2026, 12, 10)

    def test_month_chunks(self):
        self.assertEqual(main.month_chunks(date(2026, 10, 29), date(2026, 12, 2)),
                         [(date(2026, 10, 29), date(2026, 10, 31)), (date(2026, 11, 1), date(2026, 11, 30)),
                          (date(2026, 12, 1), date(2026, 12, 2))])

    def test_missing_days_weekdays_only(self):
        got = main.missing_days({'2026-12-09': {}}, date(2026, 12, 10), backfill=6)
        self.assertEqual(got, [date(2026, 12, 4), date(2026, 12, 7), date(2026, 12, 8), date(2026, 12, 10)])

    def run_days(self, opt_days, tick_days, todo, end):
        opt = opt_csv(opt_days)
        fut = fut_csv([(date(2026, 12, 7), 38900, 80000), (self.D1, 39000, 81000),
                       (self.D2, 39000, 82000), (self.D3, 39050, 83000)])
        ticks = tick_csv([39000, 39010, 39020, 39010, 39030, 39040])
        rows = {}
        added, stop = main.compute_days(rows, todo, end, opt, fut,
                                        lambda d: ticks if d in tick_days else None)
        return rows, added, stop

    def test_holiday_marked_and_today_waits_for_ticks(self):
        # D2 沒有選擇權資料（休市）→ 記成休市；D3 是今天但逐筆還沒出 → 停止、不寫入
        rows, added, stop = self.run_days([self.D1, self.D3], {self.D1},
                                          [self.D1, self.D2, self.D3], self.D3)
        self.assertEqual(added, 1)
        self.assertEqual(rows['2026-12-09']['契約'], main.NO_TRADING)
        self.assertNotIn('2026-12-10', rows)
        self.assertIn('逐筆尚未公布', stop)

    def test_row_roundtrip_and_history_pick(self):
        rows, added, stop = self.run_days([self.D1, self.D2, self.D3], {self.D1, self.D2, self.D3},
                                          [self.D1, self.D2, self.D3], self.D3)
        self.assertEqual((added, stop), (3, ''))
        r = main.from_row(rows['2026-12-10'])
        self.assertEqual((r.contract, r.call_k, r.put_k), ('202612F2', 39500, 38500))
        self.assertEqual((r.oi_zone.lo, r.oi_zone.hi), (38500 - 20, 39500 + 20))    # 損益兩平：兩邊都是價外，權利金 20
        self.assertEqual(r.atm, 39000)
        self.assertEqual(r.straddle, 40)
        self.assertGreater(r.buy_ratio, 0.5)                 # 合成逐筆以上漲為主
        # 結算後：只取到期前最後一天（D3）列入歷史
        main.fill_settlements(rows, {'202612F2': (date(2026, 12, 11), 39100.0)})
        hist, lock = main.pick(rows)
        self.assertEqual([h.trade_day for h in hist], [self.D3])
        self.assertEqual(hist[0].settle, 39100)
        self.assertEqual(lock.trade_day, self.D3)

    def test_save_load_build(self):
        rows, _, _ = self.run_days([self.D1, self.D2, self.D3], {self.D1, self.D2, self.D3},
                                   [self.D1, self.D2, self.D3], self.D3)
        main.fill_settlements(rows, {'202612F2': (date(2026, 12, 11), 39100.0)})
        with tempfile.TemporaryDirectory() as tmp:
            old = main.RESULTS, main.DOCS
            main.RESULTS = os.path.join(tmp, 'data', 'opz_results.csv')
            main.DOCS = os.path.join(tmp, 'docs', 'opz')
            try:
                main.save(rows)
                self.assertEqual(set(main.load()), set(rows))
                main.build()
                page = open(os.path.join(main.DOCS, 'index.html'), encoding='utf-8').read()
                self.assertIn('下一期結算模型 · 12F2', page)
                self.assertIn('近 1 期雙模型籌碼重疊比較', page)
                self.assertIn('預期波動', page)
                self.assertIn('"資料日": "2026-12-10"',
                              open(os.path.join(main.DOCS, 'status.json'), encoding='utf-8').read())
            finally:
                main.RESULTS, main.DOCS = old


if __name__ == '__main__':
    unittest.main()
