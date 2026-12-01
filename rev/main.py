"""Monthly-revenue screening job (Python port of 月營收調查表.xlsm).

  python -m rev.main            # full update: 選股表 + ETF配息 + 周轉率, then rebuild the page
  python -m rev.main turnover   # 周轉率 only
  python -m rev.main build      # rebuild the page from the saved data (after editing config.json)

A fatal source failure keeps the previous data files, exactly like the Excel version kept the
previous table; the page then shows the failure in its status line.
"""
import csv
import json
import os
import sys
from datetime import datetime, timedelta, timezone

from . import etf, net, report, screen, turnover

ROOT = os.path.join(os.path.dirname(__file__), '..')
OUT = os.path.join(ROOT, 'docs', 'rev')
CONFIG = os.path.join(os.path.dirname(__file__), 'config.json')
LOG = os.path.join(ROOT, 'data', 'rev_log.csv')
LOG_KEEP_ROWS = 1000
TW = timezone(timedelta(hours=8))


def path(name):
    return os.path.join(OUT, name)


def load_json(name, default):
    try:
        with open(path(name), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(name, data):
    os.makedirs(OUT, exist_ok=True)
    with open(path(name), 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def save_csv(name, headers, rows):
    os.makedirs(OUT, exist_ok=True)
    with open(path(name), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(headers)
        w.writerows([['' if v is None else v for v in r] for r in rows])


def append_log(now):
    rows = []
    if os.path.exists(LOG):
        with open(LOG, encoding='utf-8-sig', newline='') as f:
            rows = list(csv.reader(f))[1:]
    stamp = now.strftime('%Y-%m-%d %H:%M:%S')
    rows += [[stamp, level, msg] for level, msg in net.Stats.log]
    rows = rows[-LOG_KEEP_ROWS:]
    with open(LOG, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['時間', '等級', '訊息'])
        w.writerows(rows)


class NameLookup:
    """Stock / ETF name: TWSE quotes -> TPEx quotes -> FinMind list, each downloaded once."""

    def __init__(self):
        self.index, self.loaded = {}, set()

    def _load(self, source):
        self.loaded.add(source)
        if source == 'tw':
            recs, ck, nk = net.try_fetch_bulk(turnover.URL_TW_QUOTES), 'Code', 'Name'
        elif source == 'otc':
            recs, ck, nk = net.try_fetch_bulk(turnover.URL_OTC_QUOTES), 'SecuritiesCompanyCode', 'CompanyName'
        else:
            recs, ck, nk = net.finmind_all('TaiwanStockInfo'), 'stock_id', 'stock_name'
        for r in recs or []:
            code, name = str(r.get(ck, '')).strip().upper(), str(r.get(nk, '')).strip()
            if code and name:
                self.index.setdefault(code, name)

    def __call__(self, code):
        for source in ('tw', 'otc', 'finmind'):
            if code in self.index:
                break
            if source not in self.loaded:
                self._load(source)
        return self.index.get(code, '')


def update(only_turnover=False):
    now = datetime.now(TW)
    today = now.date()
    with open(CONFIG, encoding='utf-8') as f:
        cfg = json.load(f)
    status = load_json('status.json', {})
    status['上次執行'] = now.strftime('%Y-%m-%d %H:%M:%S')

    if not only_turnover:
        try:
            previous = {r['股號']: r.get('公司名稱') for r in load_json('stocks.json', [])}
            rows = screen.build_table(cfg, today, previous)
            funds = etf.load_funds(cfg, today, NameLookup())
            screen.apply_formulas(rows, cfg)

            save_json('stocks.json', rows)
            save_csv('stocks.csv', screen.COLUMNS, [[r[c] for c in screen.COLUMNS] for r in rows])
            blocks = etf.table(funds, today)
            save_json('etf.json', blocks)
            etf_rows = []
            for title, labels, rws in blocks:
                for r in rws:
                    etf_rows.append([title, r['code'], r['name'], r['note'], r['price'], r['year_total'], r['yield']]
                                    + [f'{lab}:{v:g}' for lab, v in zip(labels, r['periods']) if v])
            save_csv('etf.csv', ['類別', '股號', '名稱', '說明', '股價', '近12月配息', '近12月殖利率', '各期配息'],
                     etf_rows)

            S = screen.Status
            status.update({'上次成功': status['上次執行'], '月營收資料月': S.revenue_month,
                           '本益比資料日': S.pe_date, '股價資料日': S.price_date, '法人資料日': S.chip_date,
                           '最新財報季': S.report_quarter, '處理檔數': len(rows)})
            summary = f'處理 {len(rows)} 檔、ETF {len(funds)} 檔，FinMind 請求 {net.Stats.requests} 次'
            if net.Stats.failures:
                summary = f'PARTIAL: {summary}，{net.Stats.failures} 筆失敗（見 data/rev_log.csv）'
            else:
                summary = 'OK: ' + summary
            status['結果'] = summary
            net.log('INFO', summary)
        except net.FatalError as e:
            status['結果'] = f'FAIL: {e}（表格維持上次內容）'
            net.log('ERROR', status['結果'])

    t = turnover.run(today)
    if t['rows'] is not None:
        save_json('turnover.json', {'note': t['note'], 'rows': t['rows']})
        save_csv('turnover.csv', turnover.HEADERS, t['rows'])
    status['周轉率'] = t['status']
    net.log('INFO' if t['status'].startswith('OK') else 'WARN', '周轉率 ' + t['status'])

    save_json('status.json', status)
    append_log(now)
    build()


def build():
    with open(CONFIG, encoding='utf-8') as f:
        cfg = json.load(f)
    rows = load_json('stocks.json', [])
    if rows:
        screen.apply_formulas(rows, cfg)          # thresholds may have changed in config.json
    html = report.render(rows, load_json('etf.json', []), load_json('turnover.json', {}),
                         load_json('status.json', {}), cfg, datetime.now(TW))
    os.makedirs(OUT, exist_ok=True)
    with open(path('index.html'), 'w', encoding='utf-8') as f:
        f.write(html)
    print(f'built docs/rev/index.html ({len(rows)} stocks)')


def main(argv):
    cmd = argv[1] if len(argv) > 1 else 'update'
    if cmd == 'update':
        update()
    elif cmd == 'turnover':
        update(only_turnover=True)
    elif cmd == 'build':
        build()
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
