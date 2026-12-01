"""Download one trading day from TAIFEX (same three pages and POST data as the VBA version).

The VBA dropped each table on a worksheet and read fixed cells (F2, N53, O16 ...).
Here the tables are read by their labels instead of by position, with the same checks
SourceDataReady() made: the row labels must be present and every value must be numeric.
"""
import time

import requests
from bs4 import BeautifulSoup

URL_FUT_DAILY = 'https://www.taifex.com.tw/cht/3/futDailyMarketReport'
URL_CALL_PUT = 'https://www.taifex.com.tw/cht/3/callsAndPutsDate'
URL_FUT_CONTRACTS = 'https://www.taifex.com.tw/cht/3/futContractsDate'

HEADERS = {'User-Agent': 'Mozilla/5.0',
           'Content-Type': 'application/x-www-form-urlencoded'}
RETRIES = 3
PAUSE_S = 2.0          # pause between requests: be gentle with the TAIFEX server

NO_TRADING = 'NO_TRADING'
INCOMPLETE = 'INCOMPLETE'
OK = 'OK'


class SourceError(Exception):
    """Page fetched but the expected table / label / number is missing."""


# ------------------------------------------------------------------ HTTP / HTML helpers
def post(url, data):
    last = None
    for attempt in range(1, RETRIES + 1):
        try:
            r = requests.post(url, data=data, headers=HEADERS, timeout=30)
            r.raise_for_status()
            r.encoding = 'utf-8'
            time.sleep(PAUSE_S)
            return r.text
        except requests.RequestException as e:
            last = e
            time.sleep(PAUSE_S * attempt * 2)
    raise SourceError(f'{url}: {last}')


def own_rows(table):
    """table.rows of the DOM: rows of this table only, not of nested tables."""
    return [tr for tr in table.find_all('tr') if tr.find_parent('table') is table]


def cell_texts(tr):
    return [' '.join(td.get_text(' ', strip=True).split())
            for td in tr.find_all(['td', 'th'], recursive=False)]


def to_num(text):
    t = text.replace(',', '').replace(' ', '')
    if t in ('', '-', '--'):
        raise ValueError(text)
    v = float(t)
    return int(v) if v.is_integer() else v


def trailing_numbers(cells, count):
    """Last `count` cells as numbers (the open-interest columns are at the right end)."""
    if len(cells) < count:
        raise SourceError(f'too few cells: {cells}')
    return [to_num(c) for c in cells[-count:]]


def no_data(html):
    return '查無資料' in html or '沒有符合條件的資料' in html


# ------------------------------------------------------------------ the three pages
def fut_daily(day):
    """TX near-month: open, high, low, last, change text. None when there was no trading."""
    html = post(URL_FUT_DAILY, {'queryType': '2', 'marketCode': '0', 'commodity_id': 'TX',
                                'queryDate': day.strftime('%Y/%m/%d')})
    if no_data(html):
        return None
    soup = BeautifulSoup(html, 'lxml')
    for table in soup.find_all('table'):
        for tr in own_rows(table):
            cells = cell_texts(tr)
            if len(cells) >= 7 and cells[0] == 'TX':
                try:
                    o, h, lo, last = (to_num(c) for c in cells[2:6])
                except ValueError:
                    raise SourceError(f'TX row not numeric: {cells[:7]}')
                return {'開盤': o, '最高': h, '最低': lo, '成交價': last,
                        '漲跌': cells[6].replace(' ', '') + ' '}
    return None


def calls_and_puts(day):
    """Foreign-investor TXO open interest: call / put net contracts and net value (NT$ thousand)."""
    html = post(URL_CALL_PUT, {'queryType': '1', 'goDay': '', 'doQuery': '1', 'dateaddcnt': '',
                               'queryDate': day.strftime('%Y/%m/%d'), 'commodityId': ''})
    if no_data(html):
        raise SourceError('callsAndPutsDate: no data')
    soup = BeautifulSoup(html, 'lxml')
    table = next((t for t in soup.find_all('table') if '臺指選擇權' in t.get_text()), None)
    if table is None:
        raise SourceError('callsAndPutsDate: TXO table not found')

    product, side, found = None, None, {}
    for tr in own_rows(table):
        cells = cell_texts(tr)
        for c in cells:
            if c.endswith('選擇權') and c not in ('買權', '賣權'):
                product = c
            elif c in ('買權', '賣權'):
                side = c
        if product != '臺指選擇權' or side is None:
            continue
        if any('外資' in c for c in cells[:6]):
            qty, amt = trailing_numbers(cells, 2)      # OI net contracts, OI net value
            found[side] = (qty, amt)
    if '買權' not in found or '賣權' not in found:
        raise SourceError(f'callsAndPutsDate: foreign rows missing ({list(found)})')
    return {'買權口數': found['買權'][0], '買權金額': found['買權'][1],
            '賣權口數': found['賣權'][0], '賣權金額': found['賣權'][1]}


def fut_contracts(day):
    """TX futures open interest, net contracts of dealers / trust / foreign investors."""
    html = post(URL_FUT_CONTRACTS, {'queryDate': day.strftime('%Y/%m/%d')})
    if no_data(html):
        raise SourceError('futContractsDate: no data')
    soup = BeautifulSoup(html, 'lxml')
    tables = soup.find_all('table')
    if not tables:
        raise SourceError('futContractsDate: no table')

    product, found = None, {}
    for tr in own_rows(tables[0]):
        cells = cell_texts(tr)
        for c in cells[:3]:
            if c.endswith('期貨'):
                product = c
        if product != '臺股期貨':
            continue
        who = next((c for c in cells[:4] if c in ('自營商', '投信') or '外資' in c), None)
        if who is None:
            continue
        key = '外資' if '外資' in who else who
        found[key] = trailing_numbers(cells, 2)[0]     # OI net contracts (column before net value)
    if set(found) != {'自營商', '投信', '外資'}:
        raise SourceError(f'futContractsDate: TX rows missing ({list(found)})')
    return {'外資淨部位': found['外資'], '投信淨部位': found['投信'], '自營淨部位': found['自營商']}


def download_day(day):
    """Returns (status, row). status: OK / NO_TRADING / INCOMPLETE."""
    fut = fut_daily(day)
    if fut is None:
        return NO_TRADING, None
    try:
        row = {'日期': day}
        row.update(fut)
        row.update(calls_and_puts(day))
        row.update(fut_contracts(day))
    except (SourceError, ValueError) as e:
        print(f'  {day}: incomplete -> {e}')
        return INCOMPLETE, None
    return OK, row
