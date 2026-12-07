"""One-off probe: what do TWSE MI_5MINS_HIST and TAIFEX futDataDown return? Writes probe/out.txt."""
import io, json, csv, requests
out = []
H = {'User-Agent': 'Mozilla/5.0'}
r = requests.get('https://www.twse.com.tw/rwd/zh/indicesReport/MI_5MINS_HIST?date=20261101&response=json', headers=H, timeout=30)
out.append(f'TWSE status {r.status_code}\n' + r.text[:1500])
r = requests.get('https://www.twse.com.tw/rwd/zh/indicesReport/MI_5MINS_HIST?date=20251101&response=json', headers=H, timeout=30)
out.append(f'TWSE 2025-11 status {r.status_code}\n' + r.text[:600])
form = {'down_type': '1', 'commodity_id': 'TX', 'commodity_id2': '', 'queryStartDate': '2026/11/24', 'queryEndDate': '2026/12/07'}
r = requests.post('https://www.taifex.com.tw/cht/3/futDataDown', data=form, headers=H, timeout=60)
out.append(f'TAIFEX status {r.status_code} ctype {r.headers.get("Content-Type")} len {len(r.content)}')
for enc in ('cp950', 'utf-8-sig'):
    try:
        text = r.content.decode(enc); out.append('decoded ' + enc); break
    except UnicodeDecodeError:
        continue
rows = list(csv.reader(io.StringIO(text)))
out.append('HEADER ' + json.dumps(rows[0], ensure_ascii=False))
for row in rows[1:]:
    if len(row) > 2 and len(row[2].strip()) == 6:
        out.append(json.dumps(row, ensure_ascii=False))
form2 = dict(form, queryStartDate='2026/01/01', queryEndDate='2026/03/31')
r2 = requests.post('https://www.taifex.com.tw/cht/3/futDataDown', data=form2, headers=H, timeout=60)
out.append(f'TAIFEX 3-month range status {r2.status_code} len {len(r2.content)} head {r2.content[:200]!r}')
open('probe/out.txt', 'w', encoding='utf-8').write('\n'.join(out))
