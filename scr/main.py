"""Electronics 5-level screen (週線→趨勢→動能→量能→型態) on the breakout scan's price history.

  python -m scr.main          # scan every stored day again, follow up D1..Dn, rebuild the page
  python -m scr.main build    # rebuild the page only (after editing scr/config.json display items)

No downloads: prices come from data/brk_history.csv and the stock list from data/brk_stocks.csv,
both written by brk/ (run it first). Every run rescans the whole stored history, so a config change
takes effect on all days at once; days that already left the history window keep their old rows.
"""
import csv
import json
import os
import sys
from datetime import datetime, timedelta, timezone

from brk import signals as brk_signals
from brk.history import History, load_stocks
from common import baseline
from rev.net import log

from . import report, rules

ROOT = os.path.join(os.path.dirname(__file__), '..')
OUT = os.path.join(ROOT, 'docs', 'scr')
CONFIG = os.path.join(os.path.dirname(__file__), 'config.json')
SIGNALS = os.path.join(ROOT, 'data', 'scr_signals.csv')
TW = timezone(timedelta(hours=8))

BASE_COLUMNS = ['日期', '代號', '名稱', '市場', '型態', '收盤', '漲跌%', '量比', '成交量(張)',
                '停損', '停損說明', '停損%', '壓力', '壓力說明', '壓力%', '報酬風險比', '連續天數']
INT_COLS = {'成交量(張)', '追蹤天數', '連續天數'}
TEXT_COLS = {'日期', '代號', '名稱', '市場', '型態', '停損說明', '壓力說明', '狀態', '先到'} | \
            {f'D{k}' for k in range(1, 21)}

# follow-up wording: the level tracked here is the stop, not a breakout level
STATE_TEXT = {'有效突破': '守住停損', '假突破': '跌破停損', '震盪後站回': '跌破後站回'}


def load_config():
    with open(CONFIG, encoding='utf-8') as f:
        return json.load(f)


def load_json(name, default):
    try:
        with open(os.path.join(OUT, name), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(name, data):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name), 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def columns(n):
    return BASE_COLUMNS + brk_signals.track_columns(n)


def load_signals():
    rows = []
    if not os.path.exists(SIGNALS):
        return rows
    with open(SIGNALS, encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            row = {}
            for k, v in r.items():
                if k in TEXT_COLS:
                    row[k] = v or None
                elif v in ('', None):
                    row[k] = None
                else:
                    row[k] = int(float(v)) if k in INT_COLS else float(v)
            rows.append(row)
    return rows


def save_signals(rows, n):
    cols = columns(n)
    for path in (SIGNALS, os.path.join(OUT, 'signals.csv')):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f)
            w.writerow(cols)
            for r in rows:
                w.writerow(['' if r.get(c) is None else r[c] for c in cols])


# ------------------------------------------------------------------ scan
def scan_all(hist, stocks, cfg):
    """(rows, first_scanned_day). Every stored day of every stock is evaluated."""
    n = cfg['追蹤天數']
    rows = []
    for code, (name, market) in stocks.items():
        series = hist.series(code)
        if not series:
            continue
        for hit in rules.scan_series(series, cfg):
            row = {'代號': code, '名稱': name, '市場': market, **hit}
            row.update(brk_signals.follow_up(series, hit['日期'], hit['收盤'], hit['停損'], n, hit['壓力']))
            row['狀態'] = STATE_TEXT.get(row['狀態'], row['狀態'])
            row['日期'] = hit['日期'].isoformat()
            rows.append(row)
    return rows


def mark_streaks(rows, trade_days):
    """連續天數 = consecutive trading days the stock has been on the list (1 = 新增)."""
    index = {d.isoformat(): i for i, d in enumerate(trade_days)}
    by_code = {}
    for r in sorted(rows, key=lambda r: r['日期']):
        prev = by_code.get(r['代號'])
        i = index.get(r['日期'])
        if prev is not None and i is not None and index.get(prev['日期']) == i - 1:
            r['連續天數'] = (prev.get('連續天數') or 1) + 1
        elif r.get('連續天數') is None or i is not None:
            r['連續天數'] = 1
        by_code[r['代號']] = r


def update():
    now = datetime.now(TW)
    cfg = load_config()
    n = cfg['追蹤天數']
    status = load_json('status.json', {})
    status['上次執行'] = now.strftime('%Y-%m-%d %H:%M:%S')

    stocks = load_stocks()
    hist = History.load()
    trade_days = hist.trade_days()
    if not stocks or not trade_days:
        status['結果'] = 'FAIL: 沒有電子股清單或行情（請先執行 brk-daily）；頁面維持上次內容'
        log('ERROR', status['結果'])
        save_json('status.json', status)
        build()
        return 0

    found = scan_all(hist, stocks, cfg)
    first = trade_days[0].isoformat()
    kept = [r for r in load_signals() if r['日期'] < first]      # left the history window: keep as is
    rows = kept + found
    mark_streaks(rows, trade_days)
    rows.sort(key=lambda r: (r['日期'], r['型態'] == rules.BREAKOUT, r.get('量比') or 0), reverse=True)
    save_signals(rows, n)
    baseline.save(baseline.compute(hist, n, cfg['最低均量_張'], cfg['最低股價']), n)

    last = trade_days[-1].isoformat()
    today = [r for r in found if r['日期'] == last]
    scanned = sorted({r['日期'] for r in found})
    status.update({'行情資料日': last, '歷史交易日數': len(trade_days), '電子股檔數': len(stocks),
                   '可篩選起日': scanned[0] if scanned else '–',
                   '上次成功': status['上次執行'],
                   '結果': (f'OK: {last} 候選 {len(today)} 檔（突破 '
                            f'{sum(1 for r in today if r["型態"] == rules.BREAKOUT)}、回測 '
                            f'{sum(1 for r in today if r["型態"] == rules.PULLBACK)}），全部 {len(rows)} 筆')})
    if len(trade_days) < 150:
        status['結果'] += f'；歷史只有 {len(trade_days)} 個交易日，週線要約 150 天才開始篩（請跑 brk-daily backfill）'
    log('INFO', status['結果'])
    save_json('status.json', status)
    build()
    return 0


def build():
    cfg = load_config()
    html = report.render(load_signals(), load_json('status.json', {}), cfg, datetime.now(TW), baseline.load())
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(html)
    print('built docs/scr/index.html')


def main(argv):
    cmd = argv[1] if len(argv) > 1 else 'update'
    if cmd == 'update':
        return update()
    if cmd == 'build':
        build()
        return 0
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
