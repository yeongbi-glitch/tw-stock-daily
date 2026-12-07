"""Daily bars of 加權指數 (TWSE) and 台指期全日盤 (TAIFEX), one calendar month per request.

加權指數  TWSE 發行量加權股價指數歷史資料 (JSON): 日期 (ROC), 開盤, 最高, 最低, 收盤. No volume.
台指期    TAIFEX 期貨每日交易行情下載 (CSV, cp950), commodity TX, every contract month and both sessions.
          A row dated D with 交易時段「盤後」is the night session BEFORE D's day session (15:00 of the
          previous trading day to 05:00), so the 全日盤 bar of D is:
            open = 盤後(D) open (day open when there was no night trade), high / low = both sessions,
            close = 一般(D) close, volume = both sessions.
          近月 = the monthly contract (到期月份 YYYYMM, weeklies excluded) with the most day-session volume,
          which also handles the roll on settlement day.
Parsers are pure functions (tested offline); fetch_* do the HTTP with a pause between requests.
"""
import csv
import io
import time
from datetime import date

import requests

URL_TAIEX = 'https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_HIST?date={:%Y%m}01&response=json'
URL_TAIFEX = 'https://www.taifex.com.tw/cht/3/futDataDown'
HEADERS = {'User-Agent': 'Mozilla/5.0'}
TIMEOUT_S = 60
RETRIES = 3
PAUSE_S = 2.0
DAY, NIGHT = '一般', '盤後'


class FetchError(Exception):
    pass


def num(text):
    t = str(text).replace(',', '').strip()
    if t in ('', '-', '--'):
        return None
    return float(t)


def roc_date(text):
    y, m, d = (int(x) for x in str(text).strip().split('/'))
    return date(y + 1911, m, d)


# ------------------------------------------------------------------ parsers
def parse_taiex(js):
    """{date: (o, h, l, c, 0)} from the TWSE JSON. Raises FetchError when the answer is not OK."""
    if str(js.get('stat', '')).upper() != 'OK':
        raise FetchError(f'TWSE: {js.get("stat")}')
    fields = js.get('fields') or []
    rows = js.get('data') or []
    if not fields:                                   # newer pages: {'tables': [{'fields', 'data'}]}
        for t in js.get('tables') or []:
            if '收盤指數' in (t.get('fields') or []):
                fields, rows = t['fields'], t.get('data') or []
                break
    try:
        idx = [fields.index(k) for k in ('日期', '開盤指數', '最高指數', '最低指數', '收盤指數')]
    except ValueError as e:
        raise FetchError(f'TWSE fields: {fields}') from e
    out = {}
    for r in rows:
        d = roc_date(r[idx[0]])
        o, h, lo, c = (num(r[i]) for i in idx[1:])
        if None not in (o, h, lo, c):
            out[d] = (o, h, lo, c, 0)
    return out


def parse_taifex(text):
    """{date: (o, h, l, c, volume)} 全日盤 near-month TX bars from the TAIFEX CSV text."""
    rows = list(csv.reader(io.StringIO(text)))
    if not rows or '交易日期' not in rows[0][0]:
        raise FetchError('TAIFEX: no CSV header (holiday-only range or the page changed)')
    head = [h.strip() for h in rows[0]]
    col = {k: head.index(k) for k in ('交易日期', '契約', '到期月份(週別)', '開盤價', '最高價', '最低價',
                                      '收盤價', '成交量', '交易時段')}
    by_day = {}                                      # date -> {(contract, session): (o, h, l, c, v)}
    for r in rows[1:]:
        if len(r) <= col['交易時段'] or r[col['契約']].strip() != 'TX':
            continue
        month = r[col['到期月份(週別)']].strip()
        if len(month) != 6 or not month.isdigit():
            continue                                 # weekly contracts and spreads
        y, m, d = (int(x) for x in r[col['交易日期']].strip().split('/'))
        o, h, lo, c = (num(r[col[k]]) for k in ('開盤價', '最高價', '最低價', '收盤價'))
        v = num(r[col['成交量']]) or 0
        session = r[col['交易時段']].strip()
        by_day.setdefault(date(y, m, d), {})[(month, session)] = (o, h, lo, c, int(v))
    out = {}
    for d, quotes in by_day.items():
        days = {m: q for (m, s), q in quotes.items() if s == DAY and None not in q[:4]}
        if not days:
            continue                                 # no day session yet
        month = max(days, key=lambda m: days[m][4])
        o, h, lo, c, v = days[month]
        night = quotes.get((month, NIGHT))
        if night and None not in night[:4]:
            o = night[0]
            h, lo, v = max(h, night[1]), min(lo, night[2]), v + night[4]
        out[d] = (o, h, lo, c, v)
    return out


# ------------------------------------------------------------------ HTTP
def _request(method, url, **kw):
    last = None
    for attempt in range(1, RETRIES + 1):
        try:
            r = requests.request(method, url, headers=HEADERS, timeout=TIMEOUT_S, **kw)
            r.raise_for_status()
            time.sleep(PAUSE_S)
            return r
        except requests.RequestException as e:
            last = e
            time.sleep(PAUSE_S * attempt * 2)
    raise FetchError(f'{url}: {last}')


def fetch_taiex_month(first_day):
    return parse_taiex(_request('GET', URL_TAIEX.format(first_day)).json())


def fetch_tx_month(first_day, last_day):
    form = {'down_type': '1', 'commodity_id': 'TX', 'commodity_id2': '',
            'queryStartDate': first_day.strftime('%Y/%m/%d'), 'queryEndDate': last_day.strftime('%Y/%m/%d')}
    r = _request('POST', URL_TAIFEX, data=form)
    try:
        text = r.content.decode('cp950')
    except UnicodeDecodeError:
        text = r.content.decode('utf-8-sig', errors='replace')
    if text.lstrip().startswith('<'):
        return {}                                    # HTML answer: no trading in the range
    return parse_taifex(text)
