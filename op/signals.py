"""Signal engine: reproduces every formula column of the SignalHistory sheet.

Input : list of raw rows (dict, keys = RAW_FIELDS, oldest first).
Output: list of dict rows keyed by the Excel column letter (A ... AX).

Excel semantics that matter here and are reproduced on purpose:
  * ROUND is half-away-from-zero (not Python's banker's rounding)  -> xround()
  * a number joined to text uses the General format                -> gen()
  * the row above row 2 is the header row, so it is never a number -> prev() returns None
  * ROW()-based guards (e.g. ROW()<7) use the sheet row = index + 2
"""
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from statistics import median

RAW_FIELDS = ['日期', '成交價', '漲跌', '外資淨部位', '投信淨部位', '自營淨部位',
              '買權口數', '買權金額', '賣權口數', '賣權金額', '開盤', '最高', '最低']

# Excel column letter -> header, in sheet order (A..AX)
HEADERS = {
    'A': '日期', 'B': '成交價', 'C': '漲跌', 'D': 'KD判斷', 'E': '均線判斷',
    'F': '外資淨部位', 'G': '投信淨部位', 'H': '自營淨部位', 'I': '買權口數', 'J': '買權金額',
    'K': '買權成本', 'L': '賣權口數', 'M': '賣權金額', 'N': '賣權成本', 'O': '低區間', 'P': '高區間',
    'Q': '強化版方向', 'R': '金額訊號', 'S': 'PCR', 'T': 'ΔPCR', 'U': '淨口數變化', 'V': '金額比',
    'W': 'PCR訊號', 'X': '變化量訊號', 'Y': '綜合方向', 'Z': '外資空單5日趨勢', 'AA': 'PCR 5日均線',
    'AB': '價格vs區間', 'AC': '綜合評分', 'AD': '結算日', 'AE': '變化量排除', 'AF': '漲跌點數',
    'AG': '隔日漲跌', 'AH': '5日後漲跌', 'AI': '選擇權淨額', 'AJ': '假設1淨額相對',
    'AK': '假設2成本相對', 'AL': '假設3PCR相對', 'AM': '開盤', 'AN': '最高', 'AO': '最低',
    'AP': '低區間測試', 'AQ': '高區間測試', 'AR': 'K值', 'AS': 'D值', 'AT': 'MA5', 'AU': 'MA10',
    'AV': 'MA20', 'AW': 'KD用最高', 'AX': 'KD用最低',
}

RAW_TO_COL = {'日期': 'A', '成交價': 'B', '漲跌': 'C', '外資淨部位': 'F', '投信淨部位': 'G',
              '自營淨部位': 'H', '買權口數': 'I', '買權金額': 'J', '賣權口數': 'L', '賣權金額': 'M',
              '開盤': 'AM', '最高': 'AN', '最低': 'AO'}

UP, DOWN, FLAT = '偏多 ▲', '偏空 ▼', '中立 —'


# ------------------------------------------------------------------ Excel helpers
def isnum(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def xround(x, n):
    """Excel ROUND: half away from zero, applied to the value Excel holds (15 significant digits)."""
    q = Decimal(1).scaleb(-n)
    return float(Decimal(f'{float(x):.15g}').quantize(q, rounding=ROUND_HALF_UP))


def gen(v):
    """Number -> text the way Excel's General format joins it to a string."""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, int):
        return str(v)
    s = f'{v:.15g}'
    return s


def text1(v):
    """Excel TEXT(v, "0.0")."""
    return f'{xround(v, 1):.1f}'


def direction(s):
    """ISNUMBER(SEARCH("▲",s)) - ISNUMBER(SEARCH("▼",s))"""
    s = '' if s is None else (s if isinstance(s, str) else gen(s))
    return ('▲' in s) - ('▼' in s)


def wd2(d):
    """Excel WEEKDAY(d, 2): Monday = 1 ... Sunday = 7."""
    return d.weekday() + 1


