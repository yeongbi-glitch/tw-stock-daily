"""周轉率: port of RunTurnover (TWSE / TPEx open data + 1/3/5-day foreign & trust net buy)."""
import csv
import os
import time
from datetime import timedelta

from . import net
from .net import log, to_number

URL_TW_QUOTES = 'https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL'
URL_OTC_QUOTES = 'https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes'
URL_TW_COMPANY = 'https://openapi.twse.com.tw/v1/opendata/t187ap03_L'
URL_OTC_COMPANY = 'https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O'
URL_TWSE_T86 = 'https://www.twse.com.tw/rwd/zh/fund/T86?selectType=ALLBUT0999&response=json&date='
URL_TPEX_INSTI = ('https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade?type=Daily&sect=EW&id=&response=json&date=')

TOP = 200
HISTORY_KEEP_DAYS = 10
WEEK_TRADING_DAYS = 5
CHIP_MAX_DAYS, CHIP_FETCH_DAYS, CHIP_LOOKBACK_DAYS = 5, 6, 14
TWSE_THROTTLE_S, TPEX_THROTTLE_S = 3.0, 1.5
TWSE_FOREIGN_COL, TWSE_TRUST_COL, TPEX_FOREIGN_COL, TPEX_TRUST_COL = 4, 10, 4, 13

HEADERS = ['排名', '代碼', '股票', '成交價', '漲跌', '漲跌%', '周漲跌%', '振幅%', '最高', '最低', '成交量',
           '成交值(億)', '周轉率%', '外資1日', '投信1日', '外資3日', '投信3日', '外資5日', '投信5日']

HISTORY = os.path.join(os.path.dirname(__file__), '..', 'data', 'close_history.csv')


def find_key(rec, patterns):
    for pat in patterns:
        for k in rec:
            if pat.lower() in str(k).lower():
                return k
    return ''


def load_issued_shares():
    shares = {}
    for url in (URL_TW_COMPANY, URL_OTC_COMPANY):
        records = net.try_fetch_bulk(url)
        if records is None:
            log('WARN', f'周轉率：公司基本資料無法取得：{url}')
            continue
        ck = find_key(records[0], ['公司代號', 'SecuritiesCompanyCode', 'Code'])
        sk = find_key(records[0], ['已發行普通股數', '已發行', 'IssueShares', 'Issue'])
        if not ck or not sk:
            log('WARN', f'周轉率：公司基本資料欄位不符：{url}')
            continue
        for rec in records:
            code = str(rec.get(ck, '')).strip().upper()
            amount = to_number(rec.get(sk))
            if code and amount is not None and amount > 0:
                shares[code] = amount
    return shares


def add_quotes(records, keys, shares, items, closes, state):
    code_k, name_k, close_k, chg_k, hi_k, lo_k, vol_k, val_k = keys
    for rec in records:
        code = str(rec.get(code_k, '')).strip().upper()
        if code not in shares:
            continue
        price, volume = to_number(rec.get(close_k)), to_number(rec.get(vol_k))
        if price is None or volume is None or price <= 0 or volume <= 0:
            continue
        change = to_number(rec.get(chg_k))
        hi, lo = to_number(rec.get(hi_k)), to_number(rec.get(lo_k))
        item = [None] * 13
        item[1], item[2], item[3], item[4] = code, str(rec.get(name_k, '')).strip(), price, change
        if change is not None:
            prev = price - change
            if prev > 0:
                item[5] = round(change / prev * 100, 2)
                if hi is not None and lo is not None:
                    item[7] = round((hi - lo) / prev * 100, 2)
        item[8], item[9] = hi, lo
        item[10] = round(volume / 1000)
        amount = to_number(rec.get(val_k))
        if amount is not None:
            item[11] = round(amount / 1e8, 2)
        item[12] = round(volume / shares[code] * 100, 2)
        items.append(item)
        closes[code] = price
        if rec.get('Date'):
            d = net.roc_date_iso(str(rec['Date']).strip())
            if d > state['quote_date']:
                state['quote_date'] = d


