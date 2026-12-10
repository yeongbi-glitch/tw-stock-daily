"""Electronics 收斂三角 (日線＋週線) on the breakout scan's price history.

  python -m tri.main          # detect, log new breakouts, follow them up, write docs/tri/
  python -m tri.main build    # rewrite docs/tri/index.html only

No downloads: prices from data/brk_history.csv, names from data/brk_stocks.csv (both written by brk/).
Output:
  docs/tri/data.json     every current pattern with its chart bars (read by the page and the push),
                         plus 加權指數 and 台指期全日盤 (data/index_history.csv, written by idx/) pinned on top
  docs/tri/index.html    the page (list + K-line chart with the trend lines)
  data/tri_signals.csv   every breakout seen so far, with D1..Dn follow-up (kept beyond the history window)
"""
import csv
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone

from brk.history import History, load_stocks
from idx import main as idx_main
from rev.net import log

from . import detect as dt
from . import hs
from . import report

ROOT = os.path.join(os.path.dirname(__file__), '..')
OUT = os.path.join(ROOT, 'docs', 'tri')
CONFIG = os.path.join(os.path.dirname(__file__), 'config.json')
SIGNALS = os.path.join(ROOT, 'data', 'tri_signals.csv')
HS_SIGNALS = os.path.join(ROOT, 'data', 'hs_signals.csv')
TW = timezone(timedelta(hours=8))
TF_LABEL = {'1d': '日線', '1w': '週線'}

SIGNAL_COLUMNS = ['日期', '代號', '名稱', '週期', '類型', '方向', '型態起點', '收盤', '突破價', '保守目標',
                  '目標價', '失效價', '分數']
INT_COLS = {'追蹤天數'}
TEXT_COLS = {'日期', '代號', '名稱', '週期', '類型', '方向', '型態起點', '先到'}


def load_config():
    with open(CONFIG, encoding='utf-8') as f:
        return json.load(f)


def save_json(name, data):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name), 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'))


def load_json(name, default):
    try:
        with open(os.path.join(OUT, name), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def track_columns(n):
    return ['追蹤天數'] + [f'D{k}%' for k in range(1, n + 1)] + ['先到']


def load_signals(path=None):
    path = path or SIGNALS
    rows = []
    if not os.path.exists(path):
        return rows
    with open(path, encoding='utf-8-sig', newline='') as f:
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


def save_signals(rows, n, path=None, page_copy='signals.csv'):
    cols = SIGNAL_COLUMNS + track_columns(n)
    for path in (path or SIGNALS, os.path.join(OUT, page_copy)):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f)
            w.writerow(cols)
            for r in rows:
                w.writerow(['' if r.get(c) is None else r[c] for c in cols])


# ------------------------------------------------------------------ helpers
def daily_bars(series):
    return [{'t': s[0], 'o': s[1], 'h': s[2], 'l': s[3], 'c': s[4], 'v': s[5]} for s in series]


def future_time(bars, tf, x):
    """Date of fractional bar index x (may be beyond the last bar: weekdays / weeks ahead)."""
    last = len(bars) - 1
    k = int(round(x))
    if k <= last:
        return bars[max(k, 0)]['t']
    base = bars[last]['t']
    if tf == '1w':
        return base + timedelta(weeks=k - last)
    day, left = base, k - last
    while left > 0:
        day += timedelta(days=1)
        if day.weekday() < 5:
            left -= 1
    return day


def r2(v):
    return None if v is None else round(v, 2)


