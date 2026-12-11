"""期交所下載：選擇權每日行情、期貨每日行情、期貨逐筆、選擇權最後結算價。

  optDataDown  POST，CSV (cp950)，一次最多一個月；每天約 0.6 MB
  futDataDown  POST，CSV (cp950)，一次最多一個月
  Daily_YYYY_MM_DD.zip  期貨逐筆（全部商品），約 3 MB；期交所只保留近 30 個交易日；
                        檔名日期 D 含 D 日盤與前一晚夜盤，約 16:45 公布
  optIndxFSP   HTML，選擇權最後結算價（近一年）
解析都是純函式（離線測試），fetch_* 才連網，每次請求之間暫停。
"""
import html
import io
import re
import time
import zipfile
from datetime import date

import requests

URL_OPT = 'https://www.taifex.com.tw/cht/3/optDataDown'
URL_FUT = 'https://www.taifex.com.tw/cht/3/futDataDown'
URL_TICK = 'https://www.taifex.com.tw/file/taifex/Dailydownload/DailydownloadCSV/Daily_{:%Y_%m_%d}.zip'
URL_FSP = 'https://www.taifex.com.tw/cht/5/optIndxFSP'
HEADERS = {'User-Agent': 'Mozilla/5.0'}
TIMEOUT_S = 90
RETRIES = 3
PAUSE_S = 2.0
DAY_START, DAY_END = 84500, 134500


class FetchError(Exception):
    pass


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


def _decode(raw):
    try:
        return raw.decode('cp950')
    except UnicodeDecodeError:
        return raw.decode('utf-8-sig', errors='replace')


def _csv_or_empty(raw):
    """期交所查無資料時回 HTML 頁；當成空字串。"""
    text = _decode(raw)
    return '' if text.lstrip().startswith('<') else text


def _form(commodity, start, end):
    return {'down_type': '1', 'commodity_id': commodity, 'commodity_id2': '',
            'queryStartDate': start.strftime('%Y/%m/%d'), 'queryEndDate': end.strftime('%Y/%m/%d')}


def fetch_options(start, end):
    """TXO 每日行情 CSV 文字（start..end 不可超過一個月）。"""
    return _csv_or_empty(_request('POST', URL_OPT, data=_form('TXO', start, end)).content)


def fetch_futures(start, end):
    """TX 每日行情 CSV 文字（start..end 不可超過一個月）。"""
    return _csv_or_empty(_request('POST', URL_FUT, data=_form('TX', start, end)).content)


def filter_ticks(text):
    """逐筆 CSV → 只留表頭與 TX 日盤，縮小到約 1/20。"""
    out = []
    for i, ln in enumerate(text.splitlines()):
        if i == 0:
            out.append(ln)
            continue
        parts = ln.split(',')
        if len(parts) > 4 and parts[1].strip() == 'TX':
            t = parts[3].strip()
            if t.isdigit() and DAY_START <= int(t) <= DAY_END:
                out.append(ln)
    return '\n'.join(out)


def fetch_ticks(day):
    """D 日的 TX 日盤逐筆 CSV 文字；檔案還沒公布或已過保留期回傳 None。"""
    try:
        r = _request('GET', URL_TICK.format(day))
    except FetchError:
        return None
    if r.content[:2] != b'PK':
        return None
    z = zipfile.ZipFile(io.BytesIO(r.content))
    return filter_ticks('\n'.join(_decode(z.read(n)) for n in z.namelist()))


def parse_fsp(page):
    """最後結算價頁 HTML → {契約代碼: (結算日, 結算價)}，例如 '202612W2': (2026-12-09, 38626.0)。"""
    t = re.sub(r'<[^>]+>', ' ', page)
    t = re.sub(r'\s+', ' ', html.unescape(t))
    out = {}
    for m in re.finditer(r'(\d{4})/(\d\d)/(\d\d) (\d{6}(?:[WF]\d)?) (\d+(?:\.\d+)?)', t):
        out[m.group(4)] = (date(int(m.group(1)), int(m.group(2)), int(m.group(3))), float(m.group(5)))
    return out


def fetch_fsp():
    r = _request('GET', URL_FSP)
    return parse_fsp(r.content.decode('utf-8', errors='replace'))
