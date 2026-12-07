"""Breakout rules and D1..D5 follow-up (pure functions, no downloads).

A stock breaks out on day T when all hold:
  1. close(T) > highest high of the previous 新高天數 trading days (T itself excluded)
  2. volume(T) >= average volume of the previous 均量天數 days x 量能倍數
  3. institutional net buy(T): 投信 >= 投信買超_張 and/or 外資 >= 外資買超_張
     (法人條件 "且" = every enabled one, "或" = any enabled one;
      skipped when the data is missing and 法人缺資料時略過條件)
  plus liquidity filters: average volume >= 最低均量_張, close >= 最低股價.
The look-back window must be complete (no suspended day inside), so a gap never fakes a high.

Follow-up: D1..D5 = the stock's next trading days. ret% is against close(T);
「站穩」 means the close is still above the breakout level (the old high).

停損／壓力 (common/levels.py): the stop is the breakout level itself, so 「跌破」 = stop hit on a close.
壓力 = nearest old high / long moving average above the close (or close + 2 ATR at a new high).
「先到」 = which came first within D1..Dn: the pressure (day high >= 壓力) or the stop (close < 突破價).
"""
from common import baseline
from common import levels as lv

HOLD, BROKEN = '站穩', '跌破'
FIRST_PRESSURE, FIRST_STOP, FIRST_BOTH, FIRST_NONE = '壓力', '停損', '同日', '都沒有'

COLUMNS = ['日期', '代號', '名稱', '市場', '收盤', '突破價', '突破幅度%', '成交量(張)', '量比', '外資(張)', '投信(張)',
           '停損%', '壓力', '壓力說明', '壓力%', '報酬風險比']
LEVEL_COLUMNS = ['停損%', '壓力', '壓力說明', '壓力%', '報酬風險比']


def track_columns(n):
    cols = ['追蹤天數']
    for k in range(1, n + 1):
        cols += [f'D{k}%', f'D{k}']
    return cols + ['最大%', '最小%', '狀態', '先到']


def detect(bars, market_days, day, cfg):
    """bars = {date: (o, h, l, c, lots)} of one stock. Returns the metrics dict or None."""
    n_high, n_vol = cfg['新高天數'], cfg['均量天數']
    if day not in market_days or day not in bars:
        return None
    p = market_days.index(day)
    look = max(n_high, n_vol)
    if p < look:
        return None                                   # not enough history yet
    if any(d not in bars for d in market_days[p - look:p]):
        return None                                   # suspended inside the window

    _, _, _, close, lots = bars[day]
    level = max(bars[d][1] for d in market_days[p - n_high:p])
    avg_lots = sum(bars[d][4] for d in market_days[p - n_vol:p]) / n_vol

    if avg_lots <= 0 or avg_lots < cfg['最低均量_張'] or close < cfg['最低股價']:
        return None
    if close <= level:
        return None
    ratio = lots / avg_lots
    if ratio < cfg['量能倍數']:
        return None
    return {'收盤': close, '突破價': level, '突破幅度%': round((close / level - 1) * 100, 2),
            '成交量(張)': lots, '量比': round(ratio, 2)}


def chips_pass(code, chips, chips_ok, cfg):
    """(passes, foreign_lots, trust_lots). Lots are None when this market's data is missing."""
    if not chips_ok:
        return cfg['法人缺資料時略過條件'], None, None
    foreign, trust = chips.get(code, (0, 0))
    checks = []
    if cfg['啟用_外資條件']:
        checks.append(foreign >= cfg['外資買超_張'])
    if cfg['啟用_投信條件']:
        checks.append(trust >= cfg['投信買超_張'])
    if not checks:
        return True, foreign, trust
    passed = any(checks) if cfg['法人條件'] == '或' else all(checks)
    return passed, foreign, trust


def scan_day(day, stocks, hist, chips, chips_ok_by_market, cfg):
    """All breakouts of `day` as row dicts, strongest volume ratio first."""
    rows = []
    market_days = {'TWSE': hist.trade_days('TWSE'), 'TPEX': hist.trade_days('TPEX')}
    for code, (name, market) in stocks.items():
        bars = {d: hist.bars[d][code] for d in market_days[market] if code in hist.bars.get(d, {})}
        hit = detect(bars, market_days[market], day, cfg)
        if hit is None:
            continue
        ok, foreign, trust = chips_pass(code, chips, chips_ok_by_market[market], cfg)
        if not ok:
            continue
        rows.append({'日期': day.isoformat(), '代號': code, '名稱': name, '市場': market, **hit,
                     '外資(張)': foreign, '投信(張)': trust,
                     **level_columns([bars[d][1:4] for d in market_days[market] if d <= day and d in bars],
                                     hit['突破價'], cfg)})
    rows.sort(key=lambda r: r['量比'], reverse=True)
    return rows


