"""Electronics breakout scan with D1..D5 follow-up.

  python -m brk.main            # update: download missing days, rescan the last days, rebuild the page
  python -m brk.main backfill   # also download older days until 回補交易日 days are stored (first run)
  python -m brk.main rescan     # backfill, then scan every stored day (fills the statistics at once)
  python -m brk.main build      # rebuild the page only (after editing brk/config.json display items)

Every step is repeatable: running twice on the same day gives the same files.
A run stops downloading after 單次執行上限_分 minutes and saves what it has; the next run
(backfill / rescan / the daily update) continues from there. Institutional data are cached in
data/brk_chips.csv, so a rescan after a config change needs almost no downloads.
"""
import csv
import json
import os
import sys
import time as clock
from datetime import datetime, time, timedelta, timezone

from common import baseline
from rev.net import log

from . import market, report, signals
from .history import ChipStore, History, save_stocks

ROOT = os.path.join(os.path.dirname(__file__), '..')
OUT = os.path.join(ROOT, 'docs', 'brk')
CONFIG = os.path.join(os.path.dirname(__file__), 'config.json')
SIGNALS = os.path.join(ROOT, 'data', 'brk_signals.csv')
TW = timezone(timedelta(hours=8))
READY_AFTER = time(14, 30)          # same cut-off as op/main.py
MAX_GAP_WEEKDAYS = 15               # normal update looks back at most this many weekdays
REFILL_TPEX_DAYS = 10               # retry TPEx for recent days where only TWSE was stored
SAVE_EVERY_DAYS = 10                # write progress to disk this often while downloading
BACKFILL_HOLIDAY_RATIO = 0.1            # ~10 % extra weekdays cover market holidays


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


# ------------------------------------------------------------------ signals file
INT_COLS = {'成交量(張)', '外資(張)', '投信(張)', '追蹤天數'}
TEXT_COLS = {'日期', '代號', '名稱', '市場', '狀態', '壓力說明', '先到'} | {f'D{k}' for k in range(1, 21)}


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
    cols = signals.COLUMNS + signals.track_columns(n)
    for path in (SIGNALS, os.path.join(OUT, 'signals.csv')):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f)
            w.writerow(cols)
            for r in rows:
                w.writerow(['' if r.get(c) is None else r[c] for c in cols])


def fill_levels(rows, hist, cfg, n):
    """Follow-up for rows still being tracked; 停損／壓力 and 先到 for rows saved before that feature."""
    for r in rows:
        missing_levels = r.get('壓力說明') is None
        if (r.get('追蹤天數') or 0) >= n and r.get('先到') is not None and not missing_levels:
            continue
        series = hist.series(r['代號'])
        if not series:
            continue
        day = datetime.strptime(r['日期'], '%Y-%m-%d').date()
        if missing_levels and any(s[0] == day for s in series):
            r.update(signals.levels_for(series, day, r['突破價'], cfg))
        r.update(signals.follow_up(series, day, r['收盤'], r['突破價'], n, r.get('壓力')))


# ------------------------------------------------------------------ download
def last_wanted_day(now):
    return now.date() if now.time() >= READY_AFTER else now.date() - timedelta(days=1)


def days_to_fetch(hist, end, backfill, cfg):
    stored = hist.trade_days()
    wanted = []
    if backfill or len(stored) < cfg['新高天數'] + 1:
        # walk back over weekdays; some extra cover market holidays
        day, weekdays = end, int(cfg['回補交易日'] * (1 + BACKFILL_HOLIDAY_RATIO)) + 3
        while weekdays > 0:
            if day.weekday() < 5:
                weekdays -= 1
                flags = hist.days.get(day)
                if not (flags and flags[0] and flags[1]):
                    wanted.append(day)
            day -= timedelta(days=1)
        return sorted(wanted)

    day = stored[-1] + timedelta(days=1)
    while day <= end and len(wanted) < MAX_GAP_WEEKDAYS:
        if day.weekday() < 5:
            wanted.append(day)
        day += timedelta(days=1)
    refill = [d for d in stored[-REFILL_TPEX_DAYS:] if not hist.days[d][1]]
    return sorted(set(wanted) | set(refill))


class Budget:
    """Wall-clock limit for one run, so the workflow can still commit what was done."""

    def __init__(self, minutes):
        self.end = clock.monotonic() + minutes * 60

    def left(self):
        return clock.monotonic() < self.end


def download(hist, stocks, days, budget, keep):
    """Newest day first, so an interrupted back-fill still has the recent days.
    Returns (days added, days not reached)."""
    added = 0
    days = sorted(days, reverse=True)
    for i, day in enumerate(days):
        if not budget.left():
            hist.save(keep)
            return added, len(days) - i
        if i and i % SAVE_EVERY_DAYS == 0:
            hist.save(keep)
        tw, otc = market.prices_of_day(day, stocks)
        if not tw:
            print(f'{day}: no TWSE data (holiday or not published yet)')
            continue
        hist.put(day, 'TWSE', tw)
        if otc:
            hist.put(day, 'TPEX', otc)
        else:
            log('WARN', f'突破：{day} 上櫃行情無法取得，下次執行再補')
        added += 1
        print(f'{day}: TWSE {len(tw)}  TPEX {len(otc)}')
    hist.save(keep)
    return added, 0


