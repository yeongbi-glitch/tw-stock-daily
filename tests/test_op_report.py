"""台指期籌碼頁：近 20 個交易日表格要有區間與外資買賣權欄位。用 repo 內的 data 離線算。"""
import re
import unittest
from datetime import datetime

from op import history, main, report, signals


class TestRecentTable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = signals.compute(history.load(), main.load_config())
        cls.html = report.render(cls.rows, main.load_config(), datetime(2026, 12, 28, 16, 0))
        cls.table = cls.html[cls.html.index('<table class="recent">'):]
        cls.table = cls.table[:cls.table.index('</table>')]

    def test_headers(self):
        for text in ('區間 低～高', '外資買權', '外資賣權'):
            self.assertIn(text, self.table)
        self.assertEqual(self.table.count('>口數<'), 2)
        self.assertEqual(self.table.count('>金額<'), 2)
        self.assertEqual(self.table.count('>成本<'), 2)

    def test_latest_row_values(self):
        last = self.rows[-1]
        first_row = re.search(r'<tr><td>(.*?)</tr>', self.table, re.S).group(0)
        self.assertIn(last['A'].strftime('%m/%d'), first_row)       # 最新一天在最上面
        self.assertIn(f'{report.fmt(last["O"])}～{report.fmt(last["P"])}', first_row)
        for col, digits in (('I', 0), ('J', 0), ('K', 1), ('L', 0), ('M', 0), ('N', 1)):
            self.assertIn(report.fmt(last[col], digits), first_row, col)

    def test_twenty_rows(self):
        self.assertEqual(self.table.count('<tr><td>'), min(report.RECENT_DAYS, len(self.rows)))


if __name__ == '__main__':
    unittest.main()
