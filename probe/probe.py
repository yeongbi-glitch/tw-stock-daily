"""Futures daily (month by month) + option final settlement page."""
import os
import time
import requests

OUT = os.path.join(os.path.dirname(__file__), 'raw2')
os.makedirs(OUT, exist_ok=True)
H = {'User-Agent': 'Mozilla/5.0'}
log = []
RANGES = [('2026/10/20', '2026/10/31'), ('2026/11/01', '2026/11/30'), ('2026/12/01', '2026/12/11')]
for i, (a, b) in enumerate(RANGES):
    r = requests.post('https://www.taifex.com.tw/cht/3/futDataDown', headers=H, timeout=90,
                      data={'down_type': '1', 'commodity_id': 'TX', 'commodity_id2': '',
                            'queryStartDate': a, 'queryEndDate': b})
    with open(os.path.join(OUT, f'tx_{i}.csv'), 'wb') as f:
        f.write(r.content)
    log.append(f'{r.status_code} tx {a}-{b} {len(r.content)}')
    time.sleep(3)
r = requests.get('https://www.taifex.com.tw/cht/5/optIndxFSP', headers=H, timeout=90)
with open(os.path.join(OUT, 'fsp_opt.html'), 'wb') as f:
    f.write(r.content)
log.append(f'{r.status_code} fsp {len(r.content)}')
with open(os.path.join(os.path.dirname(__file__), 'out.txt'), 'w') as f:
    f.write('\n'.join(log) + '\n')
print('\n'.join(log))
