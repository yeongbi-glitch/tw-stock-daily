"""收斂三角偵測 (pure functions, no downloads).

bars = ascending list of dicts {'t': date, 'o','h','l','c','v'} for one timeframe (日線 or 週線).

Steps for one stock and one timeframe:
  1. 轉折點: a pivot high is the highest high of the bars within 轉折點窗格 on both sides
     (pivot low likewise). A pivot needs that many bars after it, so the newest bars are never pivots.
  2. For every pivot that could start the pattern (within 最長根數 of the last bar):
     - 阻力線 = a line through two pivot highs with no pivot high above it (beyond the touch
       tolerance), choosing the line with the most touches, then the smallest error.
       支撐線 = the same on pivot lows, with no pivot low below it.
     - touch tolerance = max(觸碰_ATR倍數 x ATR, 觸碰_最小比例 x price).
     - 類型 from how much each line moves over the pattern, relative to the starting height:
         上升三角 = 阻力線水平、支撐線上升；下降三角 = 支撐線水平、阻力線下降；
         對稱三角 = 阻力線下降、支撐線上升，兩邊斜率差不超過 對稱_最大斜率比 倍。
       Anything else (both lines up or both down = wedge / channel) is not a triangle.
       How much a line moves = its change between its first and last touch ÷ the starting height.
       Up to 擬合最多排除 pivots may poke beyond a line (false breaks); they do not count as touches.
     - The lines must meet to the right (頂點), the pattern must already be 最少收斂進度 of the
       way to it, every close inside must stay between the lines (包覆容許), and the starting
       height must be at least 最小高度_ATR x ATR and at most 最大高度比例 x price.
  3. 突破 = the first close beyond a line by 突破緩衝; it must be within 突破最多幾根 of the last bar.
     A breakout that fell back into the triangle by more than 回落上限 x height is dropped.
  4. The best-scoring pattern per stock and timeframe is kept.

Score (0-100): 觸碰次數 20、貼線程度 15、收斂程度 20、型態填滿 15、突破／接近突破 20、類型明確 10.
目標價 = 突破價 ± 三角形高度（兩條線都碰過之後的寬度）；保守目標 = 突破價 ± 高度 × 達標率（Bulkowski 統計）；
失效價：向上突破 = 型態內最後一個低點；上升三角向下突破 = 站回阻力線；其他向下突破 = 型態內最後一個高點.
"""
import math

ASCENDING, DESCENDING, SYMMETRICAL = 'ascending', 'descending', 'symmetrical'
TYPE_LABEL = {ASCENDING: '上升三角', DESCENDING: '下降三角', SYMMETRICAL: '對稱三角'}
BIAS = {ASCENDING: 'up', DESCENDING: 'down', SYMMETRICAL: 'neutral'}
FORMING, BREAKOUT_UP, BREAKOUT_DOWN = 'forming', 'breakout_up', 'breakout_down'
STATUS_LABEL = {FORMING: '收斂中', BREAKOUT_UP: '向上突破', BREAKOUT_DOWN: '向下突破'}


# ------------------------------------------------------------------ helpers
def atr_series(bars, n):
    """Simple-average true range; None until n + 1 bars."""
    out = [None] * len(bars)
    trs = []
    for i, b in enumerate(bars):
        if i == 0:
            trs.append(b['h'] - b['l'])
            continue
        pc = bars[i - 1]['c']
        trs.append(max(b['h'] - b['l'], abs(b['h'] - pc), abs(b['l'] - pc)))
        if i >= n:
            out[i] = sum(trs[i - n + 1:i + 1]) / n
    return out


def pivots(bars, w):
    """(highs, lows): lists of indexes of pivot highs / lows (ties: the first one counts)."""
    highs, lows = [], []
    for i in range(w, len(bars) - w):
        hi = bars[i]['h']
        lo = bars[i]['l']
        left, right = bars[i - w:i], bars[i + 1:i + w + 1]
        if all(b['h'] < hi for b in left) and all(b['h'] <= hi for b in right):
            highs.append(i)
        if all(b['l'] > lo for b in left) and all(b['l'] >= lo for b in right):
            lows.append(i)
    return highs, lows


class Line:
    """price = a + b * index."""

    def __init__(self, a, b):
        self.a, self.b = a, b

    def at(self, x):
        return self.a + self.b * x

    @classmethod
    def through(cls, x1, y1, x2, y2):
        b = (y2 - y1) / (x2 - x1)
        return cls(y1 - b * x1, b)


