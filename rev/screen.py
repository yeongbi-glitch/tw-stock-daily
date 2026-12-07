"""選股表: port of DoUpdate / LoadStockHistory and the sheet formulas (類型, 是否通過, 評分, 排名, 原因).

A row is a dict keyed by the column names below (same order as the Excel table).
"""
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from common import levels

from . import net
from .net import log, to_number, to_ratio, val

COLUMNS = ['股號', '公司名稱', '股價', 'PE', '殖利率', 'ROE', '近四季EPS', '當月營收', '月增率', '年增率',
           '累計年增率', '近3月營收', '外資20日買超', '投信20日買超', 'MA20', 'MA60', 'MA240', '是否通過',
           '綜合評分', '排名', '類型', '去年同期EPS', '近四季FCF', '近3月年增率', '原因／提醒', '五段ROE',
           '資料段數', '最低ROE', 'ROE高峰比', '現金轉換率', 'FCF正值段數', '有息負債比', '備註',
           '停損', '停損說明', '停損%', '壓力', '壓力說明', '壓力%', '報酬風險比']

URL_TW_REVENUE = 'https://openapi.twse.com.tw/v1/opendata/t187ap05_L'
URL_OTC_REVENUE = 'https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O'
URL_TW_PE = 'https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL'
URL_OTC_PE = 'https://www.tpex.org.tw/openapi/v1/tpex_mainboard_peratio_analysis'

DAYS_PRICE, DAYS_CHIP, DAYS_REVENUE, DAYS_REPORT = 800, 50, 760, 2150
CHIP_DAYS = 20
QUALITY_WINDOWS = 5
PEAK_FLOOR = 0.01
SPLIT_TRIGGER = 0.35
SPLIT_RECENT_DAYS = 400
REQUESTS_PER_STOCK, REQUESTS_PER_ETF = 6, 3
QUOTA_ANON, QUOTA_TOKEN = 300, 600

PASS, FAIL = '☑', '☐'
QUALITY, CYCLICAL, UNPROVEN, PLAIN, NO_DATA = '績優', '循環股', '獲利待驗證', '一般', '資料不足'


