"""Offline checks for 停損／壓力 on the watch list (rev/).   python -m unittest tests.test_rev_levels -v"""
import json
import os
import unittest
from datetime import datetime

from rev import report, screen

CFG_PATH = os.path.join(os.path.dirname(__file__), '..', 'rev', 'config.json')
with open(CFG_PATH, encoding='utf-8') as f:
    CFG = json.load(f)


def rec(day, close, high=None, low=None, spread=0.0):
    """One FinMind TaiwanStockPrice record (only the fields apply_prices reads)."""
    return {'date': f'2026-01-{day:02d}' if day < 32 else f'2026-02-{day - 31:02d}',
            'close': close, 'max': close + 2 if high is None else high,
            'min': close - 2 if low is None else low, 'spread': spread}


class ApplyPrices(unittest.TestCase):
    def test_split_adjusts_highs_too(self):
        # 30 days at 200 (high 202), then a 1:2 split: close 100 with spread 0 -> factor 0.5
        records = [rec(d, 200.0) for d in range(1, 31)] + [rec(d, 100.0, spread=0.0) for d in range(31, 41)]
        row = {}
        screen.apply_prices(records, row, {}, CFG)
        self.assertEqual(row['股價'], 100.0)
        # old high 202 -> 101 after the split, so it is the pressure (not a false 202)
        self.assertEqual(row['壓力'], 102.0)          # post-split highs are 102 (close + 2)
        self.assertTrue(row['壓力說明'].endswith('日高'))
        self.assertEqual(row['停損'], 98.0)           # 20-day low (close - 2); MA60 not available yet
        self.assertEqual(row['停損說明'], '20日低')

    def test_missing_high_low_fall_back_to_close(self):
        records = [{'date': f'2026-01-{d:02d}', 'close': 50.0 + d, 'spread': 1.0} for d in range(1, 26)]
        row = {}
        screen.apply_prices(records, row, {}, CFG)
        self.assertEqual(row['股價'], 75.0)
        self.assertEqual(row['壓力說明'], '創高')     # rising every day: nothing above
        self.assertEqual((row['停損'], row['停損說明']), (73.0, '2ATR'))   # 75 - 2 x ATR(1); 20-day low 56 is farther

    def test_no_records(self):
        row = {}
        screen.apply_prices([], row, {}, CFG)
        self.assertEqual(row, {})


class Card(unittest.TestCase):
    def test_old_rows_without_new_columns_still_render(self):
        row = dict.fromkeys([c for c in screen.COLUMNS if c not in
                             ('停損', '停損說明', '停損%', '壓力', '壓力說明', '壓力%', '報酬風險比')])
        row.update({'股號': '2330', '公司名稱': '台積電'})
        html = report.render([row], [], {}, {}, CFG, datetime(2026, 12, 7))
        self.assertIn('停損 –', html)

    def test_card_shows_levels(self):
        row = dict.fromkeys(screen.COLUMNS)
        row.update({'股號': '2330', '公司名稱': '台積電', '股價': 1000.0, '停損': 950.0, '停損說明': 'MA60',
                    '停損%': -5.0, '壓力': 1100.0, '壓力說明': '120日高', '壓力%': 10.0, '報酬風險比': 2.0})
        html = report.stock_card(row)
        self.assertIn('950.00（MA60 -5.0%）', html)
        self.assertIn('1,100.00（120日高 +10.0%）', html)
        self.assertIn('<span class="up">2.00</span>', html)


if __name__ == '__main__':
    unittest.main()
