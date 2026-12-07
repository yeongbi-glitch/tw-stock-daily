"""5-level screen on one stock's daily bars (pure functions, no downloads).

  第0關 週線：週 MACD 的 DIF >= 0 或柱狀體本週剛翻正；收盤 > 週 MA13 且 > 週 MA26；週線不是空頭排列
              (空頭排列 = 週 MA5 < MA13 < MA26)
  第1關 趨勢：收盤 > MA60、MA20 > MA60、MA20 不比 N 天前低、MA60 比 N 天前高
  第2關 動能：日 OSC 由負翻正；或 DIF 在最近 3 天內上穿 DEA 且今天柱狀體比昨天大
  第3關 量能：量 > 前 5 日均量 x 量能倍數，而且收紅 K（收盤 > 開盤）
  第4關 型態：
    突破型（要過 0～3 關）：前一天布林通道收斂（帶寬在近 120 天的低檔）或前 20 天盤整（區間不超過上限），
                         今天長紅（實體 >= 長紅實體%）且收盤站上布林上軌
    回測型（要過 0～1 關）：MA20 上升，今天最低價回測到 MA20 附近、收盤守住 MA20，而且量縮

  流動性：前 20 日均量 >= 最低均量_張、收盤 >= 最低股價
  停損：突破型 = 長紅最低價與 MA20 取高者；回測型 = MA20 與當日最低價取低者
  壓力：common/levels.py（收盤上方最近的前高或 MA60／MA240，創高時 收盤 + 2 x ATR）
"""
from common import levels as lv

from . import indicators as ind

BREAKOUT, PULLBACK = '突破型', '回測型'


def _avg(values):
    return sum(values) / len(values) if values else None


def _quantile(values, q):
    data = sorted(v for v in values if v is not None)
    if not data:
        return None
    return data[min(len(data) - 1, int(q * (len(data) - 1) + 0.5))]


def scan_series(series, cfg, first_day=None):
    """series = ascending [(date, o, h, l, c, lots)] of one stock.

    Returns one dict per day (on or after first_day) that passes, with the 型態 and the
    suggestion columns. Days without enough history are skipped.
    """
    n = len(series)
    if n == 0:
        return []
    dates = [s[0] for s in series]
    o = [s[1] for s in series]
    h = [s[2] for s in series]
    lo = [s[3] for s in series]
    c = [s[4] for s in series]
    v = [float(s[5]) for s in series]

    ma20, ma60 = ind.sma(c, 20), ind.sma(c, 60)
    dif, dea, osc = ind.macd(c)
    mid, upper, lower = ind.bollinger(c, 20, cfg['布林標準差'])
    width = [None if m is None or m <= 0 else (u - d) / m for m, u, d in zip(mid, upper, lower)]   # 帶寬

    slope = int(cfg['均線比較天數'])
    min_days = max(60 + slope, int(cfg['布林帶寬天數']) + 21, 30)
    weekly = ind.WeeklyAsOf(ma_weeks=(5, 13, 26))
    hits = []
    for i in range(n):
        wk = weekly.add(dates[i], c[i])
        if i < min_days or (first_day is not None and dates[i] < first_day):
            continue

        avg20 = _avg(v[i - 20:i])
        if avg20 is None or avg20 < cfg['最低均量_張'] or c[i] < cfg['最低股價']:
            continue
        avg5 = _avg(v[i - 5:i])

        # 第0關 週線
        if wk['週數'] < cfg['週線最少週數'] or wk['MA26'] is None:
            continue
        weekly_macd_ok = wk['DIF'] >= 0 or (wk['OSC'] > 0 and wk['前週OSC'] is not None and wk['前週OSC'] <= 0)
        weekly_bear = wk['MA5'] < wk['MA13'] < wk['MA26']
        level0 = weekly_macd_ok and c[i] > wk['MA13'] and c[i] > wk['MA26'] and not weekly_bear
        if not level0:
            continue

        # 第1關 趨勢
        level1 = (c[i] > ma60[i] and ma20[i] > ma60[i]
                  and ma20[i] >= ma20[i - slope] and ma60[i] > ma60[i - slope])
        if not level1:
            continue

        # 第2關 動能
        turned = osc[i] > 0 and osc[i - 1] <= 0
        crossed = any(dif[j] > dea[j] and dif[j - 1] <= dea[j - 1] for j in range(i - 2, i + 1))
        level2 = turned or (crossed and osc[i] > osc[i - 1])

        # 第3關 量能
        vol_ratio = v[i] / avg5 if avg5 else None
        level3 = vol_ratio is not None and vol_ratio > cfg['量能倍數'] and c[i] > o[i]

        kind = None
        stop_price = stop_label = None
        if level2 and level3:
            # 第4關 突破型
            band = width[i - int(cfg['布林帶寬天數']):i]
            squeeze_line = _quantile(band, cfg['收斂分位'])
            squeeze = width[i - 1] is not None and squeeze_line is not None and width[i - 1] <= squeeze_line
            box_high, box_low = max(h[i - 20:i]), min(lo[i - 20:i])
            box = (box_high - box_low) / c[i - 1] * 100 <= cfg['盤整幅度上限%']
            long_red = (c[i] - o[i]) / c[i - 1] * 100 >= cfg['長紅實體%']
            if (squeeze or box) and long_red and c[i] > upper[i]:
                kind = BREAKOUT
                stop_price, stop_label = (lo[i], '長紅低點') if lo[i] >= ma20[i] else (ma20[i], 'MA20')
        if kind is None:
            # 第4關 回測型
            near = lo[i] <= ma20[i] * (1 + cfg['回測容許%'] / 100)
            shrink = avg5 is not None and v[i] < avg5 * cfg['量縮倍數']
            if ma20[i] > ma20[i - slope] and near and c[i] >= ma20[i] and shrink:
                kind = PULLBACK
                stop_price, stop_label = (ma20[i], 'MA20') if ma20[i] <= lo[i] else (lo[i], '當日低點')
        if kind is None:
            continue

        bars = [(h[k], lo[k], c[k]) for k in range(i + 1)]
        lv_cols = lv.levels(bars, cfg, stop_price=stop_price, stop_label=stop_label)
        hits.append({
            '日期': dates[i], '型態': kind, '收盤': c[i],
            '漲跌%': round((c[i] / c[i - 1] - 1) * 100, 2),
            '量比': None if vol_ratio is None else round(vol_ratio, 2),
            '成交量(張)': int(v[i]),
            **lv_cols,
        })
    return hits
