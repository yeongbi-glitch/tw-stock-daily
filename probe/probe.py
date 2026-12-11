"""Download raw TAIFEX files for the option-zone reference study."""
import os
import time
import requests

OUT = os.path.join(os.path.dirname(__file__), 'raw')
os.makedirs(OUT, exist_ok=True)
H = {'User-Agent': 'Mozilla/5.0'}
log = []


def save(name, r):
    path = os.path.join(OUT, name)
    with open(path, 'wb') as f:
        f.write(r.content)
    log.append(f'{r.status_code} {len(r.content):>9} {name} {r.headers.get("content-type", "")}')


def get(name, url, **kw):
    try:
        save(name, requests.request(kw.pop('method', 'GET'), url, headers=H, timeout=60, **kw))
    except Exception as e:                      # noqa: BLE001  probe only
        log.append(f'ERR {name} {e!r}')
    time.sleep(2)


RANGE = {'queryStartDate': '2026/11/16', 'queryEndDate': '2026/12/11'}
get('txo.csv', 'https://www.taifex.com.tw/cht/3/optDataDown', method='POST',
    data={'down_type': '1', 'commodity_id': 'TXO', 'commodity_id2': '', **RANGE})
get('tx.csv', 'https://www.taifex.com.tw/cht/3/futDataDown', method='POST',
    data={'down_type': '1', 'commodity_id': 'TX', 'commodity_id2': '', **RANGE})
get('fsp_opt.html', 'https://www.taifex.com.tw/cht/5/optIndxFSP')
get('fsp_fut.html', 'https://www.taifex.com.tw/cht/5/fSPPriceHist')

for d in ['2026_11_19', '2026_11_24', '2026_12_01', '2026_12_03', '2026_12_08', '2026_12_10']:
    get(f'Daily_{d}.zip',
        f'https://www.taifex.com.tw/file/taifex/Dailydownload/DailydownloadCSV/Daily_{d}.zip')

with open(os.path.join(os.path.dirname(__file__), 'out.txt'), 'w') as f:
    f.write('\n'.join(log) + '\n')
print('\n'.join(log))
