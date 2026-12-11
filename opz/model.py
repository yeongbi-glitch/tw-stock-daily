"""台指選擇權結算區間：OI 莊家獲利區 × 內外盤獲利區 雙模型（只用一天的盤後資料）。

資料（期交所盤後下載）：
  optDataDown  TXO 每日行情：各履約價 Call/Put 的結算價、未沖銷契約數（OI）
  futDataDown  TX  每日行情：近月收盤價、OI（判斷新倉或平倉）
  Daily_YYYY_MM_DD.csv  期貨逐筆成交（近 30 個交易日）：用來分內盤／外盤

模型（依使用者提供的步驟）：
  OI 莊家獲利區  下緣 = Put 最大 OI 履約價 − 該 Put 結算價（賣方損益兩平）
                 上緣 = Call 最大 OI 履約價 + 該 Call 結算價
                 中心 = Max Pain（各履約價下買方總賠付最小的點）
  內外盤獲利區  逐筆以 tick rule 分外盤（主動買）／內盤（主動賣），
                 依「價格方向 × 內外盤力道 × 期貨 OI 增減」四種情境定區間：
                   新多單  [外盤均價, Call 最大 OI 履約價]
                   空單回補 [外盤均價, max(Max Pain, 當日高)]
                   新空單  [Put 最大 OI 履約價, 內盤均價]
                   多單停損 [min(Max Pain, 當日低), 內盤均價]
                   方向不一致  [當日低, 當日高]
  重疊區         兩區交集；中點 = 研究中心；縮減 = 1 − 重疊寬 / OI 寬
  預期波動區間   前日期貨收盤 ± 價平 Call + Put 結算價（市場替到期前定價的波動）

只用標準函式庫，所有價格以 float 計算、輸出四捨五入到整數點。
"""
import csv
import io
from dataclasses import dataclass, field
from datetime import date, timedelta

DAY_START = 84500          # 日盤 08:45:00
DAY_END = 134500           # 日盤 13:45:00
BUY_RATIO_STRONG = 0.55    # 外盤比 ≥ 55% 視為多方積極（使用者給的門檻）


# ------------------------------------------------------------------ 工具
def _num(text):
    """'1,234' / '-' / '' → float 或 None。"""
    t = (text or '').strip().replace(',', '')
    if t in ('', '-', '--'):
        return None
    try:
        return float(t)
    except ValueError:
        return None


def _decode(raw):
    """期交所 CSV 多為 cp950；失敗再試 UTF-8。"""
    if isinstance(raw, str):
        return raw
    try:
        return raw.decode('cp950')
    except UnicodeDecodeError:
        return raw.decode('utf-8-sig', errors='replace')


def _rows(raw):
    """CSV → list[dict]；欄名去空白，值去空白。"""
    reader = csv.reader(io.StringIO(_decode(raw)))
    header = None
    out = []
    for rec in reader:
        rec = [c.strip() for c in rec]
        if not any(rec):
            continue
        if header is None:
            header = rec
            continue
        out.append(dict(zip(header, rec)))
    return out


def _pick(row, *names):
    """依多個可能欄名取值（期交所欄名偶有差異）。"""
    for n in names:
        if n in row:
            return row[n]
    return ''


def _ymd(text):
    t = text.strip().replace('-', '/')
    if '/' in t:
        y, m, d = t.split('/')
    else:
        y, m, d = t[:4], t[4:6], t[6:8]
    return date(int(y), int(m), int(d))


