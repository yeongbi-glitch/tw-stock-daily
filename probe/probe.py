"""One-off probe (2): TWSE TAIEX history URL candidates. Writes probe/out.txt."""
import requests
H = {'User-Agent': 'Mozilla/5.0'}
out = []
for url in ['https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_HIST?date=20261101&response=json',
            'https://www.twse.com.tw/indicesReport/MI_5MINS_HIST?response=json&date=20261101',
            'https://www.twse.com.tw/exchangeReport/MI_5MINS_HIST?response=json&date=20261101',
            'https://openapi.twse.com.tw/v1/indicesReport/MI_5MINS_HIST']:
    try:
        r = requests.get(url, headers=H, timeout=30)
        out.append(f'== {url}\nstatus {r.status_code} ctype {r.headers.get("Content-Type")}\n{r.text[:900]}')
    except Exception as e:
        out.append(f'== {url}\nERR {e}')
open('probe/out.txt', 'w', encoding='utf-8').write('\n'.join(out))
