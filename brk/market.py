"""Downloads for the breakout scan: electronics list, daily OHLCV of one date, foreign / trust net buy.

Price sources, per market, in order:
  1. per-date page  (TWSE MI_INDEX / TPEx dailyQuotes)  -> any past date, used for back-fill
  2. OpenAPI snapshot (STOCK_DAY_ALL / mainboard quotes) -> latest day only, same URLs as rev/turnover.py
Columns are found by their titles, not by position, so a reordered page still parses.
"""
import json
import time

from rev import net, turnover
from rev.net import log, to_number

URL_TWSE_DAY = 'https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?type=ALLBUT0999&response=json&date='
URL_TPEX_DAY = 'https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes?type=EW&id=&response=json&date='
TWSE_THROTTLE_S, TPEX_THROTTLE_S = turnover.TWSE_THROTTLE_S, turnover.TPEX_THROTTLE_S

# column title fragments shared by both per-date pages
COL_CODE, COL_OPEN, COL_HIGH, COL_LOW, COL_CLOSE, COL_VOL = '代號', '開盤', '最高', '最低', '收盤', '成交股數'


# ------------------------------------------------------------------ electronics list
def electronics(cfg):
    """{code: (name, market)} for listed + OTC companies in the electronics industries."""
    codes = set(cfg['產業代碼'])
    names = set(cfg['產業名稱'])
    result = {}
    for url, market in ((turnover.URL_TW_COMPANY, 'TWSE'), (turnover.URL_OTC_COMPANY, 'TPEX')):
        records = net.try_fetch_bulk(url)
        if records is None:
            log('WARN', f'突破：公司基本資料無法取得：{url}')
            continue
        ck = turnover.find_key(records[0], ['公司代號', 'SecuritiesCompanyCode'])
        nk = turnover.find_key(records[0], ['公司簡稱', 'CompanyAbbreviation'])
        ik = turnover.find_key(records[0], ['產業別', 'SecuritiesIndustryCode', 'Industry'])
        if not (ck and nk and ik):
            log('WARN', f'突破：公司基本資料欄位不符：{url}')
            continue
        for rec in records:
            code = str(rec.get(ck, '')).strip().upper()
            industry = str(rec.get(ik, '')).strip()
            if industry.isdigit():
                industry = industry.zfill(2)
            if code and (industry in codes or industry in names):
                result[code] = (str(rec.get(nk, '')).strip(), market)
    return result


# ------------------------------------------------------------------ prices of one date
def _tables(obj):
    """Every dict that carries both 'fields' and 'data' lists (pages nest them differently)."""
    if isinstance(obj, dict):
        if isinstance(obj.get('fields'), list) and isinstance(obj.get('data'), list):
            yield obj
        for v in obj.values():
            yield from _tables(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _tables(v)


def _col(fields, fragment):
    for i, title in enumerate(fields):
        if isinstance(title, str) and fragment in title:
            return i
    return -1


def parse_day_page(js, wanted):
    """{code: (open, high, low, close, volume_lots)} from a per-date JSON page."""
    out = {}
    for table in _tables(js):
        fields = table['fields']
        idx = [_col(fields, f) for f in (COL_CODE, COL_OPEN, COL_HIGH, COL_LOW, COL_CLOSE, COL_VOL)]
        if min(idx) < 0:
            continue                       # index table, totals table, ...
        for row in table['data']:
            if not isinstance(row, list) or len(row) <= max(idx):
                continue
            code = str(row[idx[0]]).strip().upper()
            if code not in wanted:
                continue
            bar = _bar(*(row[i] for i in idx[1:]))
            if bar:
                out[code] = bar
    return out


def _bar(o, h, l, c, v):
    """Valid OHLCV tuple (volume in lots) or None for no-trade rows ('--')."""
    o, h, l, c, v = (to_number(x) for x in (o, h, l, c, v))
    if None in (o, h, l, c, v) or c <= 0 or v <= 0:
        return None
    return o, h, l, c, round(v / 1000)


def _date_in_body(body, day):
    roc = f'{day.year - 1911}/{day:%m}/{day:%d}'
    return day.strftime('%Y%m%d') in body or day.strftime('%Y/%m/%d') in body or roc in body


def _get_day_page(url, day, throttle):
    time.sleep(throttle)
    status, body = net.http_get(url)
    if status != 200:
        return None
    if '"stat":"ok"' not in body.replace(' ', '').lower() or not _date_in_body(body, day):
        return None
    try:
        return json.loads(body)
    except ValueError:
        return None


def _snapshot(url, keys, day, wanted):
    """OpenAPI latest-day quotes, only when their date is `day`."""
    records = net.try_fetch_bulk(url)
    if not records:
        return {}
    first_date = str(records[0].get('Date', '')).strip()
    if not first_date or net.roc_date_iso(first_date) != day.isoformat():
        return {}
    ck = keys[0]
    out = {}
    for rec in records:
        code = str(rec.get(ck, '')).strip().upper()
        if code in wanted:
            bar = _bar(*(rec.get(k) for k in keys[1:]))
            if bar:
                out[code] = bar
    return out


TWSE_SNAP_KEYS = ('Code', 'OpeningPrice', 'HighestPrice', 'LowestPrice', 'ClosingPrice', 'TradeVolume')
TPEX_SNAP_KEYS = ('SecuritiesCompanyCode', 'Open', 'High', 'Low', 'Close', 'TradingShares')


def prices_of_day(day, stocks):
    """Returns (twse_bars, tpex_bars); each is {} when that market has no data for `day`."""
    tw_codes = {c for c, (_, m) in stocks.items() if m == 'TWSE'}
    otc_codes = {c for c, (_, m) in stocks.items() if m == 'TPEX'}

    js = _get_day_page(URL_TWSE_DAY + day.strftime('%Y%m%d'), day, TWSE_THROTTLE_S)
    tw = parse_day_page(js, tw_codes) if js else {}
    if not tw:
        tw = _snapshot(turnover.URL_TW_QUOTES, TWSE_SNAP_KEYS, day, tw_codes)

    otc = {}
    if tw:                                 # TPEx is only asked on TWSE trading days
        js = _get_day_page(URL_TPEX_DAY + day.strftime('%Y') + '%2F' + day.strftime('%m') + '%2F'
                           + day.strftime('%d'), day, TPEX_THROTTLE_S)
        otc = parse_day_page(js, otc_codes) if js else {}
        if not otc:
            otc = _snapshot(turnover.URL_OTC_QUOTES, TPEX_SNAP_KEYS, day, otc_codes)
    return tw, otc


# ------------------------------------------------------------------ institutional net buy
def chips_of_day(day):
    """({code: (foreign lots, trust lots)}, twse_ok, tpex_ok). Reuses the 周轉率 parsers;
    foreign = 外資及陸資(不含外資自營商) net buy, the same column as the 周轉率 page."""
    chips = {}
    tw_ok = turnover.read_twse(day, chips)
    otc_ok = turnover.read_tpex(day, chips) if tw_ok else False
    lots = {code: (round(v[0] / 1000), round(v[1] / 1000))
            for code, v in chips.items() if not code.startswith('#')}
    return lots, tw_ok, otc_ok
