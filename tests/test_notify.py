"""Offline checks for common/notify.py (no network).   python -m unittest tests.test_notify -v"""
import csv
import json
import os
import tempfile
import unittest
import urllib.error
from datetime import datetime
from unittest import mock

from brk import main as brk_main
from common import notify
from scr import main as scr_main

CFG = notify.load_config()
DAY = '2026-12-07'
NOW = datetime(2026, 12, 7, 15, 40, tzinfo=notify.TW)
LATE = datetime(2026, 12, 7, 16, 35, tzinfo=notify.TW)

OP_HEAD = ['日期', '成交價', '漲跌', '外資淨部位', '低區間', '高區間', '強化版方向', '最低', 'K值', 'D值',
           'MA5', 'MA10', 'MA20']
BRK_TODAY = {'日期': DAY, '代號': '3029', '名稱': '零壹', '市場': 'TWSE', '收盤': 152.0, '突破價': 151.5,
             '停損%': -0.33, '壓力': 172.57, '壓力說明': '創高', '壓力%': 13.53, '報酬風險比': 41.14,
             '量比': 5.37, '追蹤天數': 0}
BRK_ACTIVE = {'日期': '2026-12-02', '代號': '2313', '名稱': '華通', '市場': 'TWSE', '收盤': 226.0,
              '突破價': 222.5, '追蹤天數': 3, 'D3%': -4.0, 'D3': '跌破', '量比': 3.3}


def op_row(day, close, low):
    return [day, close, '▼-100', '-96978', '38650', '39616', '偏空 ▼ (-2)', low, '64.67', '69.40',
            '40855.4', '40276.3', '40428.6']


def rev_stock(code, rank, passed, score):
    return {'股號': code, '公司名稱': f'公司{code}', '股價': 100.0, '是否通過': '☑' if passed else '☐',
            '綜合評分': score, '排名': rank, '類型': '績優', '停損': 95.0, '壓力': 110.0}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.patches = [
            mock.patch.object(brk_main, 'SIGNALS', os.path.join(t, 'b.csv')),
            mock.patch.object(brk_main, 'OUT', os.path.join(t, 'brk')),
            mock.patch.object(scr_main, 'SIGNALS', os.path.join(t, 's.csv')),
            mock.patch.object(scr_main, 'OUT', os.path.join(t, 'scr')),
            mock.patch.object(notify, 'SENT_LOG', os.path.join(t, 'sent.json')),
            mock.patch.object(notify, 'OP_SIGNALS', os.path.join(t, 'op.csv')),
            mock.patch.object(notify, 'REV_STOCKS', os.path.join(t, 'stocks.json')),
            mock.patch.object(notify, 'REV_STATUS', os.path.join(t, 'rev_status.json')),
            mock.patch.object(notify, 'TRI_DATA', os.path.join(t, 'tri.json')),
            mock.patch.object(notify, 'HS_DATA', os.path.join(t, 'hs.json')),
            mock.patch('builtins.print'),
        ]
        for p in self.patches:
            p.start()
        rows = [op_row(f'2026-11-{d:02d}', '39500', '39000') for d in range(10, 30)]
        rows.append(op_row(DAY, '38887', '38847'))
        with open(notify.OP_SIGNALS, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f)
            w.writerow(OP_HEAD)
            w.writerows(rows)
        brk_main.save_signals([BRK_TODAY, BRK_ACTIVE], 5)
        brk_main.save_json('status.json', {'行情資料日': DAY, '結果': 'OK: test'})
        scr_main.save_signals([], 5)
        with open(notify.HS_DATA, 'w', encoding='utf-8') as f:
            json.dump({'results': [
                {'代號': '3609', '名稱': '三一東林', '週期名稱': '日線', '狀態': 'confirmed', '突破日': DAY,
                 '頸線趨勢名稱': '水平', '目前價': 35.6, 'TP1': 39.19, '失效價': 17.45},
                {'代號': '3054', '名稱': '立萬利', '週期名稱': '日線', '狀態': 'watchlist', '右肩確認日': DAY,
                 '頸線趨勢名稱': '水平', '目前價': 60.9, 'TP1': 75.77, '失效價': 45.0},
                {'代號': '6752', '名稱': '叡揚', '週期名稱': '日線', '狀態': 'forming'}]}, f, ensure_ascii=False)
        with open(notify.TRI_DATA, 'w', encoding='utf-8') as f:
            json.dump({'results': [
                {'代號': '3609', '名稱': '三一東林', '週期名稱': '日線', '類型名稱': '上升三角', '狀態': 'breakout_up',
                 '突破日': DAY, '目標方向': 'up', '目前價': 36.6, '保守目標': 39.82, '失效價': 25.55},
                {'代號': '3438', '名稱': '類比科', '週期名稱': '日線', '類型名稱': '下降三角', '狀態': 'forming',
                 '突破日': None, '目標方向': 'down', '目前價': 45.5, '保守目標': 32.76, '失效價': 55.0}]}, f, ensure_ascii=False)
        self.write_rev([rev_stock('2330', 2, True, 70.0), rev_stock('2059', 1, True, 75.0),
                        rev_stock('3006', None, False, 80.0), rev_stock('2317', None, False, 50.0)])

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def write_rev(self, stocks, price_day=DAY):
        with open(notify.REV_STOCKS, 'w', encoding='utf-8') as f:
            json.dump(stocks, f, ensure_ascii=False)
        with open(notify.REV_STATUS, 'w', encoding='utf-8') as f:
            json.dump({'股價資料日': price_day}, f, ensure_ascii=False)