def to_record(code, name, market, tf, bars, p, cfg):
    """JSON-ready pattern: chart bars, line end points, touches and every number the page shows."""
    start, last, width = p['start'], p['last'], p['end'] - p['start']
    lo = max(0, start - cfg['圖表前後根數'])
    ra, rb = p['阻力線']
    sa, sb = p['支撐線']
    # draw the lines to the apex, but not further than 40 % of the pattern past the last bar;
    # the chart gets empty future bars up to there so the lines stay straight
    x_end = max(last + 1, min(int(math.ceil(p['apex_x'])), last + max(3, int(round(0.4 * width)))))

    high52 = max(b['h'] for b in bars[-(250 if tf == '1d' else 52):])

    def iso(x):
        return future_time(bars, tf, x).isoformat()

    def date_of(i):
        """The bar's own date; a weekly bar is labelled with its latest trading day."""
        b = bars[i]
        return (b.get('last_day') or b['t']).isoformat()

    return {
        'id': f'{code}-{tf}', '代號': code, '名稱': name, '市場': market,
        '週期': tf, '週期名稱': TF_LABEL[tf],
        '類型': p['類型'], '類型名稱': dt.TYPE_LABEL[p['類型']],
        '狀態': p['狀態'], '狀態名稱': dt.STATUS_LABEL[p['狀態']],
        '分數': p['分數'], '分數拆解': p['分數拆解'],
        'bars': [[b['t'].isoformat(), r2(b['o']), r2(b['h']), r2(b['l']), r2(b['c']), int(b['v'])]
                 for b in bars[lo:]],
        # each line is drawn from its own first touch
        '阻力線': [[iso(p['阻力起點']), r2(ra + rb * p['阻力起點'])], [iso(x_end), r2(ra + rb * x_end)]],
        '支撐線': [[iso(p['支撐起點']), r2(sa + sb * p['支撐起點'])], [iso(x_end), r2(sa + sb * x_end)]],
        '觸碰': [[bars[x]['t'].isoformat(), r2(price), side] for x, price, side in p['觸碰']],
        '突破': None if p['breakout'] is None else [bars[p['breakout']]['t'].isoformat(),
                                                   r2(bars[p['breakout']]['c'])],
        '突破日': None if p['breakout'] is None else date_of(p['breakout']),
        '起點': bars[start]['t'].isoformat(), '最後K線': date_of(last),
        '未來K線': [iso(x) for x in range(last + 1, x_end + 1)],
        '頂點': iso(p['apex_x']), '頂點在幾根後': p['頂點在幾根後'],
        '阻力觸碰': p['阻力觸碰'], '支撐觸碰': p['支撐觸碰'],
        '收斂進度': p['收斂進度'], '目前收斂進度': p['目前收斂進度'], '接近頂點': p['接近頂點'],
        '起點寬度%': p['起點寬度%'], '型態根數': p['型態根數'], '突破後根數': p['突破後根數'],
        '目前價': r2(p['目前價']), '目前阻力': r2(p['目前阻力']), '目前支撐': r2(p['目前支撐']),
        '距阻力': p['距阻力'], '距支撐': p['距支撐'],
        '52週高點': r2(high52), '距52週高': round(p['目前價'] / high52 - 1, 4) if high52 else None,
        '目標方向': p['目標方向'], '目標為預估': p['目標為預估'], '突破價': r2(p['突破價']),
        '目標價': r2(p['目標價']), '保守目標': r2(p['保守目標']), '達標率': p['達標率'],
        '失效價': r2(p['失效價']), '失效說明': p['失效說明'], '高度': r2(p['起點寬度']),
    }


PINNED_BARS = 120                 # bars shown when a pinned chart has no triangle


def plain_record(code, name, tf, bars):
    """A pinned chart without a triangle: just the K lines."""
    shown = bars[-PINNED_BARS:]
    return {'id': f'{code}-{tf}', '代號': code, '名稱': name, '市場': '', '週期': tf, '週期名稱': TF_LABEL[tf],
            '狀態': None, '狀態名稱': '目前沒有收斂三角',
            'bars': [[b['t'].isoformat(), r2(b['o']), r2(b['h']), r2(b['l']), r2(b['c']), int(b['v'])] for b in shown],
            '未來K線': [], '目前價': r2(bars[-1]['c']), '最後K線': (bars[-1].get('last_day') or bars[-1]['t']).isoformat()}


def trend_record(code, name, tf, bars, t, cfg):
    """A pinned chart without a triangle: recent resistance and support lines of any shape."""
    last = t['last']
    first = min(t['阻力起點'], t['支撐起點'])
    lo = max(0, min(first - cfg['圖表前後根數'], last - PINNED_BARS + 1))
    x_end = last + int(cfg['趨勢線_延伸根數'][tf])
    ra, rb = t['阻力線']
    sa, sb = t['支撐線']

    def iso(x):
        return future_time(bars, tf, x).isoformat()

    return {'id': f'{code}-{tf}', '代號': code, '名稱': name, '市場': '', '週期': tf, '週期名稱': TF_LABEL[tf],
            '狀態': 'trend', '狀態名稱': '近期趨勢線', '類型名稱': t['類型名稱'],
            'bars': [[b['t'].isoformat(), r2(b['o']), r2(b['h']), r2(b['l']), r2(b['c']), int(b['v'])] for b in bars[lo:]],
            '阻力線': [[iso(t['阻力起點']), r2(ra + rb * t['阻力起點'])], [iso(x_end), r2(ra + rb * x_end)]],
            '支撐線': [[iso(t['支撐起點']), r2(sa + sb * t['支撐起點'])], [iso(x_end), r2(sa + sb * x_end)]],
            '觸碰': [[bars[x]['t'].isoformat(), r2(price), side] for x, price, side in t['觸碰']],
            '未來K線': [iso(x) for x in range(last + 1, x_end + 1)],
            '目前價': r2(t['目前價']), '目前阻力': r2(t['目前阻力']), '目前支撐': r2(t['目前支撐']),
            '距阻力': t['距阻力'], '距支撐': t['距支撐'], '阻力每根%': t['阻力每根%'], '支撐每根%': t['支撐每根%'],
            '突破壓力': t['突破壓力'], '跌破支撐': t['跌破支撐'],
            '最後K線': (bars[last].get('last_day') or bars[last]['t']).isoformat()}


