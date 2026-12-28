"""台指選擇權結算區間（OI 莊家獲利區 × 內外盤獲利區）。

  python -m opz.main update    # 補算還沒算過的交易日（最多回補 BACKFILL_DAYS 天），更新結算價，重建網頁
  python -m opz.main build     # 只用 data/opz_results.csv 重建網頁

每個交易日只用「當天」的盤後資料，算出下一個到期契約的區間，存一列到 data/opz_results.csv。
期貨逐筆只保留約 30 個交易日，所以結果要每天存下來，不能事後重算。
歷史比較：每個契約取結算日前最後一個交易日那一列，與期交所最後結算價比對。
"""
import csv
import json
import os
import sys
from datetime import date, datetime, time, timedelta, timezone

from . import fetch, model, report, shift

ROOT = os.path.join(os.path.dirname(__file__), '..')
RESULTS = os.path.join(ROOT, 'data', 'opz_results.csv')
DOCS = os.path.join(ROOT, 'docs', 'opz')
TW = timezone(timedelta(hours=8))
READY_AFTER = time(17, 0)        # 期貨逐筆約 16:45 公布
BACKFILL_DAYS = 42               # 約 30 個交易日（逐筆保留期）
HISTORY_PERIODS = 12             # 歷史比較顯示幾期
NO_TRADING = '休市'
NO_TICKS = '逐筆已過保留期'          # 沒有內外盤資料的列，不列入歷史比較

FIELDS = ['日期', '契約', '到期日', '期貨收盤', 'OI下', 'OI上', 'MaxPain', 'Call牆', 'Call次',
          'Put牆', 'Put次', '情境', '外盤比', '期貨OI增減', '內外盤下', '內外盤上', '重疊下', '重疊上',
          '價平', '價平權利金', '結算價', '備註']


# ------------------------------------------------------------------ CSV
def _f(v, nd=1):
    return '' if v is None else (f'{v:.{nd}f}' if isinstance(v, float) else str(v))


def to_row(r):
    o = r.overlap
    return {'日期': r.trade_day.isoformat(), '契約': r.contract, '到期日': r.expiry.isoformat(),
            '期貨收盤': _f(r.fut_close), 'OI下': _f(r.oi_zone.lo), 'OI上': _f(r.oi_zone.hi),
            'MaxPain': _f(r.center), 'Call牆': _f(r.call_k), 'Call次': _f(r.call_k2),
            'Put牆': _f(r.put_k), 'Put次': _f(r.put_k2), '情境': r.regime,
            '外盤比': _f(r.buy_ratio, 4), '期貨OI增減': _f(r.fut_oi_chg, 0),
            '內外盤下': _f(r.flow_zone.lo), '內外盤上': _f(r.flow_zone.hi),
            '重疊下': _f(o.lo) if o else '', '重疊上': _f(o.hi) if o else '',
            '價平': _f(r.atm), '價平權利金': _f(r.straddle), '結算價': _f(r.settle),
            '備註': '；'.join(r.notes)}


def _num(text):
    return float(text) if text not in ('', None) else None


def from_row(row):
    """CSV 列 → model.Result（休市列回傳 None）。"""
    if row['契約'] in ('', NO_TRADING):
        return None
    ov = None
    if row['重疊下'] != '':
        ov = model.Zone(float(row['重疊下']), float(row['重疊上']))
    r = model.Result(
        trade_day=date.fromisoformat(row['日期']), contract=row['契約'],
        expiry=date.fromisoformat(row['到期日']),
        oi_zone=model.Zone(float(row['OI下']), float(row['OI上'])), center=float(row['MaxPain']),
        call_k=float(row['Call牆']), call_k2=float(row['Call次']),
        put_k=float(row['Put牆']), put_k2=float(row['Put次']),
        flow_zone=model.Zone(float(row['內外盤下']), float(row['內外盤上'])), regime=row['情境'],
        buy_ratio=float(row['外盤比']), fut_close=float(row['期貨收盤']),
        fut_oi_chg=float(row['期貨OI增減']), overlap=ov,
        atm=_num(row['價平']), straddle=_num(row['價平權利金']), settle=_num(row['結算價']))
    if row.get('備註'):
        r.notes = row['備註'].split('；')
    return r