def chips_for(day, store, codes, budget):
    """(chips, twse_ok, tpex_ok) from the cache, else downloaded; None when out of time."""
    cached = store.get(day)
    if cached is not None:
        return cached, True, True
    if not budget.left():
        return None
    chips, tw_ok, otc_ok = market.chips_of_day(day)
    if tw_ok and otc_ok:
        store.put(day, chips, codes)
    return chips, tw_ok, otc_ok


# ------------------------------------------------------------------ main steps
def update(backfill=False, rescan_all=False):
    now = datetime.now(TW)
    cfg = load_config()
    n = cfg['追蹤天數']
    status = load_json('status.json', {})
    status['上次執行'] = now.strftime('%Y-%m-%d %H:%M:%S')

    notes = []
    stocks = market.electronics(cfg)
    if not stocks:
        status['結果'] = 'FAIL: 無法取得電子股清單（頁面維持上次內容）'
        log('ERROR', status['結果'])
        save_json('status.json', status)
        build()
        return 0                     # like rev: keep the page, show FAIL in its status

    save_stocks(stocks)
    budget = Budget(cfg['單次執行上限_分'])
    keep = cfg['歷史保留交易日']
    hist = History.load()
    added, not_reached = download(hist, stocks, days_to_fetch(hist, last_wanted_day(now), backfill, cfg),
                                  budget, keep)
    if not_reached:
        notes.append(f'時間到，還有 {not_reached} 天行情沒下載，請再執行一次（會接續）')

    trade_days = hist.trade_days()
    if len(trade_days) < max(cfg['新高天數'], cfg['均量天數']) + 1:
        notes.append(f'歷史只有 {len(trade_days)} 個交易日，不足判斷新高（請執行 backfill）')

    # rescan the last few days: late TPEx / trust data are picked up on the next run.
    # rescan_all: every day that has a full look-back window (about 5 s per day for the institutional data)
    if rescan_all:
        rescan = trade_days[max(cfg['新高天數'], cfg['均量天數']):]
    else:
        rescan = trade_days[-cfg['重掃交易日']:]
    store = ChipStore.load()
    found, scanned, chip_note = [], [], []
    for i, day in enumerate(sorted(rescan, reverse=True)):
        got = chips_for(day, store, stocks, budget)
        if got is None:
            continue                                 # out of time: this day keeps its old signals
        chips, tw_ok, otc_ok = got
        day_rows = signals.scan_day(day, stocks, hist, chips, {'TWSE': tw_ok, 'TPEX': otc_ok}, cfg)
        found += day_rows
        scanned.append(day)
        if rescan_all:
            print(f'{day}: scanned, {len(day_rows)} breakout(s)')
        if not (tw_ok and otc_ok):
            chip_note.append(f'{day:%m/%d} ' + ('上櫃缺' if tw_ok else '上市櫃缺'))
        if i and i % SAVE_EVERY_DAYS == 0:
            store.save(keep)
    store.save(keep)
    if len(scanned) < len(rescan):
        notes.append(f'時間到，還有 {len(rescan) - len(scanned)} 天沒重掃，請再執行一次（會接續）')

    done_days = {d.isoformat() for d in scanned}
    rows = [r for r in load_signals() if r['日期'] not in done_days] + found
    fill_levels(rows, hist, cfg, n)
    rows.sort(key=lambda r: (r['日期'], r['量比'] or 0), reverse=True)
    save_signals(rows, n)
    baseline.save(baseline.compute(hist, n, cfg['最低均量_張'], cfg['最低股價'], cfg['均量天數']), n)

    last = trade_days[-1].isoformat() if trade_days else '–'
    status.update({'行情資料日': last, '歷史交易日數': len(trade_days), '電子股檔數': len(stocks),
                   '法人資料': '完整' if not chip_note else '缺：' + '、'.join(chip_note[:5])
                   + (f' 等 {len(chip_note)} 天' if len(chip_note) > 5 else '')})
    text = f'新增 {added} 個交易日，{last} 突破 {sum(1 for r in found if r["日期"] == last)} 檔'
    if rescan_all:
        text += f'（重掃 {len(scanned)}/{len(rescan)} 個交易日，本次 {len(found)} 筆訊號）'
    if notes or chip_note:
        status['結果'] = 'PARTIAL: ' + text + ('；' + '；'.join(notes) if notes else '')
    else:
        status['結果'] = 'OK: ' + text
        status['上次成功'] = status['上次執行']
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
    print('built docs/brk/index.html')


def main(argv):
    cmd = argv[1] if len(argv) > 1 else 'update'
    if cmd == 'update':
        return update()
    if cmd == 'backfill':
        return update(backfill=True)
    if cmd == 'rescan':
        return update(backfill=True, rescan_all=True)
    if cmd == 'build':
        build()
        return 0
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