# ------------------------------------------------------------------ engine
def compute(raw_rows, p):
    """raw_rows: list of dicts (RAW_FIELDS). p: parameter dict (config.json)."""
    n = len(raw_rows)
    rows = []
    for r in raw_rows:
        row = {}
        for field, col in RAW_TO_COL.items():
            row[col] = r.get(field)
        rows.append(row)

    def prev(i, col):
        return rows[i - 1][col] if i >= 1 else None   # row 1 of the sheet is the header

    for i, x in enumerate(rows):
        excel_row = i + 2
        B, I, J, L, M = x['B'], x['I'], x['J'], x['L'], x['M']

        # K / N cost, O / P range
        x['K'] = (xround(J * 20 / abs(I), 2) if I != 0 else 'N/A') if isnum(I) and isnum(J) else 'N/A'
        x['N'] = (xround(M * 20 / abs(L), 2) if L != 0 else 'N/A') if isnum(L) and isnum(M) else 'N/A'
        x['O'] = xround(B - x['K'], 0) if isnum(B) and isnum(x['K']) else 'N/A'
        x['P'] = xround(B + x['N'], 0) if isnum(B) and isnum(x['N']) else 'N/A'

        # AD settlement day / AE exclusion
        d = x['A']
        if isinstance(d, date):
            m1st = d.replace(day=1)
            tw = m1st + timedelta(days=(3 - wd2(m1st)) % 7 + 14)
            pd = prev(i, 'A')
            prev_ok = isinstance(pd, date)
            if d >= tw and (not prev_ok or pd < tw):
                x['AD'] = '月結算'
            elif wd2(d) == 3:
                x['AD'] = '週三'
            else:
                x['AD'] = ''
        else:
            x['AD'] = ''
        x['AE'] = '排除' if (x['AD'] == '月結算' or (x['AD'] == '週三' and p['排除週三'] == 1)) else ''
        excluded = x['AE'] == '排除'

        # S PCR, V amount ratio
        x['S'] = ((xround(L / abs(I), 2) if abs(I) >= p['最小淨口數'] else 'N/A')
                  if isnum(I) and isnum(L) else 'N/A')
        x['V'] = ((xround(J / M, 3) if M >= p['最小賣權金額'] else 'N/A')
                  if isnum(J) and isnum(M) else 'N/A')

        # T ΔPCR, U net change
        sp = prev(i, 'S')
        x['T'] = xround(x['S'] - sp, 2) if isnum(sp) and isnum(x['S']) and not excluded else 'N/A'
        ip, lp = prev(i, 'I'), prev(i, 'L')
        x['U'] = ((I - ip) - (L - lp)
                  if all(isnum(v) for v in (ip, I, lp, L)) and not excluded else 'N/A')

        # R amount signal
        vp = prev(i, 'V')
        if not isnum(J):
            x['R'] = 'N/A —'
        elif J < 0:
            x['R'] = '偏空▼(Call淨空)'
        elif isnum(vp) and isnum(x['V']) and not excluded:
            x['R'] = UP if x['V'] > vp else (DOWN if x['V'] < vp else FLAT)
        else:
            x['R'] = FLAT

        # W PCR signal, X change signal, Y majority
        T, U = x['T'], x['U']
        x['W'] = (UP if T < 0 else (DOWN if T > 0 else FLAT)) if isnum(T) else FLAT
        x['X'] = (UP if U > 0 else (DOWN if U < 0 else FLAT)) if isnum(U) else FLAT
        s3 = direction(x['R']) + direction(x['W']) + direction(x['X'])
        x['Y'] = UP if s3 > 0 else (DOWN if s3 < 0 else FLAT)

        # Z foreign 5-day trend
        if excel_row < 7:
            x['Z'] = '資料不足'
        else:
            now = x['F'] if isnum(x['F']) else 0
            ago = rows[i - 5]['F'] if isnum(rows[i - 5]['F']) else 0
            th = p['外資門檻']
            x['Z'] = ('空單增加 ▼' if now < ago - th else
                      ('空單減少 ▲' if now > ago + th else '空單持平 —'))

        # AA PCR vs 5-day average
        if excel_row < 7:
            x['AA'] = '資料不足'
        elif not isnum(x['S']):
            x['AA'] = 'N/A —'
        else:
            vals = [rows[k]['S'] for k in range(i - 4, i + 1) if isnum(rows[k]['S'])]
            ma = sum(vals) / len(vals)
            tag = ' ▲偏多' if x['S'] < ma else (' ▼偏空' if x['S'] > ma else ' —中立')
            x['AA'] = gen(xround(ma, 2)) + tag

        # AB price vs previous day's range
        op_, pp = prev(i, 'O'), prev(i, 'P')
        if isnum(B) and isnum(op_) and isnum(pp):
            x['AB'] = '跌破低區 ▼' if B < op_ else ('突破高區 ▲' if B > pp else '區間內 —')
        else:
            x['AB'] = 'N/A —'

        # AC weighted score, Q direction
        x['AC'] = (p['權重_金額'] * direction(x['R']) + p['權重_PCR'] * direction(x['W'])
                   + p['權重_變化量'] * direction(x['X']) + p['權重_外資5日'] * direction(x['Z'])
                   + p['權重_PCR均線'] * direction(x['AA']) + p['權重_區間'] * direction(x['AB']))
        th = p['方向門檻']
        sc = gen(x['AC'])
        x['Q'] = (f'偏多 ▲ ({sc})' if x['AC'] >= th else
                  (f'偏空 ▼ ({sc})' if x['AC'] <= -th else f'中立 — ({sc})'))

        # AF points, AI option net
        c = x['C']
        if isnum(c):
            x['AF'] = c
        else:
            try:
                x['AF'] = float(' '.join(str(c or '').replace('▲', '').replace('▼', '').split()))
            except ValueError:
                x['AF'] = None
        x['AI'] = J - M if isnum(J) and isnum(M) else None

        # AJ / AK / AL hypotheses: compare with the median of all earlier rows
        def vs_median(cur, col, higher_is_up):
            hist = [rows[k][col] for k in range(0, i) if isnum(rows[k][col])]
            if len(hist) < 20:
                return '資料不足'
            med = median(hist)
            if cur > med:
                return UP if higher_is_up else DOWN
            if cur < med:
                return DOWN if higher_is_up else UP
            return FLAT

        x['AJ'] = None if not isnum(x['AI']) else vs_median(x['AI'], 'AI', True)
        if not isinstance(d, date):
            x['AK'] = x['AL'] = None
        else:
            x['AK'] = 'N/A —' if not isnum(x['K']) else vs_median(x['K'], 'K', True)
            x['AL'] = 'N/A —' if not isnum(x['S']) else vs_median(x['S'], 'S', False)

        # AP / AQ range tests against yesterday's low / high level
        def range_test(level_col, cost_col, tag_neg, tag_pos):
            bp, lv, cost = prev(i, 'B'), prev(i, level_col), prev(i, cost_col)
            if not all(isnum(v) for v in (x['AN'], x['AO'], B, bp, lv, cost)):
                return None
            tag = tag_neg if cost < 0 else tag_pos
            if x['AO'] <= lv <= x['AN']:
                if bp >= lv:
                    head = '撐住 ▲(' if B >= lv else '跌破 ▼('
                else:
                    head = '被壓 ▼(' if B <= lv else '突破 ▲('
                return head + tag + ')'
            return '未碰到'

        x['AP'] = range_test('O', 'K', 'SC', 'BC')
        x['AQ'] = range_test('P', 'N', 'SP', 'BP')

        # AW / AX: real high / low, or the close when missing
        x['AW'] = x['AN'] if isnum(x['AN']) else (B if isnum(B) else None)
        x['AX'] = x['AO'] if isnum(x['AO']) else (B if isnum(B) else None)

        # AT / AU / AV moving averages
        for col, span in (('AT', 5), ('AU', 10), ('AV', 20)):
            if excel_row < span + 1 or not isnum(B):
                x[col] = None
            else:
                win = [rows[k]['B'] for k in range(i - span + 1, i + 1)]
                x[col] = sum(win) / span if all(isnum(v) for v in win) else None

        # AR / AS KD(9,3,3)
        if excel_row < 10 or not isnum(B):
            x['AR'] = None
        else:
            his = [rows[k]['AW'] for k in range(i - 8, i + 1)]
            los = [rows[k]['AX'] for k in range(i - 8, i + 1)]
            if sum(isnum(v) for v in his + los) < 18:
                x['AR'] = None
            else:
                hh, ll = max(his), min(los)
                rsv = 50 if hh == ll else (B - ll) / (hh - ll) * 100
                kp = prev(i, 'AR')
                x['AR'] = (kp if isnum(kp) else 50) * 2 / 3 + rsv / 3
        if isnum(x['AR']):
            dp = prev(i, 'AS')
            x['AS'] = (dp if isnum(dp) else 50) * 2 / 3 + x['AR'] / 3
        else:
            x['AS'] = None

        # D KD text
        k, dv, kp, dp = x['AR'], x['AS'], prev(i, 'AR'), prev(i, 'AS')
        if not isnum(k):
            x['D'] = '資料不足' if isnum(B) else None
        else:
            def arrow(cur, before):
                if not isnum(before):
                    return ''
                return '↑' if cur > before else ('↓' if cur < before else '→')
            if not isnum(kp):
                verdict = FLAT
            elif kp <= dp and k > dv:
                verdict = '黃金交叉 ▲'
            elif kp >= dp and k < dv:
                verdict = '死亡交叉 ▼'
            elif k > dv and k > kp:
                verdict = UP
            elif k < dv and k < kp:
                verdict = DOWN
            else:
                verdict = FLAT
            real = sum(isnum(rows[j]['AN']) for j in range(max(i - 8, 0), i + 1)) + \
                sum(isnum(rows[j]['AO']) for j in range(max(i - 8, 0), i + 1))
            x['D'] = (f'K{text1(k)}{arrow(k, kp)} D{text1(dv)}{arrow(dv, dp)} {verdict}'
                      + (' ※收盤估' if real < 18 else ''))

        # E moving-average text
        if not isnum(B):
            x['E'] = None
        elif not isnum(x['AV']):
            x['E'] = '資料不足'
        elif B >= x['AT'] and B >= x['AU'] and B >= x['AV']:
            x['E'] = '站上5/10/20日 ▲'
        elif B < x['AT'] and B < x['AU'] and B < x['AV']:
            x['E'] = '跌破5/10/20日 ▼'
        else:
            broken = [s for s, col in (('5', 'AT'), ('10', 'AU'), ('20', 'AV')) if B < x[col]]
            x['E'] = '跌破' + '/'.join(broken) + '日 —'

    # Look-ahead columns
    for i, x in enumerate(rows):
        nxt = rows[i + 1]['AF'] if i + 1 < n else None
        x['AG'] = nxt if isnum(nxt) else None
        win = [rows[k]['AF'] for k in range(i + 1, min(i + 6, n))]
        x['AH'] = sum(win) if len(win) == 5 and all(isnum(v) for v in win) else None

    return rows