def ranking():
    shares = load_issued_shares()
    if not shares:
        raise net.FatalError('無法取得上市櫃公司已發行股數')
    items, closes, state = [], {}, {'quote_date': ''}
    for url, keys in ((URL_TW_QUOTES, ('Code', 'Name', 'ClosingPrice', 'Change', 'HighestPrice', 'LowestPrice',
                                       'TradeVolume', 'TradeValue')),
                      (URL_OTC_QUOTES, ('SecuritiesCompanyCode', 'CompanyName', 'Close', 'Change', 'High', 'Low',
                                        'TradingShares', 'TransactionAmount'))):
        records = net.try_fetch_bulk(url)
        if records is None:
            log('WARN', f'周轉率：行情無法取得：{url}')
        else:
            add_quotes(records, keys, shares, items, closes, state)
    items.sort(key=lambda it: it[12], reverse=True)       # stable: ties keep source order
    top = items[:TOP]
    for i, it in enumerate(top, 1):
        it[0] = i
    return top, closes, state['quote_date']


# ------------------------------------------------------------------ institutional net buy
def first_list(obj, key):
    """First list stored under `key`, searching the JSON in document order."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key and isinstance(v, list):
                return v
            found = first_list(v, key)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = first_list(v, key)
            if found is not None:
                return found
    return None


def field_index(fields, must, also, fallback):
    for i, title in enumerate(fields or []):
        if isinstance(title, str) and must in title and (not also or also in title):
            return i
    return fallback


def read_chip_table(body_json, chips, fb_foreign, fb_trust):
    rows = first_list(body_json, 'data') or first_list(body_json, 'aaData') or []
    fields = first_list(body_json, 'fields') or []
    ci = field_index(fields, '代號', '', 0)
    fi = field_index(fields, '不含外資自營商', '買賣超', fb_foreign)
    ti = field_index(fields, '投信', '買賣超', fb_trust)
    added = 0
    for row in rows:
        if isinstance(row, list) and len(row) > max(ci, fi, ti):
            code = str(row[ci]).strip().upper()
            if net.is_valid_code(code):
                chips[code] = (to_number(row[fi]) or 0.0, to_number(row[ti]) or 0.0)
                added += 1
    return added


def get_json(url):
    status, body = net.http_get(url)
    if status != 200:
        return None, ''
    try:
        import json
        return json.loads(body), body
    except ValueError:
        return None, body


def read_twse(day, chips):
    time.sleep(TWSE_THROTTLE_S)
    js, body = get_json(URL_TWSE_T86 + day.strftime('%Y%m%d'))
    if js is None or '"stat":"ok"' not in body.replace(' ', '').lower() or day.strftime('%Y%m%d') not in body:
        return False
    return read_chip_table(js, chips, TWSE_FOREIGN_COL, TWSE_TRUST_COL) > 0


def read_tpex(day, chips):
    time.sleep(TPEX_THROTTLE_S)
    js, body = get_json(URL_TPEX_INSTI + day.strftime('%Y') + '%2F' + day.strftime('%m') + '%2F' + day.strftime('%d'))
    if js is None or '"stat":"ok"' not in body.replace(' ', '').lower():
        return False
    roc = f'{day.year - 1911}/{day:%m}/{day:%d}'
    if day.strftime('%Y%m%d') not in body and roc not in body:
        return False
    return read_chip_table(js, chips, TPEX_FOREIGN_COL, TPEX_TRUST_COL) > 0


def load_chip_days(today):
    days, labels, trade_dates = [], [], []
    day, tried = today, 0
    while len(days) < CHIP_FETCH_DAYS and tried < CHIP_LOOKBACK_DAYS:
        if day.weekday() < 5:
            chips = {}
            if read_twse(day, chips):
                chips['#TPEX'] = read_tpex(day, chips)
                if not chips['#TPEX']:
                    log('WARN', f'周轉率：櫃買中心 {day:%Y/%m/%d} 法人資料下載失敗，上櫃股相關欄位留空')
                days.append(chips)
                labels.append(day.strftime('%m/%d'))
                trade_dates.append(day.isoformat())
        day -= timedelta(days=1)
        tried += 1
    return days, labels, trade_dates


def chip_sum(days, code, span, side):
    if len(days) < span:
        return None
    total = 0.0
    for chips in days[:span]:
        if code in chips:
            total += chips[code][side]
        elif not chips.get('#TPEX'):
            return None
    return round(total / 1000)


# ------------------------------------------------------------------ close history (周漲跌%)
def load_history():
    rows = []
    if os.path.exists(HISTORY):
        with open(HISTORY, encoding='utf-8-sig', newline='') as f:
            for r in csv.DictReader(f):
                rows.append((r['日期'], r['代號'], float(r['收盤'])))
    return rows


def save_history(trade_date, closes):
    old = load_history()
    others = sorted({d for d, _, _ in old if d != trade_date}, reverse=True)[:HISTORY_KEEP_DAYS - 1]
    keep = set(others)
    rows = [(trade_date, c, p) for c, p in closes.items()] + [r for r in old if r[0] in keep]
    with open(HISTORY, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['日期', '代號', '收盤'])
        for d, c, p in rows:
            w.writerow([d, c, f'{p:g}'])


def week_base_date(quote_date, trade_dates):
    if not quote_date:
        return ''
    if not trade_dates:
        # Institutional data unavailable: fall back to the dates stored in the close history
        trade_dates = sorted({d for d, _, _ in load_history()} | {quote_date}, reverse=True)
    position = trade_dates.index(quote_date) + 1 if quote_date in trade_dates else 0
    if position == 0 and (not trade_dates or trade_dates[0] > quote_date):
        return ''
    idx = position + WEEK_TRADING_DAYS
    return trade_dates[idx - 1] if idx <= len(trade_dates) else ''


def run(today):
    """Returns dict with rows, note, status text. Raises nothing: failures keep the previous page."""
    try:
        top, closes, quote_date = ranking()
        if not top:
            raise net.FatalError('證交所、櫃買中心行情都無法取得')
        days, labels, trade_dates = load_chip_days(today)
        if quote_date:
            save_history(quote_date, closes)
        base = week_base_date(quote_date, trade_dates)
        base_closes = {c: p for d, c, p in load_history() if d == base} if base else {}
        for it in top:
            bc = base_closes.get(it[1])
            if bc:
                it[6] = round((it[3] / bc - 1) * 100, 2)
        rows = []
        for it in top:
            extra = []
            for span in (1, 3, 5):
                extra += [chip_sum(days, it[1], span, 0), chip_sum(days, it[1], span, 1)]
            rows.append(it + extra)
        spans = []
        for span in (1, 3, 5):
            if len(labels) >= span:
                spans.append(f'{span}日 ' + (labels[0] if span == 1 else f'{labels[span - 1]}~{labels[0]}'))
            else:
                spans.append(f'{span}日 資料不足')
        note = (f'證交所、櫃買中心 {quote_date} 收盤資料，周轉率 = 成交股數 ÷ 已發行普通股數，取前 {TOP} 名'
                f'（不含 ETF、權證）。成交量、法人買賣超單位：張。周漲跌% 與 '
                + (f'{base} 收盤比較' if base_closes else '5 個交易日前比較（收盤紀錄不足，目前留空）')
                + '。法人：' + '　'.join(spans))
        n_days = min(len(days), CHIP_MAX_DAYS)
        status = f'排行 {len(top)} 檔（{quote_date}），法人資料 {n_days} 個交易日'
        status = ('OK: ' if len(days) >= CHIP_MAX_DAYS else 'PARTIAL: ') + status + \
                 ('' if len(days) >= CHIP_MAX_DAYS else f'（不足 {CHIP_MAX_DAYS} 日的欄位留空）')
        return {'rows': rows, 'note': note, 'status': status, 'date': quote_date}
    except Exception as e:   # noqa: BLE001 - the turnover page must never stop the main update
        return {'rows': None, 'note': '', 'status': f'FAIL: {e}（周轉率頁維持上次內容）', 'date': ''}