def load(path=None):
    path = path or RESULTS
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8-sig', newline='') as f:
        return {row['日期']: row for row in csv.DictReader(f)}


def save(rows, path=None):
    path = path or RESULTS
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for k in sorted(rows):
            w.writerow({c: rows[k].get(c, '') for c in FIELDS})


# ------------------------------------------------------------------ 下載
def last_wanted_day(now=None):
    now = now or datetime.now(TW)
    return now.date() if now.time() >= READY_AFTER else now.date() - timedelta(days=1)


def month_chunks(start, end):
    """[start, end] 切成不跨月的區段（期交所一次最多一個月）。"""
    out = []
    a = start
    while a <= end:
        nxt = date(a.year + (a.month == 12), a.month % 12 + 1, 1)
        b = min(end, nxt - timedelta(days=1))
        out.append((a, b))
        a = nxt
    return out


def missing_days(rows, end, backfill=BACKFILL_DAYS):
    start = end - timedelta(days=backfill)
    out = []
    d = start
    while d <= end:
        if d.weekday() < 5 and d.isoformat() not in rows:
            out.append(d)
        d += timedelta(days=1)
    return out


def split_by_day(opt_text):
    """選擇權 CSV（可能多段、各有表頭）→ {date: 含表頭的當日 CSV 文字}，避免每天重複解析整個月。"""
    header, by_day = None, {}
    for ln in opt_text.splitlines():
        if ln.startswith('交易日期'):
            header = header or ln
            continue
        head = ln[:10]
        if len(head) == 10 and head[4] == '/' and head[7] == '/':
            by_day.setdefault(head, []).append(ln)
    return {date(int(k[:4]), int(k[5:7]), int(k[8:10])): header + '\n' + '\n'.join(v)
            for k, v in by_day.items()} if header else {}


def compute_days(rows, todo, end, opt, fut, get_ticks):
    """依序算 todo 中的每一天，寫進 rows。回傳 (新增天數, 停止原因或 '')。"""
    added = 0
    days = split_by_day(opt)
    for d in todo:
        if d not in days:
            if d < end:
                rows[d.isoformat()] = {'日期': d.isoformat(), '契約': NO_TRADING}
                continue
            return added, f'{d} 選擇權行情尚未公布'
        ticks = get_ticks(d)
        if ticks is None and d == end:
            return added, f'{d} 期貨逐筆尚未公布'
        try:
            r = model.run(days[d], fut, ticks or '', d)
        except ValueError as e:
            print(f'{d}: skip ({e})')
            continue
        if ticks is None:
            r.notes.append(NO_TICKS)
        rows[d.isoformat()] = to_row(r)
        added += 1
        o = f'{r.overlap.lo:.0f}~{r.overlap.hi:.0f}' if r.overlap else '無'
        print(f'{d}: {r.label} OI {r.oi_zone.lo:.0f}~{r.oi_zone.hi:.0f} 重疊 {o}')
    return added, ''


def fill_settlements(rows, fsp):
    n = 0
    for row in rows.values():
        code = row.get('契約', '')
        if code in fsp and row.get('結算價', '') == '':
            row['結算價'] = _f(fsp[code][1])
            n += 1
    return n


def update():
    rows = load()
    end = last_wanted_day()
    todo = missing_days(rows, end)
    stop = ''
    added = 0
    if todo:
        first = todo[0]
        opt = ''.join(fetch.fetch_options(a, b) + '\n' for a, b in month_chunks(first, end))
        fut = ''.join(fetch.fetch_futures(a, b) + '\n'
                      for a, b in month_chunks(first - timedelta(days=14), end))
        added, stop = compute_days(rows, todo, end, opt, fut, fetch.fetch_ticks)
    filled = fill_settlements(rows, fetch.fetch_fsp())
    save(rows)
    print(f'added {added} day(s), settlements filled {filled}' + (f'; stopped: {stop}' if stop else ''))
    sh, st = build(stop)
    notify(sh, st)


# ------------------------------------------------------------------ 網頁
def all_results(rows):
    """CSV 列 → 依日期排序的 Result list（略過休市）。"""
    return [r for r in (from_row(x) for _, x in sorted(rows.items())) if r is not None]