def pinned(cfg, path=None):
    """加權指數 and 台指期全日盤, daily and weekly, always shown at the top of the page.
    No liquidity filter. A timeframe without a triangle gets its recent trend lines (any shape);
    without enough bars even for those, just the K lines."""
    out = []
    for code, name in idx_main.CODES.items():
        series = idx_main.series(code, path)
        if len(series) < 40:
            continue
        daily = daily_bars(series)
        item = {'代號': code, '名稱': name}
        for tf in cfg['週期']:
            bars = daily if tf == '1d' else dt.weekly(daily)
            p = dt.detect(bars, cfg, tf)
            if p:
                item[tf] = to_record(code, name, '', tf, bars, p, cfg)
                continue
            t = dt.trendlines(bars, cfg, tf)
            item[tf] = trend_record(code, name, tf, bars, t, cfg) if t else plain_record(code, name, tf, bars)
        out.append(item)
    return out


# ------------------------------------------------------------------ follow-up of breakouts
def follow_up(series, row, n):
    """D1..Dn % after the breakout day, and which came first: 保守目標 (by the day's high/low) or 失效價 (by close)."""
    day = datetime.strptime(row['日期'], '%Y-%m-%d').date()
    after = [s for s in series if s[0] > day][:n]
    up = row['方向'] == 'up'
    out = {'追蹤天數': len(after)}
    first = None
    for k in range(1, n + 1):
        if k > len(after):
            out[f'D{k}%'] = None
            continue
        _, _, hi, lo, c, _ = after[k - 1]
        out[f'D{k}%'] = round((c / row['收盤'] - 1) * 100, 2)
        if first is None:
            hit_t = (hi >= row['保守目標']) if up else (lo <= row['保守目標'])
            hit_s = (c <= row['失效價']) if up else (c >= row['失效價'])
            if hit_t and hit_s:
                first = f'同日 D{k}'
            elif hit_t:
                first = f'目標 D{k}'
            elif hit_s:
                first = f'失效 D{k}'
    if first is None and len(after) >= n:
        first = '都沒有'
    out['先到'] = first
    return out


def log_breakouts(records, old_rows):
    """New breakouts (not seen before for the same stock, timeframe and pattern start) as signal rows."""
    seen = {(r['代號'], r['週期'], r['型態起點']) for r in old_rows}
    new = []
    for rec in records:
        if rec['突破日'] is None or (rec['代號'], rec['週期'], rec['起點']) in seen:
            continue
        new.append({'日期': rec['突破日'], '代號': rec['代號'], '名稱': rec['名稱'], '週期': rec['週期'],
                    '類型': rec['類型'], '方向': rec['目標方向'], '型態起點': rec['起點'],
                    '收盤': rec['突破'][1], '突破價': rec['突破價'], '保守目標': rec['保守目標'],
                    '目標價': rec['目標價'], '失效價': rec['失效價'], '分數': rec['分數']})
    return new


HS_CHECK_TEXT = {
    'V1': '五個點之間沒有藏著更大的波段：每一段走勢中途的反向波動都小於頭高的這個比例',
    'V2': '走勢貼近五點連成的骨架：收盤離骨架的平均距離小於頭高的這個比例',
    'V3a': '左頸線點到右肩之間沒有收盤站上頸線（頸線是乾淨的壓力）',
    'V3b': '還沒漲過頭：最新收盤高出頸線的幅度小於頭高的這個比例',
    'V3c': '突破後沒有跌回頸線下太多（只看已突破的）',
    'V4': '整體形狀和標準頭肩底的距離（振幅占 80%、時間占 20%，越小越像）',
}