class Content(Base):
    def test_order_and_fields(self):
        day, msgs = notify.build_messages(CFG, {'op': True, 'brk': True, 'rev': True})
        self.assertEqual(day, DAY)
        self.assertEqual(len(msgs), 3)
        title, body, _ = msgs[0]
        self.assertEqual(title, '台股盤後 12/07｜偏空 ▼ (-2)｜突破 1')
        order = ['強化方向：偏空 ▼ (-2)', '外資期貨淨部位：-96,978', '高低區間：38,650～39,616',
                 'K/D：64.7 / 69.4', 'MA5/10/20：40,855 / 40,276 / 40,429', '支撐：38,650（低區間）',
                 '【電子股突破】1 檔', '3029 零壹 152.00｜停損 151.50(-0.3%)', '【突破追蹤中】1 檔',
                 '12/02 2313 華通 D3 -4.0% 跌破']
        order.append('【技術篩選】突破型 0・回測型 0')      # 推播技術篩選 = true in notify.json
        positions = [body.index(x) for x in order]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn('不完整', body)
        # message 2: chart patterns
        title2, body2, _ = msgs[1]
        self.assertEqual(title2, '型態偵測 12/07')
        order2 = ['【三角收斂】今天突破 1・收斂中 1', '日 3609 三一東林 上升↑ 36.60｜保守目標 39.82｜失效 25.55',
                  '【頭肩底】今天突破 1・今天確認右肩 1（形成中 1・已確認 1・已突破 1）',
                  '突破 日 3609 三一東林 頸線水平 35.60｜TP1 39.19｜失效 17.45',
                  '右肩 日 3054 立萬利 頸線水平 60.90｜TP1 75.77｜失效 45.00']
        positions = [body2.index(x) for x in order2]
        self.assertEqual(positions, sorted(positions))
        _, msgs = notify.build_messages({**CFG, '推播技術篩選': False})
        self.assertNotIn('技術篩選', msgs[0][1])

    def test_watch_list_order(self):
        _, msgs = notify.build_messages(CFG)
        title, body, _ = msgs[2]
        self.assertEqual(title, '月營收選股 12/07：通過 2／4')
        lines = [ln for ln in body.split('\n') if ln[:1].isdigit()]
        self.assertEqual([ln.split()[1] for ln in lines], ['2059', '2330', '3006', '2317'])
        self.assertIn('1. 2059 公司2059 100.0 ☑75.0 績優｜損 95.0 壓 110.0', lines[0])

    def test_long_watch_list_is_split(self):
        self.write_rev([rev_stock(str(1000 + i), i + 1, True, 90 - i / 10) for i in range(150)], '2026-12-04')
        msgs = notify.rev_messages(DAY)
        self.assertGreater(len(msgs), 1)
        self.assertTrue(msgs[0][0].endswith(f'（1/{len(msgs)}）'))
        for _, body in msgs:
            self.assertLessEqual(len(body.encode('utf-8')), notify.MAX_BYTES)
            self.assertIn('今天的還沒更新', body)
        total = sum(len([ln for ln in b.split('\n') if ln[:1].isdigit()]) for _, b in msgs)
        self.assertEqual(total, 150)

    def test_support_uses_previous_lows(self):
        rows = [{'成交價': '100', '低區間': '120', '高區間': '130', 'MA5': '101', 'MA10': '102', 'MA20': '103',
                 '最低': str(90 + i)} for i in range(25)]
        rows[-1]['最低'] = '99'                            # today's low is not a support
        self.assertEqual(notify.op_support(rows), (90 + 4, '前20日低'))

    def test_missing_pages_are_noted(self):
        _, msgs = notify.build_messages(CFG, {'op': True, 'brk': False, 'rev': False})
        self.assertTrue(msgs[0][1].startswith('（突破、月營收 今天的資料還不完整）'))