def fit_envelope(points, tol, upper, max_out=0):
    """Best line through two of the points with at most max_out points beyond it
    (upper: beyond = above). A point beyond the line is a false break and is not a touch.

    Returns (line, touch indexes, mean |error| of touches) or None.
    Ranked by touches, then fewer points beyond, then smaller error.
    """
    best = None
    n = len(points)
    for i in range(n):
        for j in range(i + 1, n):
            (x1, y1), (x2, y2) = points[i], points[j]
            line = Line.through(x1, y1, x2, y2)
            out, touches, err = 0, [], 0.0
            for x, y in points:
                d = y - line.at(x)
                if (upper and d > tol) or (not upper and d < -tol):
                    out += 1
                    if out > max_out:
                        break
                elif abs(d) <= tol:
                    touches.append(x)
                    err += abs(d)
            if out > max_out:
                continue
            key = (len(touches), -out, -err / len(touches))
            if best is None or key > best[0]:
                best = (key, line, touches, err / len(touches))
    if best is None:
        return None
    return best[1], best[2], best[3]


def clip(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


# ------------------------------------------------------------------ one candidate
def classify(res_drift, sup_drift, cfg):
    flat, slope = cfg['水平最大漂移'], cfg['斜線最小漂移']
    if abs(res_drift) <= flat and sup_drift >= slope:
        return ASCENDING
    if abs(sup_drift) <= flat and res_drift <= -slope:
        return DESCENDING
    sym = cfg['對稱最小漂移']
    if res_drift <= -sym and sup_drift >= sym:
        ratio = abs(res_drift) / abs(sup_drift)
        if 1 / cfg['對稱最大斜率比'] <= ratio <= cfg['對稱最大斜率比']:
            return SYMMETRICAL
    return None


def evaluate(bars, atr, ph, pl, start, cfg, tf, why=None):
    """Pattern dict for a pattern starting at pivot index `start`, or None.

    why: optional list; the reason a candidate is rejected is appended (for diagnosis).
    """
    def no(reason):
        if why is not None:
            why.append(reason)
        return None

    last = len(bars) - 1
    min_bars, max_bars = cfg['最少根數'][tf], cfg['最長根數'][tf]
    buffer = cfg['突破緩衝'][tf]
    a = atr[last] or atr[start]
    if not a:
        return no('ATR 不足')
    price = bars[last]['c']
    tol = max(cfg['觸碰_ATR倍數'] * a, cfg['觸碰_最小比例'] * price)

    end = last                                    # last bar inside the triangle
    res = sup = None
    for _ in range(2):                            # fit, find the breakout, refit without it
        hs = [(i, bars[i]['h']) for i in ph if start <= i <= end]
        ls = [(i, bars[i]['l']) for i in pl if start <= i <= end]
        if len(hs) < cfg['每線最少觸碰'] or len(ls) < cfg['每線最少觸碰']:
            return no('轉折點不足')
        res = fit_envelope(hs, tol, upper=True, max_out=cfg['擬合最多排除'])
        sup = fit_envelope(ls, tol, upper=False, max_out=cfg['擬合最多排除'])
        if res is None or sup is None:
            return no('畫不出阻力或支撐線')
        r_line, s_line = res[0], sup[0]
        new_end = last
        for k in range(max(res[1][-1], sup[1][-1], start) + 1, last + 1):
            c = bars[k]['c']
            if c > r_line.at(k) * (1 + buffer) or c < s_line.at(k) * (1 - buffer):
                new_end = k - 1
                break
        if new_end == end:
            break
        end = new_end

    r_line, r_touch, r_err = res
    s_line, s_touch, s_err = sup
    if len(r_touch) < cfg['每線最少觸碰'] or len(s_touch) < cfg['每線最少觸碰']:
        return no('觸碰不足')
    if len(r_touch) + len(s_touch) < cfg['合計最少觸碰']:
        return no('觸碰合計不足')
    width = end - start
    if width < min_bars or width > max_bars:
        return no('根數不在範圍')
    first = min(r_touch[0], s_touch[0])
    if first != start or max(r_touch[0], s_touch[0]) - start > cfg['起點最大偏移'] * width:
        return no('起點不是觸碰點或另一條線起太晚')

    # height where both lines are established (the later of the two first touches)
    x0 = max(r_touch[0], s_touch[0])
    h0 = r_line.at(x0) - s_line.at(x0)
    if h0 <= 0 or h0 < cfg['最小高度_ATR'] * a or h0 > cfg['最大高度比例'] * bars[x0]['c']:
        return no('起點高度不合')
    if r_line.b - s_line.b >= 0:
        return no('兩線不收斂')
    apex_x = (s_line.a - r_line.a) / (r_line.b - s_line.b)
    if apex_x <= end:
        return no('頂點已過')
    progress = (end - start) / (apex_x - start)
    if progress < cfg['最少收斂進度']:
        return no('收斂進度不足')

    # drift = how far each line moves between its first and last touch, in starting heights
    res_drift = (r_line.at(r_touch[-1]) - r_line.at(r_touch[0])) / h0
    sup_drift = (s_line.at(s_touch[-1]) - s_line.at(s_touch[0])) / h0
    kind = classify(res_drift, sup_drift, cfg)
    if kind is None:
        return no('不是三角（楔形或通道）')

    # every close inside the pattern between the lines; wicks a little looser, and up to
    # 擬合最多排除 bars may poke out further (the same false breaks the line fit allows)
    c_tol, w_tol = cfg['包覆_收盤容許'], cfg['包覆_影線容許']
    wick_out = 0
    for k in range(start, end + 1):
        b = bars[k]
        r, s = r_line.at(k), s_line.at(k)
        if b['c'] > r * (1 + c_tol) + tol or b['c'] < s * (1 - c_tol) - tol:
            return no('收盤跑出線外')
        if b['h'] > r * (1 + w_tol) + tol or b['l'] < s * (1 - w_tol) - tol:
            wick_out += 1
            if wick_out > cfg['擬合最多排除']:
                return no('影線跑出線外')

    # breakout and what happened after it
    status, b_idx = FORMING, None
    if end < last:
        b_idx = end + 1
        if last - b_idx > cfg['突破最多幾根'][tf]:
            return no('突破太久')
        up = bars[b_idx]['c'] > r_line.at(b_idx)
        status = BREAKOUT_UP if up else BREAKOUT_DOWN
        fall = cfg['回落上限'] * h0
        for k in range(b_idx + 1, last + 1):
            c = bars[k]['c']
            if (up and c < r_line.at(k) - fall) or (not up and c > s_line.at(k) + fall):
                return no('突破後回落')
    elif (last - start) / (apex_x - start) >= 1:
        return no('走到頂點沒突破')

    # midline crossings inside the pattern (型態填滿)
    crossings, side = 0, 0
    for k in range(start, end + 1):
        mid = (r_line.at(k) + s_line.at(k)) / 2
        s_now = 1 if bars[k]['c'] >= mid else -1
        if side and s_now != side:
            crossings += 1
        side = s_now

    h_end = r_line.at(end) - s_line.at(end)
    converge = h_end / h0
    cur_r, cur_s = r_line.at(last), s_line.at(last)
    close = bars[last]['c']

    # ---- score
    touch_score = 20 * clip((len(r_touch) + len(s_touch) - 4) / 4)
    fit_score = 15 * clip(1 - ((r_err + s_err) / 2) / tol)
    convergence_score = 20 * clip(1 - abs(converge - cfg['理想收斂比']) / 0.6)
    fill_score = 15 * clip(crossings / 6)
    if status == FORMING:
        dist = min(abs(cur_r - close), abs(close - cur_s)) / max(cur_r - cur_s, 1e-9)
        breakout_score = 20 * clip(1 - 2 * dist) * clip(progress / cfg['接近頂點進度'])
    else:
        breakout_score = 20.0
    if kind == SYMMETRICAL:
        ratio = abs(res_drift) / abs(sup_drift)
        clarity = 1 - abs(math.log(ratio)) / math.log(cfg['對稱最大斜率比'])
    else:
        flat_d, slope_d = (res_drift, sup_drift) if kind == ASCENDING else (sup_drift, res_drift)
        clarity = 0.5 * (1 - abs(flat_d) / cfg['水平最大漂移']) + 0.5 * clip(abs(slope_d) / 0.6)
    clarity_score = 10 * clip(clarity)
    parts = {'觸碰次數': round(touch_score, 2), '貼線程度': round(fit_score, 2),
             '收斂程度': round(convergence_score, 2), '型態填滿': round(fill_score, 2),
             '突破／接近突破': round(breakout_score, 2), '類型明確': round(clarity_score, 2)}

    # ---- target and invalidation
    if status == FORMING:
        direction = 'up' if BIAS[kind] in ('up', 'neutral') else 'down'
        basis = cur_r if direction == 'up' else cur_s
    else:
        direction = 'up' if status == BREAKOUT_UP else 'down'
        basis = r_line.at(b_idx) if direction == 'up' else s_line.at(b_idx)
    hit = cfg['達標率'][kind][direction]
    sign = 1 if direction == 'up' else -1
    if direction == 'up':
        invalid = bars[s_touch[-1]]['l']
        invalid_label = '跌破型態內最後一個低點'
    elif kind == ASCENDING:
        invalid = r_line.at(last)
        invalid_label = '站回阻力線'
    else:
        invalid = bars[r_touch[-1]]['h']
        invalid_label = '站上型態內最後一個高點'

    touches = sorted([(x, bars[x]['h'], 'resistance') for x in r_touch] +
                     [(x, bars[x]['l'], 'support') for x in s_touch])
    return {
        '類型': kind, '狀態': status, '分數': round(sum(parts.values()), 2), '分數拆解': parts,
        'start': start, 'end': end, 'last': last, 'breakout': b_idx, 'apex_x': apex_x,
        '阻力線': (r_line.a, r_line.b), '支撐線': (s_line.a, s_line.b),
        '觸碰': touches, '阻力觸碰': len(r_touch), '支撐觸碰': len(s_touch),
        '收斂進度': round(progress, 4), '目前收斂進度': round((last - start) / (apex_x - start), 4),
        '接近頂點': progress >= cfg['接近頂點進度'], '收斂比': round(converge, 4),
        '起點寬度': round(h0, 4), '起點寬度%': round(h0 / bars[x0]['c'], 4),
        '阻力起點': r_touch[0], '支撐起點': s_touch[0],
        '型態根數': width + 1, '頂點在幾根後': round(apex_x - last, 1),
        '目前價': close, '目前阻力': round(cur_r, 4), '目前支撐': round(cur_s, 4),
        '距阻力': round(close / cur_r - 1, 4), '距支撐': round(close / cur_s - 1, 4),
        '目標方向': direction, '目標為預估': status == FORMING, '突破價': round(basis, 4),
        '目標價': round(basis + sign * h0, 4), '保守目標': round(basis + sign * h0 * hit, 4),
        '達標率': hit, '失效價': round(invalid, 4), '失效說明': invalid_label,
        '中線穿越': crossings, '突破後根數': None if b_idx is None else last - b_idx,
    }


def detect(bars, cfg, tf):
    """Best triangle of one stock on one timeframe, or None."""
    need = cfg['最少根數'][tf] + 2 * cfg['轉折點窗格'][tf] + cfg['ATR天數']
    if len(bars) < need:
        return None
    atr = atr_series(bars, cfg['ATR天數'])
    ph, pl = pivots(bars, cfg['轉折點窗格'][tf])
    last = len(bars) - 1
    earliest = last - cfg['最長根數'][tf] - cfg['突破最多幾根'][tf]
    best = None
    for start in sorted(set(ph) | set(pl)):
        if start < earliest or last - start < cfg['最少根數'][tf]:
            continue
        p = evaluate(bars, atr, ph, pl, start, cfg, tf)
        if p is not None and (best is None or p['分數'] > best['分數']):
            best = p
    return best


def weekly(daily):
    """Weekly bars from daily ones (ISO weeks; the current week is still forming).
    't' is the week's first trading day, 'last_day' its latest one."""
    out = []
    for b in daily:
        key = b['t'].isocalendar()[:2]
        if out and out[-1]['key'] == key:
            w = out[-1]
            w['h'] = max(w['h'], b['h'])
            w['l'] = min(w['l'], b['l'])
            w['c'] = b['c']
            w['v'] += b['v']
            w['last_day'] = b['t']
        else:
            out.append({'key': key, 't': b['t'], 'last_day': b['t'], 'o': b['o'], 'h': b['h'],
                        'l': b['l'], 'c': b['c'], 'v': b['v']})
    return out


# ------------------------------------------------------------------ 近期趨勢線 (pinned charts without a triangle)
def _side_line(bars, piv, key, upper, lo_idx, tol, max_out):
    """Trend line through the latest pivot and one earlier pivot of the window, with no pivot of
    the window beyond it (up to max_out false breaks). Ranked by touches, then the longer line.
    When the latest pivot is the window's extreme no such line exists: a horizontal line there.
    Returns (Line, touch indexes, anchor index) or None."""
    pts = [i for i in piv if i >= lo_idx]
    if not pts:
        return None
    j = pts[-1]
    best = None
    for i in pts[:-1]:
        line = Line.through(i, bars[i][key], j, bars[j][key])
        out, touches = 0, []
        for x in pts:
            if x < i:
                continue
            d = bars[x][key] - line.at(x)
            if (upper and d > tol) or (not upper and d < -tol):
                out += 1
            elif abs(d) <= tol:
                touches.append(x)
        if out > max_out:
            continue
        rank = (len(touches), -i)
        if best is None or rank > best[0]:
            best = (rank, line, touches, i)
    if best is None:
        return Line(bars[j][key], 0.0), [j], j
    return best[1], best[2], best[3]


def recent_extremes(bars, w):
    """Pivots near the end that do not have w bars on their right yet: the bar is above (below)
    the w bars on its left and not below (above) any bar after it. The forming last bar is excluded."""
    highs, lows = [], []
    last = len(bars) - 1
    for i in range(max(w, last - w + 1), last):
        left, right = bars[i - w:i], bars[i + 1:]
        if all(b['h'] < bars[i]['h'] for b in left) and all(b['h'] <= bars[i]['h'] for b in right):
            highs.append(i)
        if all(b['l'] > bars[i]['l'] for b in left) and all(b['l'] >= bars[i]['l'] for b in right):
            lows.append(i)
    return highs, lows


def trendlines(bars, cfg, tf):
    """Recent resistance and support lines of any shape (channel, wedge, broadening...).

    Uses the pivots of the last 趨勢線根數 bars. Returns a dict shaped like a triangle result
    (lines, touches, current line values) with 狀態 'trend', or None without enough bars.
    """
    w = cfg['轉折點窗格'][tf]
    n = cfg['趨勢線根數'][tf]
    if len(bars) < 2 * w + 10:
        return None
    last = len(bars) - 1
    lo_idx = max(0, last - n)
    atr = atr_series(bars, cfg['ATR天數'])
    a = atr[last] or 0.0
    tol = max(cfg['觸碰_ATR倍數'] * a, cfg['觸碰_最小比例'] * bars[last]['c'])
    ph, pl = pivots(bars, w)
    eh, el = recent_extremes(bars, w)
    ph = sorted(set(ph) | set(eh))
    pl = sorted(set(pl) | set(el))
    res = _side_line(bars, ph, 'h', True, lo_idx, tol, cfg['趨勢線_最多排除'])
    sup = _side_line(bars, pl, 'l', False, lo_idx, tol, cfg['趨勢線_最多排除'])
    if res is None or sup is None:
        return None
    r_line, r_touch, r_start = res
    s_line, s_touch, s_start = sup
    close = bars[last]['c']
    cur_r, cur_s = r_line.at(last), s_line.at(last)
    r_pct = r_line.b / close * 100                          # % of price per bar
    s_pct = s_line.b / close * 100
    flat = cfg['趨勢線_水平門檻%'][tf]

    def word(p):
        return '持平' if abs(p) < flat else ('往上' if p > 0 else '往下')

    widening = (cur_r - cur_s) > (r_line.at(min(r_start, s_start)) - s_line.at(min(r_start, s_start)))
    rw, sw = word(r_pct), word(s_pct)
    if rw == sw and rw != '持平':
        # same direction: about the same slope = 通道; otherwise widening = 擴散, narrowing = 楔形
        ratio = abs(r_pct) / abs(s_pct)
        if 1 / cfg['趨勢線_通道斜率比'] <= ratio <= cfg['趨勢線_通道斜率比']:
            kind = '通道'
        else:
            kind = '擴散' if widening else '楔形'
        shape = ('上升' if rw == '往上' else '下降') + kind
    elif rw == '往下' and sw == '往上':
        shape = '收斂'
    elif rw == '往上' and sw == '往下':
        shape = '擴散'
    else:
        shape = f'壓力{rw}／支撐{sw}'
    touches = sorted([(x, bars[x]['h'], 'resistance') for x in r_touch] +
                     [(x, bars[x]['l'], 'support') for x in s_touch])
    return {'狀態': 'trend', '類型名稱': shape, 'last': last,
            '阻力線': (r_line.a, r_line.b), '支撐線': (s_line.a, s_line.b),
            '阻力起點': r_start, '支撐起點': s_start, '觸碰': touches,
            '目前價': close, '目前阻力': round(cur_r, 4), '目前支撐': round(cur_s, 4),
            '距阻力': round(close / cur_r - 1, 4) if cur_r else None,
            '距支撐': round(close / cur_s - 1, 4) if cur_s else None,
            '阻力每根%': round(r_pct, 3), '支撐每根%': round(s_pct, 3),
            '突破壓力': close > cur_r, '跌破支撐': close < cur_s}