def hs_record(code, name, market, tf, bars, p, cfg):
    """JSON-ready 頭肩底 for the page: chart bars, five points, neckline and every number shown."""
    hc = cfg['頭肩底']
    pt = p['點']
    last = p['last']
    lo = max(0, pt['LS'] - cfg['圖表前後根數'])
    x_end = last + int(cfg['趨勢線_延伸根數'][tf])
    n1, y1, n2, y2 = p['頸線']
    slope = (math.log(y2) - math.log(y1)) / (n2 - n1)

    def neck(x):
        return math.exp(math.log(y1) + slope * (x - n1))

    def iso(x):
        return future_time(bars, tf, x).isoformat()

    def date_of(i):
        b = bars[i]
        return (b.get('last_day') or b['t']).isoformat()

    span = 250 if tf == '1d' else 52
    closes = [b['c'] for b in bars[-span:]]
    hi52, lo52 = max(closes), min(closes)
    b_idx = p['breakout']
    vol_ratio = None
    if b_idx is not None and b_idx >= 20:
        avg = sum(b['v'] for b in bars[b_idx - 20:b_idx]) / 20
        vol_ratio = round(bars[b_idx]['v'] / avg, 2) if avg else None
    confirm = p['confirm_at']
    if p['狀態'] == hs.CONFIRMED:
        signal = date_of(b_idx)
    elif confirm is not None and confirm <= last:
        signal = date_of(confirm)
    else:
        signal = date_of(pt['RS'])
    checks = [{'id': k, 'value': v, 'limit': lim, 'pass': v is None or v <= lim, 'text': HS_CHECK_TEXT[k]}
              for k, v, lim in p['形狀驗證']]
    return {
        'id': f'{code}-{tf}', '代號': code, '名稱': name, '市場': market, '週期': tf, '週期名稱': TF_LABEL[tf],
        '狀態': p['狀態'], '狀態名稱': hs.STATUS_LABEL[p['狀態']], '暫定右肩': p['暫定右肩'],
        '分數': p['分數'], '分數拆解': p['分數拆解'], '形狀分': p['形狀分'], '形狀驗證': checks,
        '頸線趨勢': p['頸線趨勢'], '頸線趨勢名稱': hs.NECK_LABEL[p['頸線趨勢']], '頸線斜率': p['頸線斜率'],
        '點': {k: [bars[i]['t'].isoformat(), r2(p['價'][k])] for k, i in pt.items()},
        '點日期': {k: date_of(i) for k, i in pt.items()},
        '頸線': [[iso(x), r2(neck(x))] for x in sorted({n1, n2, last, x_end})],
        '未來K線': [iso(x) for x in range(last + 1, x_end + 1)],
        'bars': [[b['t'].isoformat(), r2(b['o']), r2(b['h']), r2(b['l']), r2(b['c']), int(b['v'])] for b in bars[lo:]],
        '突破': None if b_idx is None else [bars[b_idx]['t'].isoformat(), r2(bars[b_idx]['c'])],
        '突破日': None if b_idx is None else date_of(b_idx),
        '右肩確認日': None if confirm is None or confirm > last else date_of(confirm),
        '訊號日': signal, '突破後根數': p['突破後根數'], '右肩後根數': p['右肩後根數'],
        '突破價': r2(p['突破價']), 'TP1': r2(p['TP1']), 'TP2': r2(p['TP2']), '失效價': r2(p['失效價']),
        '目前價': r2(p['目前價']), '目前頸線': r2(p['目前頸線']), '距頸線': p['距頸線'],
        '左肩跌幅': p['左肩跌幅'], '右肩跌幅': p['右肩跌幅'], '頭到頸線漲幅': p['頭到頸線漲幅'],
        '52週位置': round((p['目前價'] - lo52) / (hi52 - lo52), 4) if hi52 > lo52 else None,
        '為52週高': round(p['目前價'] / hi52, 4) if hi52 else None,
        '突破量比': vol_ratio, '最後K線': date_of(last), 'TP1斐波那契': hc['TP1斐波那契'],
    }