class FakeResponse:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class Daily(Base):
    def run_daily(self, done, now):
        sent = []

        def fake_urlopen(req, timeout):
            sent.append(json.loads(req.data.decode('utf-8')))
            return FakeResponse()

        with mock.patch.object(notify, 'pages_done', lambda today: done), \
             mock.patch('urllib.request.urlopen', fake_urlopen):
            reason = notify.daily(CFG, now)
        return reason, sent

    def test_sends_once_when_all_pages_done(self):
        reason, sent = self.run_daily({'op': True, 'brk': True, 'rev': True}, NOW)
        self.assertEqual(reason, 'sent 3 message(s)')
        self.assertEqual([m['title'][:4] for m in sent], ['台股盤後', '型態偵測', '月營收選'])
        self.assertEqual(sent[0]['topic'], CFG['ntfy主題'])
        self.assertEqual([a['label'] for a in sent[0]['actions']], ['突破', '技術篩選', '結算區間'])
        self.assertEqual(sent[0]['actions'][2]['url'], CFG['網頁'] + 'opz/')
        self.assertEqual([a['label'] for a in sent[1]['actions']], ['三角收斂', '技術篩選', '結算區間'])
        self.assertEqual([a['label'] for a in sent[2]['actions']], ['月營收', '突破', '結算區間'])
        self.assertTrue(all(len(m['actions']) <= 3 for m in sent))     # ntfy limit
        self.assertEqual(sent[0]['click'], CFG['網頁'])        # tapping opens the 台指期 page
        reason, sent = self.run_daily({'op': True, 'brk': True, 'rev': True}, NOW)
        self.assertTrue(reason.startswith('already sent'))
        self.assertEqual(sent, [])

    def test_waits_then_sends_after_deadline(self):
        reason, sent = self.run_daily({'op': True, 'brk': True, 'rev': False}, NOW)
        self.assertTrue(reason.startswith('waiting'))
        self.assertEqual(sent, [])
        reason, sent = self.run_daily({'op': True, 'brk': True, 'rev': False}, LATE)
        self.assertEqual(len(sent), 3)
        self.assertIn('月營收 今天的資料還不完整', sent[0]['message'])

    def test_no_trading_day_sends_nothing(self):
        reason, sent = self.run_daily({'op': False, 'brk': False, 'rev': False},
                                      datetime(2026, 12, 8, 16, 40, tzinfo=notify.TW))
        self.assertTrue(reason.startswith('no data for 2026-12-08'))
        self.assertEqual(sent, [])

    def test_failed_send_is_retried_next_run(self):
        def broken(req, timeout):
            raise urllib.error.URLError('offline')

        with mock.patch.object(notify, 'pages_done', lambda today: {'op': True, 'brk': True, 'rev': True}), \
             mock.patch('urllib.request.urlopen', broken):
            self.assertEqual(notify.daily(CFG, NOW), 'send failed, the next run retries')
        self.assertFalse(notify.already_sent(DAY))

    def test_main_never_fails(self):
        with mock.patch.object(notify, 'daily', lambda cfg: 'x'):
            self.assertEqual(notify.main(['x', 'daily']), 0)


if __name__ == '__main__':
    unittest.main()