def level_columns(bars, breakout_level, cfg):
    """bars = ascending [(h, l, c)] up to and including the signal day."""
    out = lv.levels(bars, cfg, stop_price=breakout_level, stop_label='突破價')
    return {k: out[k] for k in LEVEL_COLUMNS}


def levels_for(series, sig_day, breakout_level, cfg):
    """Same as level_columns, from a History.series() list (fills rows saved before this feature)."""
    return level_columns([s[2:5] for s in series if s[0] <= sig_day], breakout_level, cfg)


def follow_up(series, sig_day, close, level, n, pressure=None):
    """series = ascending [(date, o, h, l, c, lots)]. Returns the tracking columns as a dict."""
    out = {'追蹤天數': 0}
    after = [s for s in series if s[0] > sig_day][:n]
    rets = []
    first = None
    for k in range(1, n + 1):
        if k <= len(after):
            high, c = after[k - 1][2], after[k - 1][4]
            r = round((c / close - 1) * 100, 2)
            rets.append(r)
            out[f'D{k}%'], out[f'D{k}'] = r, (HOLD if c > level else BROKEN)
            out['追蹤天數'] = k
            if first is None:
                hit_p = pressure is not None and high >= pressure
                hit_s = c <= level
                if hit_p and hit_s:
                    first = f'{FIRST_BOTH} D{k}'
                elif hit_p:
                    first = f'{FIRST_PRESSURE} D{k}'
                elif hit_s:
                    first = f'{FIRST_STOP} D{k}'
        else:
            out[f'D{k}%'], out[f'D{k}'] = None, None
    out['最大%'] = max(rets) if rets else None
    out['最小%'] = min(rets) if rets else None
    out['狀態'] = verdict(out, n)
    if first is None and out['追蹤天數'] == n:
        first = FIRST_NONE
    out['先到'] = first
    return out


def verdict(t, n):
    k = t['追蹤天數']
    if k == 0:
        return '待追蹤'
    if k < n:
        return f'追蹤中 D{k}'
    marks = [t[f'D{i}'] for i in range(1, n + 1)]
    if all(m == HOLD for m in marks):
        return '有效突破'
    if marks[-1] == BROKEN:
        return '假突破'
    return '震盪後站回'


def summary(rows, n, base=None):
    """Per Dk over finished signals: count, mean ret%, % up, % still above the level.

    With base (common/baseline.load()), also the same-day baseline and the excess return:
    基準%, 超額%, 贏基準% and a t value clustered by signal day (None when not available).
    """
    done = [r for r in rows if r.get('追蹤天數') == n]
    out = []
    for k in range(1, n + 1):
        vals = [r[f'D{k}%'] for r in done if isinstance(r.get(f'D{k}%'), (int, float))]
        if not vals:
            continue
        holds = sum(1 for r in done if r.get(f'D{k}') == HOLD)
        item = {'天數': f'D{k}', '樣本': len(vals), '平均%': round(sum(vals) / len(vals), 2),
                '上漲比例%': round(sum(1 for v in vals if v > 0) / len(vals) * 100, 1),
                '站穩比例%': round(holds / len(done) * 100, 1),
                '基準%': None, '超額%': None, '贏基準%': None, 't值': None}
        ex = baseline.excess(done, base, k) if base else None
        if ex is not None:
            item['基準%'], item['超額%'], item['贏基準%'], item['t值'], _ = ex
        out.append(item)
    return out


def first_summary(rows, n):
    """Over finished signals: how often the pressure or the stop was reached first within n days."""
    done = [r for r in rows if r.get('追蹤天數') == n and r.get('先到')]
    if not done:
        return []
    count = {FIRST_PRESSURE: 0, FIRST_STOP: 0, FIRST_BOTH: 0, FIRST_NONE: 0}
    for r in done:
        count[r['先到'].split(' ')[0]] += 1
    ratios = [r['報酬風險比'] for r in done if isinstance(r.get('報酬風險比'), (int, float))]
    return [{'樣本': len(done),
             '先到壓力%': round(count[FIRST_PRESSURE] / len(done) * 100, 1),
             '先跌破停損%': round(count[FIRST_STOP] / len(done) * 100, 1),
             '同日%': round(count[FIRST_BOTH] / len(done) * 100, 1),
             '都沒有%': round(count[FIRST_NONE] / len(done) * 100, 1),
             '報酬風險比中位數': sorted(ratios)[len(ratios) // 2] if ratios else None}]