def log_hs_breakouts(records, old_rows):
    """New 頭肩底 breakouts as signal rows (target = TP1, invalidation = 頭部低點)."""
    seen = {(r['代號'], r['週期'], r['型態起點']) for r in old_rows}
    new = []
    for rec in records:
        start = rec['點']['LS'][0]
        if rec['狀態'] != hs.CONFIRMED or (rec['代號'], rec['週期'], start) in seen:
            continue
        new.append({'日期': rec['突破日'], '代號': rec['代號'], '名稱': rec['名稱'], '週期': rec['週期'],
                    '類型': 'ihs', '方向': 'up', '型態起點': start, '收盤': rec['突破'][1],
                    '突破價': rec['突破價'], '保守目標': rec['TP1'], '目標價': rec['TP2'],
                    '失效價': rec['失效價'], '分數': rec['分數']})
    return new


def follow(rows, hist, n):
    for r in rows:
        if (r.get('追蹤天數') or 0) < n or r.get('先到') is None:
            series = hist.series(r['代號'])
            if series:
                r.update(follow_up(series, r, n))
    rows.sort(key=lambda r: (r['日期'], r.get('分數') or 0), reverse=True)


def scan(hist, stocks, cfg):
    """(triangles, 頭肩底) records, best score first."""
    records, hs_records = [], []
    for code, (name, market) in stocks.items():
        series = hist.series(code)
        if len(series) < 40:
            continue
        daily = daily_bars(series)
        avg = sum(b['v'] for b in daily[-21:-1]) / 20
        if avg < cfg['最低均量_張'] or daily[-1]['c'] < cfg['最低股價']:
            continue
        for tf in cfg['週期']:
            bars = daily if tf == '1d' else dt.weekly(daily)
            p = dt.detect(bars, cfg, tf)
            if p is not None:
                records.append(to_record(code, name, market, tf, bars, p, cfg))
            q = hs.detect(bars, cfg['頭肩底'], tf)
            if q is not None:
                hs_records.append(hs_record(code, name, market, tf, bars, q, cfg))
    records.sort(key=lambda r: r['分數'], reverse=True)
    hs_records.sort(key=lambda r: r['分數'], reverse=True)
    return records, hs_records


def update():
    now = datetime.now(TW)
    cfg = load_config()
    n = cfg['追蹤天數']
    stocks = load_stocks()
    hist = History.load()
    trade_days = hist.trade_days()
    status = {'上次執行': now.strftime('%Y-%m-%d %H:%M:%S')}
    if not stocks or not trade_days:
        old = load_json('data.json', {})
        status['結果'] = 'FAIL: 沒有電子股清單或行情（請先執行 brk-daily）；頁面維持上次內容'
        log('ERROR', status['結果'])
        save_json('data.json', {**old, 'status': status})
        build()
        return 0

    records, hs_records = scan(hist, stocks, cfg)
    rows = load_signals()
    rows += log_breakouts(records, rows)
    follow(rows, hist, n)
    save_signals(rows, n)
    hs_rows = load_signals(HS_SIGNALS)
    hs_rows += log_hs_breakouts(hs_records, hs_rows)
    follow(hs_rows, hist, n)
    save_signals(hs_rows, n, HS_SIGNALS, 'hs_signals.csv')

    last = trade_days[-1].isoformat()
    count = {k: sum(1 for r in records if r['狀態'] == k) for k in (dt.FORMING, dt.BREAKOUT_UP, dt.BREAKOUT_DOWN)}
    status.update({'行情資料日': last, '歷史交易日數': len(trade_days), '上次成功': status['上次執行'],
                   '結果': (f'OK: {last} 三角 {len(records)} 個（收斂中 {count[dt.FORMING]}、向上突破 '
                            f'{count[dt.BREAKOUT_UP]}、向下突破 {count[dt.BREAKOUT_DOWN]}）；頭肩底 {len(hs_records)} 個（'
                            + '、'.join(f'{hs.STATUS_LABEL[k]} {sum(1 for r in hs_records if r["狀態"] == k)}'
                                        for k in (hs.FORMING, hs.WATCHLIST, hs.CONFIRMED)) + '）')})
    log('INFO', status['結果'])
    pins = pinned(cfg)
    save_json('data.json', {'status': status, 'config': {k: cfg[k] for k in ('最低均量_張', '最低股價', '追蹤天數')},
                            'pinned': pins, 'results': records})
    save_json('hs.json', {'status': status, 'results': hs_records})
    build()
    return 0


def build():
    cfg = load_config()
    html = report.render(load_signals(), cfg, load_signals(HS_SIGNALS))
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(html)
    print('built docs/tri/index.html')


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
