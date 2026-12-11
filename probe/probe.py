"""Download TAIFEX data for the option-wall study, keep only the rows we need (gzip).

Outputs in probe/raw/:
  txo_YYYYMM.csv.gz   TXO 一般時段，只留到期日在交易日後 10 天內的契約
  tx.csv.gz           TX 期貨日行情
  fsp_opt.html        選擇權最後結算價
  ticks_YYYYMMDD.csv.gz  TX 期貨日盤逐筆（已篩掉其他商品與夜盤）
"""
import csv
import gzip
import io
import os
import time
import zipfile
from datetime import date, timedelta

import requests

OUT = os.path.join(os.path.dirname(__file__), 'raw')
os.makedirs(OUT, exist_ok=True)
H = {'User-Agent': 'Mozilla/5.0'}
log = []


def req(method, url, **kw):
    for attempt in range(3):
        try:
            r = requests.request(method, url, headers=H, timeout=90, **kw)
            time.sleep(2)
            return r
        except requests.RequestException as e:
            log.append(f'retry {attempt} {url} {e!r}')
            time.sleep(5)
    return None


def write_gz(name, text):
    with gzip.open(os.path.join(OUT, name), 'wt', encoding='utf-8') as f:
        f.write(text)


def decode(b):
    try:
        return b.decode('cp950')
    except UnicodeDecodeError:
        return b.decode('utf-8-sig', errors='replace')


def ymd(t):
    t = t.strip().replace('/', '')
    return date(int(t[:4]), int(t[4:6]), int(t[6:8]))


# ---------------------------------------------------------------- 選擇權（逐月）
months = [(2026, m) for m in range(8, 13)]
for y, m in months:
    first = date(y, m, 1)
    last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
    last = min(last, date(2026, 12, 11))
    r = req('POST', 'https://www.taifex.com.tw/cht/3/optDataDown',
            data={'down_type': '1', 'commodity_id': 'TXO', 'commodity_id2': '',
                  'queryStartDate': first.strftime('%Y/%m/%d'), 'queryEndDate': last.strftime('%Y/%m/%d')})
    if r is None:
        log.append(f'ERR txo {y}{m:02d}')
        continue
    rows = list(csv.reader(io.StringIO(decode(r.content))))
    head = [c.strip() for c in rows[0]] if rows else []
    keep = [rows[0]] if rows else []
    try:
        i_d, i_s, i_e = head.index('交易日期'), head.index('交易時段'), head.index('契約到期日')
        for rec in rows[1:]:
            if len(rec) <= i_e or rec[i_s].strip() != '一般' or not rec[i_e].strip().isdigit():
                continue
            gap = (ymd(rec[i_e]) - ymd(rec[i_d])).days
            if 0 < gap <= 10:
                keep.append(rec)
    except ValueError:
        log.append(f'bad header {y}{m:02d}: {head[:5]}')
    buf = io.StringIO()
    csv.writer(buf).writerows(keep)
    write_gz(f'txo_{y}{m:02d}.csv.gz', buf.getvalue())
    log.append(f'{r.status_code} txo {y}{m:02d} raw {len(r.content)} kept {len(keep)}')

# ---------------------------------------------------------------- 期貨日行情
r = req('POST', 'https://www.taifex.com.tw/cht/3/futDataDown',
        data={'down_type': '1', 'commodity_id': 'TX', 'commodity_id2': '',
              'queryStartDate': '2026/07/25', 'queryEndDate': '2026/12/11'})
if r is not None:
    write_gz('tx.csv.gz', decode(r.content))
    log.append(f'{r.status_code} tx {len(r.content)}')

r = req('GET', 'https://www.taifex.com.tw/cht/5/optIndxFSP')
if r is not None:
    with open(os.path.join(OUT, 'fsp_opt.html'), 'wb') as f:
        f.write(r.content)
    log.append(f'{r.status_code} fsp {len(r.content)}')

# ---------------------------------------------------------------- 逐筆（能抓多少抓多少）
d = date(2026, 10, 15)
while d <= date(2026, 12, 11):
    if d.weekday() < 5:
        url = ('https://www.taifex.com.tw/file/taifex/Dailydownload/DailydownloadCSV/'
               f'Daily_{d:%Y_%m_%d}.zip')
        r = req('GET', url)
        if r is not None and r.content[:2] == b'PK':
            z = zipfile.ZipFile(io.BytesIO(r.content))
            lines = []
            for name in z.namelist():
                text = decode(z.read(name))
                for i, ln in enumerate(text.splitlines()):
                    parts = ln.split(',')
                    if i == 0:
                        if not lines:
                            lines.append(ln)
                        continue
                    if len(parts) > 4 and parts[1].strip() == 'TX':
                        t = parts[3].strip()
                        if t.isdigit() and 84500 <= int(t) <= 134500:
                            lines.append(ln)
            write_gz(f'ticks_{d:%Y%m%d}.csv.gz', '\n'.join(lines))
            log.append(f'200 ticks {d} rows {len(lines) - 1}')
        else:
            log.append(f'--  ticks {d} not available')
    d += timedelta(days=1)

with open(os.path.join(os.path.dirname(__file__), 'out.txt'), 'w') as f:
    f.write('\n'.join(log) + '\n')
print('\n'.join(log))