# ------------------------------------------------------------------ 契約到期日
def _nth_weekday(y, m, weekday, n):
    """y 年 m 月第 n 個星期 weekday（0=一）。"""
    d = date(y, m, 1)
    d += timedelta(days=(weekday - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def expiry_of(code):
    """'202612W2' → 第 2 個週三；'202612F1' → 第 1 個週五；'202612' → 第 3 個週三。
    未處理國定假日順延（以實際交易日資料為準時可再修正）。"""
    code = code.strip()
    y, m = int(code[:4]), int(code[4:6])
    tail = code[6:]
    if tail == '':
        return _nth_weekday(y, m, 2, 3)
    kind, n = tail[0].upper(), int(tail[1:])
    return _nth_weekday(y, m, 4 if kind == 'F' else 2, n)


def label_of(code):
    """'202612W2' → '12W2'；月選 '202612' → '12M'。"""
    code = code.strip()
    return code[4:6] + (code[6:] if len(code) > 6 else 'M')


# ------------------------------------------------------------------ 選擇權
@dataclass
class Strike:
    k: float
    call_oi: float = 0.0
    put_oi: float = 0.0
    call_px: float = 0.0       # 結算價（無則收盤價）
    put_px: float = 0.0


def parse_options(raw, trade_day, contract):
    """抽出 trade_day 日盤、指定到期契約的各履約價。回傳依履約價排序的 list[Strike]。"""
    book = {}
    for r in _rows(raw):
        if _pick(r, '契約') != 'TXO':
            continue
        if _pick(r, '交易時段') not in ('', '一般'):
            continue
        try:
            if _ymd(_pick(r, '交易日期')) != trade_day:
                continue
        except (ValueError, IndexError):
            continue
        if _pick(r, '到期月份(週別)').replace(' ', '') != contract:
            continue
        k = _num(_pick(r, '履約價'))
        if k is None:
            continue
        s = book.setdefault(k, Strike(k))
        oi = _num(_pick(r, '未沖銷契約數', '未沖銷契約量')) or 0.0
        px = _num(_pick(r, '結算價'))
        if px is None:
            px = _num(_pick(r, '收盤價')) or 0.0
        if _pick(r, '買賣權') in ('買權', 'Call', 'C'):
            s.call_oi, s.call_px = oi, px
        else:
            s.put_oi, s.put_px = oi, px
    return [book[k] for k in sorted(book)]


def nearest_contract(raw, trade_day):
    """trade_day 當天仍在交易、到期日最近（且 > trade_day）的 TXO 契約 → (代碼, 到期日)。
    優先用檔案內的「契約到期日」欄（已含假日順延），沒有才用規則推算。"""
    best = None
    for r in _rows(raw):
        if _pick(r, '契約') != 'TXO':
            continue
        try:
            if _ymd(_pick(r, '交易日期')) != trade_day:
                continue
        except (ValueError, IndexError):
            continue
        code = _pick(r, '到期月份(週別)').replace(' ', '')
        if not code[:6].isdigit():
            continue
        exp_txt = _pick(r, '契約到期日')
        exp = _ymd(exp_txt) if len(exp_txt) == 8 else expiry_of(code)
        if exp > trade_day and (best is None or exp < best[1]):
            best = (code, exp)
    return best


def max_pain(strikes):
    """回傳 (S*, 各履約價總賠付 list)。總賠付 = ΣCall 內含價值×OI + ΣPut 內含價值×OI。"""
    pain = []
    for s in strikes:
        call = sum(max(0.0, s.k - x.k) * x.call_oi for x in strikes)
        put = sum(max(0.0, x.k - s.k) * x.put_oi for x in strikes)
        pain.append(call + put)
    i = min(range(len(pain)), key=pain.__getitem__)
    return strikes[i].k, pain


def top2(strikes, attr):
    """OI 最大與次大的履約價（同 OI 取較接近價平者無法判斷，取較小履約價）。"""
    ranked = sorted(strikes, key=lambda s: (-getattr(s, attr), s.k))
    return ranked[0], (ranked[1] if len(ranked) > 1 else ranked[0])


# ------------------------------------------------------------------ 期貨
@dataclass
class FutDay:
    close: float
    oi: float
    high: float
    low: float


def parse_futures(raw):
    """TX 日盤 → {date: {月份代碼: (成交量, FutDay)}}，保留每個月份，換月時才能同合約比 OI。"""
    out = {}
    for r in _rows(raw):
        if _pick(r, '契約') != 'TX' or _pick(r, '交易時段') not in ('', '一般'):
            continue
        code = _pick(r, '到期月份(週別)').replace(' ', '')
        if '/' in code or not code.isdigit():
            continue                                   # 跳過價差單
        try:
            d = _ymd(_pick(r, '交易日期'))
        except (ValueError, IndexError):
            continue
        vol = _num(_pick(r, '成交量')) or 0.0
        c, h, lo = _num(_pick(r, '收盤價')), _num(_pick(r, '最高價')), _num(_pick(r, '最低價'))
        oi = _num(_pick(r, '未沖銷契約數', '未沖銷契約量'))
        if None in (c, h, lo, oi):
            continue
        out.setdefault(d, {})[code] = (vol, FutDay(c, oi, h, lo))
    return out


def futures_pair(fut, trade_day):
    """回傳 (月份, 今日, 前一日)：今日成交量最大的月份，前一日取「同一月份」。"""
    days = sorted(d for d in fut if d <= trade_day)
    if len(days) < 2 or days[-1] != trade_day:
        raise ValueError(f'{trade_day}: 期貨日資料不足')
    code = max(fut[trade_day], key=lambda c: fut[trade_day][c][0])
    prev = fut[days[-2]].get(code)
    if prev is None:
        raise ValueError(f'{trade_day}: 前一日沒有 {code}')
    return code, fut[trade_day][code][1], prev[1]


@dataclass
class Flow:
    buy: float = 0.0           # 外盤口數
    sell: float = 0.0          # 內盤口數
    buy_val: float = 0.0       # Σ價×量（算均價）
    sell_val: float = 0.0

    @property
    def buy_ratio(self):
        tot = self.buy + self.sell
        return self.buy / tot if tot else 0.5

    @property
    def buy_vwap(self):
        return self.buy_val / self.buy if self.buy else None

    @property
    def sell_vwap(self):
        return self.sell_val / self.sell if self.sell else None


def parse_ticks(raw, contract=None):
    """逐筆成交 → Flow。只取 TX 日盤、單一月份（預設取成交最多者）。
    tick rule：價 > 前筆 → 外盤；價 < 前筆 → 內盤；平盤沿用前一筆判定。
    成交數量欄為買賣雙邊合計（B+S），故除以 2。"""
    ticks = {}
    for r in _rows(raw):
        if _pick(r, '商品代號') != 'TX':
            continue
        code = _pick(r, '到期月份(週別)').replace(' ', '')
        if '/' in code:
            continue
        t = _num(_pick(r, '成交時間'))
        p = _num(_pick(r, '成交價格'))
        q = _num(_pick(r, '成交數量(B+S)', '成交數量'))
        if None in (t, p, q) or not DAY_START <= t <= DAY_END:
            continue
        ticks.setdefault(code, []).append((t, p, q / 2.0))
    if not ticks:
        return Flow()
    if contract is None:
        contract = max(ticks, key=lambda c: sum(x[2] for x in ticks[c]))
    flow = Flow()
    prev_p, side = None, 0
    for _, p, q in ticks.get(contract, []):     # 檔案已依時間排序；穩定排序不打亂同秒
        if prev_p is not None:
            if p > prev_p:
                side = 1
            elif p < prev_p:
                side = -1
        prev_p = p
        if side > 0:
            flow.buy += q
            flow.buy_val += p * q
        elif side < 0:
            flow.sell += q
            flow.sell_val += p * q
        # 第一筆、或開盤後仍無方向者不計入
    return flow


# ------------------------------------------------------------------ 模型
REGIME_TEXT = {
    'new_long': '新多單主動追價',
    'short_cover': '空單停損回補',
    'new_short': '新空單主動殺盤',
    'long_stop': '多單停損平倉',
    'mixed': '價量方向不一致',
}


@dataclass
class Zone:
    lo: float
    hi: float

    @property
    def width(self):
        return self.hi - self.lo

    @property
    def mid(self):
        return (self.lo + self.hi) / 2.0

    def contains(self, x):
        return self.lo <= x <= self.hi

    def intersect(self, other):
        lo, hi = max(self.lo, other.lo), min(self.hi, other.hi)
        return Zone(lo, hi) if lo <= hi else None

    def miss(self, x):
        """x 在區間外的距離（區間內為 0）。"""
        return 0.0 if self.contains(x) else min(abs(x - self.lo), abs(x - self.hi))


@dataclass
class Result:
    trade_day: date
    contract: str
    expiry: date
    oi_zone: Zone
    center: float                      # Max Pain
    call_k: float
    call_k2: float
    put_k: float
    put_k2: float
    flow_zone: Zone
    regime: str
    buy_ratio: float
    fut_close: float
    fut_oi_chg: float
    overlap: Zone = None
    atm: float = None                  # 價平履約價
    straddle: float = None             # 價平 Call + Put
    settle: float = None               # 實際結算（事後填入）
    notes: list = field(default_factory=list)

    @property
    def label(self):
        return label_of(self.contract)

    @property
    def expected(self):
        """預期波動區間（無價平報價時為 None）。"""
        if self.straddle is None:
            return None
        return Zone(self.fut_close - self.straddle, self.fut_close + self.straddle)

    @property
    def shrink(self):
        if self.overlap is None or self.oi_zone.width <= 0:
            return None
        return 1.0 - self.overlap.width / self.oi_zone.width


NEAR_PTS = 2000            # 牆只找前日收盤上下幾點內（None = 全鏈）


def oi_model(strikes, ref=None, near=NEAR_PTS):
    """回傳 (OI 區, Max Pain, Call 最大/次大, Put 最大/次大)。
    ref 給前日期貨收盤時：Call 牆只找 [ref, ref+near]，Put 牆只找 [ref-near, ref]（價外、近價平）。"""
    calls, puts = strikes, strikes
    if ref is not None and near is not None:
        calls = [s for s in strikes if ref <= s.k <= ref + near] or strikes
        puts = [s for s in strikes if ref - near <= s.k <= ref] or strikes
    c1, c2 = top2(calls, 'call_oi')
    p1, p2 = top2(puts, 'put_oi')
    lo = p1.k - p1.put_px
    hi = c1.k + c1.call_px
    if lo > hi:                        # Put 牆在 Call 牆之上（罕見）：對調
        lo, hi = hi, lo
    mp, _ = max_pain(strikes)
    return Zone(lo, hi), mp, c1.k, c2.k, p1.k, p2.k


def flow_model(today, yday, flow, call_k, put_k, mp):
    """依四種情境定內外盤獲利區。回傳 (Zone, regime)。"""
    up = today.close > yday.close
    down = today.close < yday.close
    oi_up = today.oi > yday.oi
    buy_side = flow.buy_ratio > 0.5
    b = flow.buy_vwap if flow.buy_vwap is not None else today.close
    s = flow.sell_vwap if flow.sell_vwap is not None else today.close
    if up and buy_side:
        if oi_up:
            return Zone(b, max(b, call_k)), 'new_long'
        return Zone(b, max(b, mp, today.high)), 'short_cover'
    if down and not buy_side:
        if oi_up:
            return Zone(min(s, put_k), s), 'new_short'
        return Zone(min(s, mp, today.low), s), 'long_stop'
    return Zone(today.low, today.high), 'mixed'


def run(opt_raw, fut_raw, tick_raw, trade_day, near=NEAR_PTS):
    """以 trade_day 盤後資料，推估下一個到期契約的結算區間。"""
    found = nearest_contract(opt_raw, trade_day)
    if found is None:
        raise ValueError(f'{trade_day}: 找不到 TXO 契約')
    contract, expiry = found
    strikes = parse_options(opt_raw, trade_day, contract)
    if not strikes:
        raise ValueError(f'{trade_day} {contract}: 沒有履約價資料')
    fut_code, today, yday = futures_pair(parse_futures(fut_raw), trade_day)
    oi_zone, mp, ck, ck2, pk, pk2 = oi_model(strikes, today.close, near)
    flow = parse_ticks(tick_raw, fut_code)
    fz, regime = flow_model(today, yday, flow, ck, pk, mp)

    res = Result(trade_day, contract, expiry, oi_zone, mp, ck, ck2, pk, pk2,
                 fz, regime, flow.buy_ratio, today.close, today.oi - yday.oi)
    res.overlap = oi_zone.intersect(fz)
    atm = min(strikes, key=lambda x: (abs(x.k - today.close), x.k))
    if atm.call_px > 0 and atm.put_px > 0:
        res.atm, res.straddle = atm.k, atm.call_px + atm.put_px
    if flow.buy + flow.sell == 0:
        res.notes.append('無逐筆資料，外盤比以 50% 計')
    return res
