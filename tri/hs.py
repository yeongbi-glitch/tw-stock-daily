"""頭肩底 (inverse head and shoulders) detection (pure functions, no downloads).

bars = ascending list of dicts {'t': date, 'o','h','l','c','v'} for one timeframe (日線 or 週線).

Five points, all found on the bars' lows / highs:
  LS 左肩  a pivot low
  N1 頸線點  the highest high between LS and H
  H  頭    a pivot low below both shoulders
  N2 頸線點  the highest high between H and RS
  RS 右肩  a pivot low after N2 (確認＝它右邊已有 轉折點窗格 根 K 線的低點都比它高)
            or, when no confirmed one exists yet, the lowest low since N2 (暫定 → 右肩形成中)
頸線 = the line through N1 and N2. 頸線斜率 = N2 / N1 - 1: 水平 when within ± 頸線水平門檻, else 上升 / 下降.

狀態  forming   右肩形成中  RS is provisional
      watchlist 右肩已確認  RS confirmed, no breakout yet (within 右肩後最多幾根)
      confirmed 已突破      RS confirmed and a later bar's high crossed the neckline by 突破緩衝
                            (within 突破後最多幾根)
Basic shape: RS is the lowest low since N2, no close below H after H, |N2 / N1 - 1| <= 頸線斜率最大,
H below both shoulders by at least 頭最小突出 x 頭高; the shoulders within 肩差上限 x 頭高
of each other; RS-H and H-LS within 時間對稱上限 times of each other; optionally (左肩前需下跌) a decline into the
pattern (a close above the neckline level within as many bars before LS as LS→H).
Shape checks (all must pass; 頭高 = ln(neckline at H) - ln(H)):
  V1  inside every leg (LS→N1→H→N2→RS) the largest counter move < V1 x 頭高 (no bigger swing hidden)
  V2  closes stay near the 5-point skeleton: mean |ln close - skeleton| < V2 x 頭高
  V3a no close above the neckline between N1 and RS (by more than V3a)
  V3b not run away: the latest close is above the neckline by less than V3b x 頭高
  V3c after a breakout, no fall back below the neckline by more than V3c x 頭高
  V4  distance to 標準型態 (amplitude 80 %, time 20 %) < V4
Score (100) = 左右肩對稱 30 + 頭部深度 25 + 頸線平緩 25 + 突破／接近頸線 20.
形狀分 (0-100) = how far V1 and V2 are from their limits (0 = just at the limit).
TP1 = log Fibonacci 1.414 with H = 0 and the neckline midpoint = 1; TP2 = 突破價 x (1 + 頭到頸線漲幅);
失效價 = H (頭部低點).
"""
import math

FORMING, WATCHLIST, CONFIRMED = 'forming', 'watchlist', 'confirmed'
STATUS_LABEL = {FORMING: '右肩形成中', WATCHLIST: '右肩已確認', CONFIRMED: '已突破'}
NECK_LABEL = {'down': '下降', 'flat': '水平', 'up': '上升'}
POINTS = ('LS', 'N1', 'H', 'N2', 'RS')