def pick(rows, periods=HISTORY_PERIODS):
    """(歷史 list, 最新一天)。歷史：每契約取到期日前最後一天、且已有結算價者。"""
    results = all_results(rows)
    last_by_code = {}
    for r in results:
        if r.trade_day < r.expiry:
            last_by_code[r.contract] = r              # 日期遞增，最後寫入者即最後一天
    hist = sorted((r for r in last_by_code.values()
                   if r.settle is not None and NO_TICKS not in r.notes), key=lambda r: r.expiry)
    return hist[-periods:], (results[-1] if results else None)


def build(stop=''):
    """重建網頁；回傳 (最新一天的 Shift 或 None, 歷史 Stats) 給推播用。"""
    rows = load()
    hist, lock = pick(rows)
    results = all_results(rows)
    shifts = shift.series(results)
    sh = shifts[-1] if shifts else None
    st = shift.stats(shifts, results)
    now = datetime.now(TW)
    data_day = lock.trade_day.isoformat() if lock else ''
    status = f'資料日 {data_day}　·　頁面更新 {now:%Y-%m-%d %H:%M}（台灣時間）' + (f'　·　{stop}' if stop else '')
    os.makedirs(DOCS, exist_ok=True)
    with open(os.path.join(DOCS, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(report.render(hist, lock, status, alert=report.alert_card(sh, st)))
    with open(os.path.join(DOCS, 'status.json'), 'w', encoding='utf-8') as f:
        json.dump({'結果': 'OK' if not stop else f'OK（{stop}）', '資料日': data_day,
                   '更新時間': now.strftime('%Y-%m-%d %H:%M')}, f, ensure_ascii=False, indent=1)
    return sh, st


# ------------------------------------------------------------------ 推播
NOTIFIED_FILE = 'notified.json'                     # docs/opz/ 下；已推播的資料日（重試時不重複推）
NOTIFY_TAG = 'dart'


def message(sh, st):
    """(標題, 內文)。"""
    r = sh.today
    title = f'結算區間 {r.trade_day:%m/%d}｜{r.label} {sh.label}'
    lines = [f'{r.label}（{r.expiry:%m/%d} 結算）{sh.label}', report.zone_text(sh)]
    if sh.prev is not None:
        lines.append(f'Call 牆 {sh.d_call:+,.0f}、Put 牆 {sh.d_put:+,.0f}、Max Pain {sh.d_mp:+,.0f}')
    if r.expected is not None:
        lines.append(f'預期波動 {r.expected.lo:,.0f} ～ {r.expected.hi:,.0f}')
    if r.overlap is not None:
        lines.append(f'重疊區 {r.overlap.lo:,.0f} ～ {r.overlap.hi:,.0f}')
    lines += sh.notes
    lines += [report.stats_text(st), '統計整理，不是投資建議。']
    return title, '\n'.join(lines)


def notify(sh, st, now=None, send=None):
    """當天資料算好後推一則；同一資料日只推一次。回傳原因字串。"""
    from common import notify as ntfy                 # 只在推播時載入
    cfg = ntfy.load_config()
    if not cfg.get('啟用') or not cfg.get('推播結算區間', True):
        return 'disabled'
    if sh is None:
        return 'no data'
    now = now or datetime.now(TW)
    day = sh.today.trade_day.isoformat()
    if day != now.date().isoformat():
        return f'data day {day} is not today'
    done, path = {}, os.path.join(DOCS, NOTIFIED_FILE)
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            done = json.load(f)
    if done.get('資料日') == day:
        return f'already sent {day}'
    title, body = message(sh, st)
    ok = (send or ntfy.send)(cfg, title, body, [NOTIFY_TAG])
    if ok:
        os.makedirs(DOCS, exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({'資料日': day, '時間': now.strftime('%Y-%m-%d %H:%M')}, f, ensure_ascii=False)
    print(f'opz notify: {"sent" if ok else "failed"} {title}')
    return 'sent' if ok else 'failed'


def main(argv):
    mode = argv[1] if len(argv) > 1 else 'update'
    if mode == 'update':
        update()
    elif mode == 'build':
        build()
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
