"""區間移動提醒：今天跟前一個交易日（同一個到期契約）比，結算區間往上還是往下移。

判斷（三票多數決，每項上移 +1、下移 −1、不變 0）：
  Call 牆（上方最大未平倉履約價）、Put 牆（下方最大未平倉履約價）、Max Pain
  合計 ≥ +2 → 往上；≤ −2 → 往下；其餘 → 持平
提醒區間：
  往上  前日期貨收盤 ～ OI 區上緣（Call 牆 + 權利金）
  往下  OI 區下緣（Put 牆 − 權利金）～ 前日期貨收盤
  持平  預期波動區間（收盤 ± 價平權利金）；沒有價平報價時用 OI 區
換約日（前一天是別的契約）沒有可比的前一天，不判斷。
歷史驗證：每次判斷往上／往下，看隔一個交易日的期貨收盤、以及該契約最後結算價的方向是否一致，
另外統計結算價有沒有落在提醒區間內。
"""
from dataclasses import dataclass, field

from .model import Zone

UP, DOWN, FLAT = 'up', 'down', 'flat'
LABEL = {UP: '▲ 往上', DOWN: '▼ 往下', FLAT: '— 持平', None: '換約日'}
VOTE_MIN = 2


def _sign(x):
    return (x > 0) - (x < 0)


@dataclass
class Shift:
    today: object                       # model.Result
    prev: object = None                 # 同契約前一天的 Result；換約日為 None
    direction: str = None               # UP / DOWN / FLAT / None
    d_call: float = 0.0
    d_put: float = 0.0
    d_mp: float = 0.0
    zone: Zone = None                   # 提醒區間
    target: float = None                # 往上 = Call 牆；往下 = Put 牆
    notes: list = field(default_factory=list)

    @property
    def label(self):
        return LABEL[self.direction]


def compare(prev, today):
    """prev 可為 None 或不同契約（換約）→ direction None。"""
    s = Shift(today)
    if prev is None or prev.contract != today.contract:
        s.zone = today.expected or today.oi_zone
        s.notes.append('換約日：前一天是別的契約，不比較')
        return s
    s.prev = prev
    s.d_call = today.call_k - prev.call_k
    s.d_put = today.put_k - prev.put_k
    s.d_mp = today.center - prev.center
    votes = _sign(s.d_call) + _sign(s.d_put) + _sign(s.d_mp)
    close = today.fut_close
    if votes >= VOTE_MIN:
        s.direction, s.target = UP, today.call_k
        s.zone = Zone(close, max(close, today.oi_zone.hi))
        if close >= today.call_k:
            s.notes.append('收盤已在 Call 牆之上')
    elif votes <= -VOTE_MIN:
        s.direction, s.target = DOWN, today.put_k
        s.zone = Zone(min(close, today.oi_zone.lo), close)
        if close <= today.put_k:
            s.notes.append('收盤已在 Put 牆之下')
    else:
        s.direction = FLAT
        s.zone = today.expected or today.oi_zone
    return s


def series(results):
    """依日期排序的 Result list → 每天的 Shift（第一天與換約日 direction 為 None）。"""
    out = []
    for i, r in enumerate(results):
        out.append(compare(results[i - 1] if i else None, r))
    return out


@dataclass
class Stats:
    n_next: int = 0
    hit_next: int = 0
    n_settle: int = 0
    hit_settle: int = 0
    in_zone: int = 0


def stats(shifts, results):
    """往上／往下判斷的歷史命中：隔天收盤方向、結算方向、結算落在提醒區間。"""
    st = Stats()
    for i, s in enumerate(shifts):
        if s.direction not in (UP, DOWN):
            continue
        want = 1 if s.direction == UP else -1
        close = s.today.fut_close
        if i + 1 < len(results):
            mv = _sign(results[i + 1].fut_close - close)
            if mv:
                st.n_next += 1
                st.hit_next += mv == want
        if s.today.settle is not None:
            mv = _sign(s.today.settle - close)
            if mv:
                st.n_settle += 1
                st.hit_settle += mv == want
                st.in_zone += s.zone.contains(s.today.settle)
    return st