def clip(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def pivot_lows(bars, w):
    """Confirmed pivot lows: below the w bars on the left and not above the w bars on the right."""
    out = []
    for i in range(w, len(bars) - w):
        lo = bars[i]['l']
        if all(b['l'] > lo for b in bars[i - w:i]) and all(b['l'] >= lo for b in bars[i + 1:i + w + 1]):
            out.append(i)
    return out


def argmax_high(bars, a, b):
    """Index of the highest high in bars[a..b] (inclusive); the first one on ties."""
    best = a
    for k in range(a, b + 1):
        if bars[k]['h'] > bars[best]['h']:
            best = k
    return best


def counter_move(bars, a, b, rising):
    """Largest move against the leg's direction inside bars[a..b], in log price."""
    worst, extreme = 0.0, None
    for k in range(a, b + 1):
        if rising:
            extreme = bars[k]['h'] if extreme is None else max(extreme, bars[k]['h'])
            worst = max(worst, math.log(extreme) - math.log(bars[k]['l']))
        else:
            extreme = bars[k]['l'] if extreme is None else min(extreme, bars[k]['l'])
            worst = max(worst, math.log(bars[k]['h']) - math.log(extreme))
    return worst


def evaluate(bars, pts, provisional, cfg, tf, why=None):
    """Pattern dict for the five indexes pts = (LS, N1, H, N2, RS), or None (reason appended to why)."""
    def no(reason):
        if why is not None:
            why.append(reason)
        return None

    ls, n1, h, n2, rs = pts
    last = len(bars) - 1
    p = {k: (bars[i]['h'] if k in ('N1', 'N2') else bars[i]['l']) for k, i in zip(POINTS, pts)}
    if min(p.values()) <= 0:
        return no('價格不合')
    if not (p['H'] < p['LS'] and p['H'] < p['RS']):
        return no('頭不是最低點')
    span = rs - ls
    if span < cfg['最少根數'][tf] or span > cfg['最長根數'][tf]:
        return no('型態長度不合')
    if any(bars[k]['l'] < p['RS'] for k in range(n2 + 1, last + 1)):
        return no('右肩不是 N2 之後的最低點')
    if any(bars[k]['c'] < p['H'] for k in range(h + 1, last + 1)):
        return no('收盤跌破頭部低點')
    if abs(p['N2'] / p['N1'] - 1) > cfg['頸線斜率最大']:
        return no('頸線太斜')

    slope = (math.log(p['N2']) - math.log(p['N1'])) / (n2 - n1)       # neckline in log price
    neck = lambda x: math.exp(math.log(p['N1']) + slope * (x - n1))
    head_h = math.log(neck(h)) - math.log(p['H'])                      # 頭高
    if head_h <= 0:
        return no('頭高不足')
    drop_left = 1 - p['LS'] / p['N1']
    drop_right = 1 - p['RS'] / p['N2']
    if min(drop_left, drop_right) < cfg['肩最小跌幅']:
        return no('肩太淺')
    depth = (math.log(min(p['LS'], p['RS'])) - math.log(p['H'])) / head_h
    if depth < cfg['頭最小突出']:
        return no('頭不夠突出')
    shoulder_of_head = abs(math.log(p['LS']) - math.log(p['RS'])) / head_h
    if shoulder_of_head > cfg['肩差上限']:
        return no('兩肩高低差太大')
    t_ratio = (rs - h) / (h - ls)
    if not (1 / cfg['時間對稱上限'] <= t_ratio <= cfg['時間對稱上限']):
        return no('左右時間不對稱')
    # a bottom pattern needs a decline into it: within as many bars before LS as LS→H,
    # some close was above the neckline level at LS
    if cfg.get('左肩前需下跌'):
        lead = max(0, ls - (h - ls))
        if ls - lead < cfg['轉折點窗格'][tf] or max(b['c'] for b in bars[lead:ls]) < neck(ls):
            return no('左肩前沒有下跌')

    # V1: no bigger counter swing inside any leg
    legs = [(ls, n1, True), (n1, h, False), (h, n2, True), (n2, rs, False)]
    v1 = max(counter_move(bars, a, b, up) for a, b, up in legs) / head_h
    # V2: closes near the skeleton LS-N1-H-N2-RS (log price, piecewise linear)
    dev = []
    prices = [p[k] for k in POINTS]
    for j in range(len(pts) - 1):
        a, b = pts[j], pts[j + 1]
        ya, yb = math.log(prices[j]), math.log(prices[j + 1])
        for k in range(a, b + 1):
            y = ya + (yb - ya) * (k - a) / (b - a)
            dev.append(abs(math.log(bars[k]['c']) - y))
    v2 = (sum(dev) / len(dev)) / head_h
    # V3a: clean neckline between N1 and RS
    v3a = max(math.log(bars[k]['c']) - math.log(neck(k)) for k in range(n1 + 1, rs + 1))
    # V4: distance to a textbook shape. Amplitude of each point = (ln price - ln H) / (ln neckline
    # midpoint - ln H); time = position between LS (0) and RS (1). Weighted 80 % amplitude, 20 % time.
    tpl = cfg['標準型態']
    mid_log = (math.log(p['N1']) + math.log(p['N2'])) / 2
    amp = [(math.log(p[k]) - math.log(p['H'])) / (mid_log - math.log(p['H'])) for k in POINTS]
    pos = [(i - ls) / (rs - ls) for i in pts]
    v4 = (0.8 * sum(abs(a - b) for a, b in zip(amp, tpl['振幅'])) / 5 +
          0.2 * sum(abs(a - b) for a, b in zip(pos, tpl['時間'])) / 5)
    lim = cfg['形狀驗證']
    for name, value in (('V1', v1), ('V2', v2), ('V3a', v3a), ('V4', v4)):
        if value > lim[name]:
            return no(f'{name} 不通過')

    # breakout: a bar's high above the neckline by 突破緩衝, after RS
    buffer = cfg['突破緩衝']
    b_idx = None
    for k in range(rs + 1, last + 1):
        if bars[k]['h'] > neck(k) * (1 + buffer):
            b_idx = k
            break
    close = bars[last]['c']
    v3b = (math.log(close) - math.log(neck(last))) / head_h
    if v3b > lim['V3b']:
        return no('V3b 漲過頭')
    v3c = None
    if b_idx is not None:
        v3c = max(0.0, max(math.log(neck(k)) - math.log(bars[k]['c']) for k in range(b_idx, last + 1))) / head_h
        if v3c > lim['V3c']:
            return no('V3c 突破後跌回')

    if provisional:
        status = FORMING
    elif b_idx is not None:
        status = CONFIRMED
        if last - b_idx > cfg['突破後最多幾根'][tf]:
            return no('突破太久')
    else:
        status = WATCHLIST
        if last - rs > cfg['右肩後最多幾根'][tf]:
            return no('右肩之後太久沒突破')

    # ---- score
    neck_change = p['N2'] / p['N1'] - 1
    cur_neck = neck(last)
    dist = abs(close / cur_neck - 1)
    parts = {
        '左右肩對稱': round(30 * clip(1 - shoulder_of_head / cfg['肩差上限']), 2),
        '頭部深度': round(25 * clip(depth / cfg['理想頭突出']), 2),
        '頸線平緩': round(25 * clip(1 - abs(neck_change) / cfg['頸線斜率上限']), 2),
        '突破／接近頸線': round(20.0 if status == CONFIRMED else 20 * clip(1 - dist / cfg['接近頸線範圍']), 2),
    }
    # 形狀分: average distance of V1 and V2 from their limits (0 = at the limit, 100 = perfect)
    shape_score = round(100 * (clip(1 - v1 / lim['V1']) + clip(1 - v2 / lim['V2'])) / 2, 2)

    # ---- targets
    mid = (p['N1'] + p['N2']) / 2
    tp1 = math.exp(math.log(p['H']) + cfg['TP1斐波那契'] * (math.log(mid) - math.log(p['H'])))
    head_rise = neck(h) / p['H'] - 1
    basis = neck(b_idx) if b_idx is not None else cur_neck
    tp2 = basis * (1 + head_rise)
    flat = cfg['頸線水平門檻']
    trend = 'flat' if abs(neck_change) < flat else ('up' if neck_change > 0 else 'down')
    confirm_at = None if provisional else rs + cfg['轉折點窗格'][tf]
    checks = [('V1', v1, lim['V1']), ('V2', v2, lim['V2']), ('V3a', v3a, lim['V3a']), ('V3b', v3b, lim['V3b']),
              ('V3c', v3c, lim['V3c']), ('V4', v4, lim['V4'])]
    return {
        '狀態': status, '暫定右肩': provisional, '分數': round(sum(parts.values()), 2), '分數拆解': parts,
        '形狀分': shape_score, '形狀驗證': [(n, None if v is None else round(v, 4), l) for n, v, l in checks],
        '點': {k: i for k, i in zip(POINTS, pts)}, '價': {k: round(v, 4) for k, v in p.items()},
        '頸線': (n1, p['N1'], n2, p['N2']), 'last': last, 'breakout': b_idx, 'confirm_at': confirm_at,
        '頸線斜率': round(neck_change, 4), '頸線趨勢': trend,
        '左肩跌幅': round(drop_left, 4), '右肩跌幅': round(drop_right, 4), '頭到頸線漲幅': round(head_rise, 4),
        '肩差比': round(shoulder_of_head, 4), '頭突出': round(depth, 4),
        '目前價': close, '目前頸線': round(cur_neck, 4), '距頸線': round(close / cur_neck - 1, 4),
        '突破價': round(basis, 4), 'TP1': round(tp1, 4), 'TP2': round(tp2, 4), '失效價': p['H'],
        '突破後根數': None if b_idx is None else last - b_idx, '右肩後根數': last - rs,
    }


def provisional_rs(bars, lows, h, w):
    """暫定右肩 after head h: the lowest low since the highest high after h, when it has fewer than w
    bars on its right (so it cannot be a confirmed pivot yet) and no confirmed pivot low came after
    that high. None when there is no such bar."""
    last = len(bars) - 1
    if last - h < 3:
        return None
    n2 = argmax_high(bars, h + 1, last)
    if n2 >= last or any(x > n2 for x in lows):
        return None
    rp = min(range(n2 + 1, last + 1), key=lambda k: bars[k]['l'])
    return rp if rp > last - w else None


def detect(bars, cfg, tf, why=None):
    """Best 頭肩底 of one stock on one timeframe (highest score), or None."""
    w = cfg['轉折點窗格'][tf]
    last = len(bars) - 1
    if last < cfg['最少根數'][tf] + 2 * w:
        return None
    lows = pivot_lows(bars, w)
    earliest = last - cfg['最長根數'][tf] - cfg['右肩後最多幾根'][tf]
    best = None
    for hi, h in enumerate(lows):
        if h < earliest:
            continue
        # right shoulders: confirmed pivot lows after H, plus a provisional one
        rights = [(r, False) for r in lows[hi + 1:]]
        rp = provisional_rs(bars, lows, h, w)
        if rp is not None:
            rights.append((rp, True))
        for ls in lows[:hi]:
            if ls < earliest or h - ls < 2:
                continue
            n1 = argmax_high(bars, ls + 1, h - 1)
            for rs, provisional in rights:
                if rs - h < 2:
                    continue
                n2 = argmax_high(bars, h + 1, rs - 1)
                if n2 <= h or n2 >= rs:
                    continue
                p = evaluate(bars, (ls, n1, h, n2, rs), provisional, cfg, tf, why)
                if p is not None and (best is None or p['分數'] > best['分數']):
                    best = p
    return best