def isnum(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def xround(x, n):
    """Excel ROUND (half away from zero on the 15-digit value)."""
    return float(Decimal(f'{float(x):.15g}').quantize(Decimal(1).scaleb(-n), rounding=ROUND_HALF_UP))


def fmt0(x):
    """VBA Format$(x, "0")"""
    return str(int(xround(x, 0)))


class Status:
    revenue_month = pe_date = price_date = chip_date = report_quarter = ''


def note_latest(attr, candidate):
    if candidate and candidate > getattr(Status, attr):
        setattr(Status, attr, candidate)


# ------------------------------------------------------------------ bulk sources
def load_bulk_revenue(rows, index, revenue_months):
    for url in (URL_TW_REVENUE, URL_OTC_REVENUE):
        records = net.try_fetch_bulk(url)
        if records is None:
            log('WARN', f'官方月營收無法取得，改用 FinMind 計算：{url}')
            continue
        for rec in records:
            code = str(rec.get('公司代號', '')).strip()
            if code in index:
                r = index[code]
                row = rows[r]
                row['公司名稱'] = rec.get('公司名稱')
                row['當月營收'] = to_number(rec.get('營業收入-當月營收'))
                row['月增率'] = to_ratio(rec.get('營業收入-上月比較增減(%)'))
                row['年增率'] = to_ratio(rec.get('營業收入-去年同月增減(%)'))
                row['累計年增率'] = to_ratio(rec.get('累計營業收入-前期比較增減(%)'))
                revenue_months[r] = net.roc_month_serial(rec.get('資料年月'))
                note_latest('revenue_month', net.roc_month_text(rec.get('資料年月')))


def load_bulk_valuation(rows, index, use_pe, use_yield):
    for url, code_f, name_f, pe_f, y_f in (
            (URL_TW_PE, 'Code', 'Name', 'PEratio', 'DividendYield'),
            (URL_OTC_PE, 'SecuritiesCompanyCode', 'CompanyName', 'PriceEarningRatio', 'YieldRatio')):
        for rec in net.fetch_bulk(url):
            code = str(rec.get(code_f, '')).strip()
            if code in index:
                row = rows[index[code]]
                if row.get('公司名稱') in (None, ''):
                    row['公司名稱'] = rec.get(name_f)
                if use_pe:
                    row['PE'] = to_number(rec.get(pe_f))
                if use_yield:
                    row['殖利率'] = to_ratio(rec.get(y_f))
                note_latest('pe_date', net.roc_date_iso(rec.get('Date')))


# ------------------------------------------------------------------ per-stock FinMind history
def apply_prices(records, row, splits, cfg=None):
    """股價、均線，以及停損／壓力建議（common/levels.py）。

    Highs and lows get the same split factor as the closes, so an old high from before a split
    never shows up as a false 壓力. A missing high/low falls back to the close.
    """
    bars, last_date = [], ''                       # [high, low, close], split-adjusted
    for rec in records:
        price = to_number(rec.get('close'))
        if price is None or price <= 0:
            continue
        change = to_number(rec.get('spread'))
        if bars and change is not None:
            factor = (price - change) / bars[-1][2]
            if factor > 0 and abs(factor - 1) > SPLIT_TRIGGER:
                bars = [[v * factor for v in b] for b in bars]
                splits[str(rec.get('date'))] = factor
        high = to_number(rec.get('max'))
        low = to_number(rec.get('min'))
        if high is None or high < price:
            high = price
        if low is None or low <= 0 or low > price:
            low = price
        bars.append([high, low, price])
        last_date = rec.get('date')
    if bars:
        closes = [b[2] for b in bars]
        row['股價'] = closes[-1]
        for col, span in (('MA20', 20), ('MA60', 60), ('MA240', 240)):
            row[col] = sum(closes[-span:]) / span if len(closes) >= span else None
        row.update(levels.levels([tuple(b) for b in bars], cfg))
        note_latest('price_date', last_date)


def apply_institutional(records, row):
    dates, foreign, trust = [], {}, {}
    for rec in records:
        d = rec.get('date')
        if d not in dates:
            dates.append(d)
        net_amt = val(rec.get('buy')) - val(rec.get('sell'))
        if rec.get('name') == 'Foreign_Investor':
            foreign[d] = net_amt
        if rec.get('name') == 'Investment_Trust':
            trust[d] = net_amt
    if len(dates) >= CHIP_DAYS:
        keys = dates[-CHIP_DAYS:]
        row['外資20日買超'] = sum(foreign.get(k, 0) for k in keys) / 1000
        row['投信20日買超'] = sum(trust.get(k, 0) for k in keys) / 1000
        note_latest('chip_date', str(dates[-1]))


def revenue_serial(rec):
    return int(val(rec.get('revenue_year'))) * 12 + int(val(rec.get('revenue_month'))) - 1


def three_month_revenue(records, end_month):
    total, matched = 0.0, 0
    for rec in records:
        s = revenue_serial(rec)
        if end_month - 3 < s <= end_month:
            total += val(rec.get('revenue'))
            matched += 1
    return total / 1000 if matched == 3 else None


def three_month_growth(records):
    latest = max((revenue_serial(r) for r in records), default=0)
    cur = three_month_revenue(records, latest)
    prior = three_month_revenue(records, latest - 12)
    if cur is not None and prior is not None and prior > 0:
        return cur / prior - 1
    return None


def growth_over(amounts, latest, back):
    if (latest - back) in amounts and amounts[latest - back] > 0:
        return amounts[latest] / amounts[latest - back] - 1
    return None


def year_to_date_growth(amounts, latest):
    cur = prior = 0.0
    for i in range(0, latest % 12 + 1):
        if (latest - i) not in amounts or (latest - i - 12) not in amounts:
            return None
        cur += amounts[latest - i]
        prior += amounts[latest - i - 12]
    return cur / prior - 1 if prior > 0 else None


def apply_finmind_revenue(records, row):
    amounts, latest = {}, 0
    for rec in records:
        s = revenue_serial(rec)
        amounts[s] = val(rec.get('revenue'))
        latest = max(latest, s)
    if latest > 0:
        row['當月營收'] = amounts[latest] / 1000
        row['月增率'] = growth_over(amounts, latest, 1)
        row['年增率'] = growth_over(amounts, latest, 12)
        row['累計年增率'] = year_to_date_growth(amounts, latest)
        row['近3月營收'] = three_month_revenue(records, latest)
        note_latest('revenue_month', f'{latest // 12}-{latest % 12 + 1:02d}')


# ------------------------------------------------------------------ quarterly statements
def quarter_index(iso):
    month = int(val(iso[5:7]))
    return int(val(iso[:4])) * 4 + month // 3 - 1 if month > 0 and month % 3 == 0 else 0


def quarter_of_date(iso):
    return int(val(iso[:4])) * 4 + (int(val(iso[5:7])) - 1) // 3


def quarter_series(records, type_name):
    s = {}
    for rec in records:
        if rec.get('type') == type_name:
            amount = to_number(rec.get('value'))
            idx = quarter_index(str(rec.get('date', '')))
            if idx > 0 and amount is not None:
                s[idx] = amount
    return s


def latest_quarter(series):
    return max(series.keys(), default=0)


def sum_quarters(series, last, span):
    total = 0.0
    for i in range(last - span + 1, last + 1):
        if i not in series:
            return None
        total += series[i]
    return total


def quarter_text(index):
    return f'{index // 4}Q{index % 4 + 1}'


def owners_series(records, fallback_type):
    series = quarter_series(records, 'EquityAttributableToOwnersOfParent')
    for k, v in quarter_series(records, fallback_type).items():
        series.setdefault(k, v)
    return series


def restate_for_splits(eps, splits):
    for split_date, factor in splits.items():
        sq = quarter_of_date(split_date)
        for q in list(eps):
            if q < sq:
                eps[q] = eps[q] * factor


def apply_earnings(income, balance, row, splits):
    eps = quarter_series(income, 'EPS')
    restate_for_splits(eps, splits)
    latest = latest_quarter(eps)
    if latest > 0:
        row['近四季EPS'] = sum_quarters(eps, latest, 4)
        row['去年同期EPS'] = sum_quarters(eps, latest - 4, 4)
        note_latest('report_quarter', quarter_text(latest))
        ni = owners_series(income, 'IncomeAfterTaxes')
        eq = owners_series(balance, 'Equity')
        trailing = sum_quarters(ni, latest, 4)
        if trailing is not None and latest in eq and (latest - 4) in eq:
            avg = (eq[latest] + eq[latest - 4]) / 2
            if avg > 0:
                row['ROE'] = trailing / avg


def operating_cash_series(records):
    s = quarter_series(records, 'CashFlowsFromOperatingActivities')
    return s or quarter_series(records, 'NetCashInflowFromOperatingActivities')


def period_free_cash(operating, capex, period):
    if period not in operating:
        return None
    return operating[period] - abs(capex[period]) if period in capex else operating[period]


def trailing_cash(operating, capex, last):
    qno = last % 4 + 1
    cur = period_free_cash(operating, capex, last)
    if qno == 4:
        return cur
    full = period_free_cash(operating, capex, last - qno)
    same = period_free_cash(operating, capex, last - 4)
    if cur is None or full is None or same is None:
        return None
    return cur + full - same


def trailing_free_cash_flow(records):
    operating = operating_cash_series(records)
    capex = quarter_series(records, 'PropertyAndPlantAndEquipment')
    latest = latest_quarter(operating)
    if latest > 0 and capex:
        return trailing_cash(operating, capex, latest)
    return None


def median_of(values):
    s = sorted(values)
    n = len(s)
    return s[(n + 1) // 2 - 1] if n % 2 == 1 else (s[n // 2 - 1] + s[n // 2]) / 2


def apply_return_history(ni, eq, row):
    returns = []
    latest = latest_quarter(ni)
    for k in range(QUALITY_WINDOWS):
        last = latest - 4 * k
        trailing = sum_quarters(ni, last, 4)
        if trailing is not None and last in eq and (last - 4) in eq:
            avg = (eq[last] + eq[last - 4]) / 2
            if avg > 0:
                returns.append(trailing / avg)
    row['資料段數'] = len(returns)
    if returns:
        row['五段ROE'] = '/'.join(fmt0(100 * r) for r in returns)
        row['最低ROE'] = min(returns)
    if len(returns) > 1:
        row['ROE高峰比'] = returns[0] / max(median_of(returns[1:]), PEAK_FLOOR)


def apply_cash_history(ni, cash, row):
    operating = operating_cash_series(cash)
    capex = quarter_series(cash, 'PropertyAndPlantAndEquipment')
    windows = positive = 0
    income_total = flow_total = 0.0
    latest = latest_quarter(operating)
    if latest > 0 and capex:
        for k in range(QUALITY_WINDOWS):
            last = latest - 4 * k
            income = sum_quarters(ni, last, 4)
            flow = trailing_cash(operating, {}, last)
            free = trailing_cash(operating, capex, last)
            if income is not None and flow is not None and free is not None:
                windows += 1
                income_total += income
                flow_total += flow
                positive += free > 0
    if windows > 0:
        row['現金轉換率'] = flow_total / income_total if income_total > 0 else 0
        row['FCF正值段數'] = positive


def apply_debt_ratio(balance, row):
    assets = quarter_series(balance, 'TotalAssets')
    latest = latest_quarter(assets)
    if latest > 0 and assets[latest] > 0:
        total = 0.0
        for t in ('ShorttermBorrowings', 'LongtermBorrowings', 'BondsPayable'):
            s = quarter_series(balance, t)
            if latest in s:
                total += s[latest]
        row['有息負債比'] = total / assets[latest]


def apply_split_correction(row, splits, today, use_pe, use_yield):
    recent = 1.0
    parts = []
    cutoff = (today - timedelta(days=SPLIT_RECENT_DAYS)).isoformat()
    for d, f in splits.items():
        parts.append(f'{d} 分割或減資，股價換算 ×{xround(f, 2):.2f}')
        if d > cutoff:
            recent *= f
    note = '；'.join(parts) + '；EPS 與均線已換算'
    if recent != 1:
        note += '，PE 與殖利率改用換算值'
        if use_pe and isnum(row.get('近四季EPS')) and row['近四季EPS'] > 0:
            row['PE'] = row['股價'] / row['近四季EPS']
        if use_yield and isnum(row.get('殖利率')):
            row['殖利率'] = row['殖利率'] * recent
    row['備註'] = note


def load_stock_history(row, today, flags, revenue_month):
    code = row['股號']
    splits = {}
    records = net.finmind('TaiwanStockPrice', code, today - timedelta(days=DAYS_PRICE))
    if records is None:
        note_failure(code, '股價')
        return
    apply_prices(records, row, splits, flags)

    records = net.finmind('TaiwanStockInstitutionalInvestorsBuySell', code, today - timedelta(days=DAYS_CHIP))
    if records is None:
        note_failure(code, '法人')
    else:
        apply_institutional(records, row)

    if flags['啟用_月營收']:
        records = net.finmind('TaiwanStockMonthRevenue', code, today - timedelta(days=DAYS_REVENUE))
        if records is None:
            note_failure(code, '近3月營收')
        else:
            if revenue_month > 0:
                row['近3月營收'] = three_month_revenue(records, revenue_month)
            else:
                apply_finmind_revenue(records, row)
            row['近3月年增率'] = three_month_growth(records)

    if flags['啟用_EPS']:
        start = today - timedelta(days=DAYS_REPORT)
        income = net.finmind('TaiwanStockFinancialStatements', code, start)
        balance = net.finmind('TaiwanStockBalanceSheet', code, start)
        cash = net.finmind('TaiwanStockCashFlowsStatement', code, start)
        if income is None or balance is None:
            note_failure(code, '損益表或資產負債表')
        else:
            apply_earnings(income, balance, row, splits)
        if cash is None:
            note_failure(code, '現金流量表')
        else:
            amount = trailing_free_cash_flow(cash)
            if amount is not None:
                row['近四季FCF'] = amount / 1000
        if income is not None and balance is not None and cash is not None:
            ni = owners_series(income, 'IncomeAfterTaxes')
            apply_return_history(ni, owners_series(balance, 'Equity'), row)
            apply_cash_history(ni, cash, row)
            apply_debt_ratio(balance, row)

    if splits:
        apply_split_correction(row, splits, today, flags['啟用_本益比'], flags['啟用_殖利率'])


def note_failure(code, what):
    net.Stats.failures += 1
    log('WARN', f'{code} 的{what}下載失敗，相關欄位留空')


# ------------------------------------------------------------------ sheet formulas
def n_(v):
    """Excel N(): number or 0."""
    return v if isnum(v) else 0


def count(*vals):
    return sum(isnum(v) for v in vals)


def classify(r, p):
    if not p['啟用_篩選']:
        return ''
    if n_(r['資料段數']) < p['門檻_最少段數'] or count(r['最低ROE'], r['ROE高峰比'], r['現金轉換率'],
                                                    r['FCF正值段數'], r['有息負債比']) < 5:
        return NO_DATA
    if r['ROE高峰比'] >= p['門檻_高峰比']:
        return CYCLICAL
    if r['最低ROE'] < p['門檻_最低ROE']:
        return PLAIN
    if (r['現金轉換率'] >= p['門檻_現金轉換'] and r['FCF正值段數'] >= p['門檻_FCF段數']
            and r['有息負債比'] <= p['門檻_有息負債比']):
        return QUALITY
    return UNPROVEN


def passes(r, p):
    if not p['啟用_篩選']:
        return ''
    if r['類型'] == NO_DATA or count(r['近四季EPS'], r['累計年增率'], r['去年同期EPS'], r['近四季FCF'],
                                     r['近3月年增率']) < 5:
        return '資料不足'
    ok = (r['類型'] == QUALITY and r['近3月年增率'] > p['門檻_年增率'] and r['累計年增率'] > p['門檻_累計年增率']
          and (p['門檻_殖利率'] <= 0 or n_(r['殖利率']) >= p['門檻_殖利率'])
          and r['近四季EPS'] > r['去年同期EPS'] and r['近四季FCF'] > p['門檻_FCF'])
    return PASS if ok else FAIL


def score(r, p):
    if not p['啟用_篩選'] or count(r['股價'], r['外資20日買超'], r['投信20日買超'], r['MA20'], r['MA60'],
                                   r['MA240'], r['近3月年增率'], r['最低ROE'], r['現金轉換率'], r['FCF正值段數']) < 10:
        return None
    clamp = lambda x: max(0.0, min(1.0, x))
    pe = n_(r['PE'])
    total_w = sum(p[k] for k in ('權重_營收', '權重_品質', '權重_評價', '權重_籌碼', '權重_技術'))
    s = (p['權重_營收'] * clamp(r['近3月年增率'] / p['基準_年增率'])
         + p['權重_品質'] * (clamp(r['最低ROE'] / p['基準_ROE']) + clamp(r['現金轉換率'])
                           + min(1.0, r['FCF正值段數'] / QUALITY_WINDOWS)) / 3
         + p['權重_評價'] * (clamp((2 * p['門檻_PE上限'] - pe) / (2 * p['門檻_PE上限'] - p['基準_PE'])) if pe > 0 else 0)
         + p['權重_籌碼'] * ((r['外資20日買超'] > 0) + (r['投信20日買超'] > 0)) / 2
         + p['權重_技術'] * ((r['股價'] > r['MA20']) + (r['股價'] > r['MA60']) + (r['股價'] > r['MA240'])) / 3)
    return xround(100 * s / total_w, 1)


def reason(r, p):
    if not p['啟用_篩選']:
        return ''
    items = []
    if n_(r['資料段數']) < p['門檻_最少段數']:
        items.append('財報歷史不足')
    if n_(r['ROE高峰比']) >= p['門檻_高峰比']:
        items.append('ROE高峰比過高')
    checks = [
        ('最低ROE', lambda v: v < p['門檻_最低ROE'], '最低ROE不足', '最低ROE無資料'),
        ('現金轉換率', lambda v: v < p['門檻_現金轉換'], '現金轉換率不足', '現金轉換率無資料'),
        ('FCF正值段數', lambda v: v < p['門檻_FCF段數'], 'FCF正值段數不足', 'FCF段數無資料'),
        ('有息負債比', lambda v: v > p['門檻_有息負債比'], '有息負債比過高', '有息負債比無資料'),
        ('近3月年增率', lambda v: not v > p['門檻_年增率'], '近3月年增率不足', '近3月年增率無資料'),
        ('累計年增率', lambda v: not v > p['門檻_累計年增率'], '累計年增率不足', '累計年增率無資料'),
    ]
    for col, bad, msg_bad, msg_none in checks:
        if isnum(r[col]):
            if bad(r[col]):
                items.append(msg_bad)
        else:
            items.append(msg_none)
    if not (p['門檻_殖利率'] <= 0 or n_(r['殖利率']) >= p['門檻_殖利率']):
        items.append('殖利率不足')
    if count(r['近四季EPS'], r['去年同期EPS']) == 2:
        if not r['近四季EPS'] > r['去年同期EPS']:
            items.append('EPS未成長')
    else:
        items.append('EPS無資料')
    if isnum(r['近四季FCF']):
        if not r['近四季FCF'] > p['門檻_FCF']:
            items.append('FCF不足')
    else:
        items.append('FCF無資料')
    if n_(r['PE']) > p['門檻_PE上限']:
        items.append('PE偏高')
    return '、'.join(items)


def apply_formulas(rows, p):
    """Formula columns, then the sheet's sort: ranked, then scored, then the rest (stable)."""
    for r in rows:
        r['類型'] = classify(r, p)
        r['是否通過'] = passes(r, p)
        r['綜合評分'] = score(r, p)
        r['原因／提醒'] = reason(r, p)
    for r in rows:
        if r['是否通過'] == PASS and isnum(r['綜合評分']):
            r['排名'] = 1 + sum(1 for o in rows if o['是否通過'] == PASS and isnum(o['綜合評分'])
                              and o['綜合評分'] > r['綜合評分'])
        else:
            r['排名'] = None

    def key(r):
        if isnum(r['排名']):
            return r['排名']
        if isnum(r['綜合評分']):
            return 1000 - r['綜合評分']
        return 9999
    rows.sort(key=key)
    return rows


# ------------------------------------------------------------------ whole table
def check_quota(n_stocks, n_etf):
    estimate = n_stocks * REQUESTS_PER_STOCK + n_etf * REQUESTS_PER_ETF
    quota = QUOTA_TOKEN if net.token() else QUOTA_ANON
    if estimate > quota:
        msg = f'自選 {n_stocks} 檔、ETF {n_etf} 檔約需 FinMind 請求 {estimate} 次，超過每小時上限 {quota} 次；請減少檔數'
        if not net.token():
            msg += f'，或設定 GitHub Secret FINMIND_TOKEN（上限 {QUOTA_TOKEN} 次）'
        raise net.FatalError(msg)


def build_table(cfg, today, previous_names):
    codes = []
    for c in cfg['自選清單']:
        c = str(c).strip().upper()
        if not net.is_valid_code(c):
            log('WARN', f'略過格式不符的股號：{c}')
        elif c not in codes:
            codes.append(c)
    if not codes:
        raise net.FatalError('自選清單沒有有效股號')
    check_quota(len(codes), len(cfg['ETF清單']))

    rows = [dict.fromkeys(COLUMNS) for _ in codes]
    index = {}
    for i, c in enumerate(codes):
        rows[i]['股號'] = c
        rows[i]['公司名稱'] = previous_names.get(c)
        index[c] = i
    revenue_months = [0] * len(codes)

    if cfg['啟用_月營收']:
        load_bulk_revenue(rows, index, revenue_months)
    if cfg['啟用_本益比'] or cfg['啟用_殖利率']:
        load_bulk_valuation(rows, index, cfg['啟用_本益比'], cfg['啟用_殖利率'])
    for i, row in enumerate(rows):
        print(f'更新中 {i + 1}/{len(rows)}：{row["股號"]}')
        load_stock_history(row, today, cfg, revenue_months[i])
    return rows
