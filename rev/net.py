"""HTTP access shared by the revenue jobs (port of HttpGet / TryFetchBulk / FetchFinMind)."""
import os
import time

import requests

URL_FINMIND = 'https://api.finmindtrade.com/api/v4/data'
HTTP_ATTEMPTS = 3
THROTTLE_S = 1.2                  # pause before each FinMind request
UA = {'User-Agent': 'Mozilla/5.0'}


class FatalError(Exception):
    """Stops the whole run; the previous outputs are kept."""


class Stats:
    requests = 0
    failures = 0
    log = []                      # (level, message)


def log(level, message):
    Stats.log.append((level, message))
    print(f'[{level}] {message}')


def http_get(url, token=''):
    """GET with retries on transport errors and 5xx. Returns (status, text); 4xx returns at once."""
    headers = dict(UA)
    if token:
        headers['Authorization'] = f'Bearer {token}'
    status, text = 0, ''
    for attempt in range(1, HTTP_ATTEMPTS + 1):
        if attempt > 1:
            time.sleep(2 * attempt)
        try:
            r = requests.get(url, headers=headers, timeout=(10, 60))
            status = r.status_code
            if status == 200:
                r.encoding = 'utf-8'
                return status, r.text
            if 400 <= status < 500:
                return status, ''
        except requests.RequestException:
            status = 0
    return status, text


def try_fetch_bulk(url):
    """JSON array of records, or None (the source can answer 200 with an HTML page)."""
    status, body = http_get(url)
    if status != 200 or not body.strip().startswith('['):
        return None
    try:
        data = requests.models.complexjson.loads(body)
    except ValueError:
        return None
    return data if isinstance(data, list) and data else None


def fetch_bulk(url):
    data = try_fetch_bulk(url)
    if data is None:
        raise FatalError(f'整批資料下載失敗或內容不符：{url}')
    return data


def token():
    return os.environ.get('FINMIND_TOKEN', '').strip()


def finmind(dataset, code, start_date):
    """Data rows, or None when this one request failed. Quota / ban answers stop the run."""
    url = f'{URL_FINMIND}?dataset={dataset}&data_id={code}&start_date={start_date.isoformat()}'
    time.sleep(THROTTLE_S)
    Stats.requests += 1
    tk = token()
    status, body = http_get(url, tk)
    if status in (400, 401) and tk:
        raise FatalError(f'FinMind 拒絕請求（HTTP {status}），請確認 GitHub Secret FINMIND_TOKEN 是否正確')
    if status in (402, 403):
        raise FatalError(f'FinMind 已達使用上限或 IP 遭封鎖（HTTP {status}）')
    if status == 200 and '"status":200' in body[:200].replace(' ', ''):
        try:
            return requests.models.complexjson.loads(body).get('data', [])
        except ValueError:
            return None
    return None


def finmind_all(dataset):
    """Whole-market list without data_id (used for the stock-name fallback)."""
    status, body = http_get(f'{URL_FINMIND}?dataset={dataset}', token())
    if status == 200 and '"status":200' in body[:200].replace(' ', ''):
        try:
            return requests.models.complexjson.loads(body).get('data', [])
        except ValueError:
            return None
    return None


# ------------------------------------------------------------------ value helpers (VBA ToNumber etc.)
def to_number(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(',', '')
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def to_ratio(v):
    n = to_number(v)
    return None if n is None else n / 100


def val(v):
    """VBA Val(): leading number, else 0."""
    n = to_number(v)
    return 0.0 if n is None else n


def roc_month_serial(text):
    packed = int(val(text))
    return (packed // 100 + 1911) * 12 + packed % 100 - 1 if packed > 0 else 0


def roc_month_text(text):
    packed = int(val(text))
    return f'{packed // 100 + 1911}-{packed % 100:02d}'


def roc_date_iso(text):
    packed = int(val(text))
    return f'{packed // 10000 + 1911}-{(packed // 100) % 100:02d}-{packed % 100:02d}'


def is_valid_code(code):
    return 4 <= len(code) <= 6 and all(c.isdigit() or ('A' <= c <= 'Z') for c in code)
