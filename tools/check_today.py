"""Should this scheduled run do the work, or is today's update already done?

  python tools/check_today.py op|rev|brk|opz

Writes `run=true|false` (and for rev `mode=turnover` when only 周轉率 is stale)
to $GITHUB_OUTPUT, and prints the reason. Used by the
scheduled retries: each workflow is scheduled 3 times, 30 minutes apart; a retry
skips itself when the page already has today's data. Manual runs never call this.

  op   done when data/op_history.csv has a row for today
  rev  done when docs/rev/status.json shows OK with 股價資料日 and 法人資料日 = today
       and 周轉率 built from today's TWSE data; if only 周轉率 is behind, the run
       uses mode turnover (no FinMind requests)
  brk  done when docs/brk/status.json shows OK with 行情資料日 = today
  opz  done when docs/opz/status.json shows OK with 資料日 = today

A run before the page's earliest useful time (data not out yet) is skipped:
GitHub's own schedule has fired at 14:46, which cost a full FinMind round for rev.
A weekday without TWSE trading (holiday, typhoon) counts as done after 15:00,
so the retries do not spend download quota on a closed market.
Only the standard library is used, so this runs before `pip install`.
"""
import csv
import json
import os
import sys
import urllib.request
from datetime import datetime, time, timedelta, timezone

ROOT = os.path.join(os.path.dirname(__file__), '..')
TW = timezone(timedelta(hours=8))
HOLIDAY_CHECK_AFTER = time(15, 0)
EARLIEST = {'op': time(14, 30),       # same as op/main.py READY_AFTER
            'brk': time(15, 0),
            'rev': time(15, 20),
            'opz': time(17, 0)}      # TAIFEX tick file is out about 16:45     # TWSE closing quotes are always out by then
TWSE_DAY_URL = ('https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX'
                '?type=ALLBUT0999&response=json&date={}')   # same page as brk back-fill


def op_done(today):
    path = os.path.join(ROOT, 'data', 'op_history.csv')
    with open(path, encoding='utf-8-sig', newline='') as f:
        rows = list(csv.reader(f))
    last = rows[-1][0] if len(rows) > 1 else ''
    return last == today, f'op_history 最後一天 {last}'


def status_done(page, keys, today):
    path = os.path.join(ROOT, 'docs', page, 'status.json')
    try:
        with open(path, encoding='utf-8') as f:
            st = json.load(f)
    except (OSError, ValueError):
        return False, f'{page}/status.json 讀不到'
    ok = str(st.get('結果', '')).startswith('OK')
    dates = {k: st.get(k) for k in keys}
    done = ok and all(v == today for v in dates.values())
    return done, f'結果 {"OK" if ok else "非OK"}，' + '，'.join(f'{k} {v}' for k, v in dates.items())


def rev_check(today):
    """(done, reason, mode). mode 'turnover' = only the 周轉率 table needs today's data."""
    done, reason = status_done('rev', ('股價資料日', '法人資料日'), today)
    if not done:
        return False, reason, ''
    path = os.path.join(ROOT, 'docs', 'rev', 'status.json')
    with open(path, encoding='utf-8') as f:
        turnover = str(json.load(f).get('周轉率', ''))
    if turnover.startswith('OK') and f'（{today}）' in turnover:
        return True, reason + '，周轉率 今天', ''
    return False, reason + f'，周轉率還不是今天（{turnover[:30]}）', 'turnover'


CHECKS = {
    'op': op_done,
    'rev': rev_check,
    'brk': lambda today: status_done('brk', ('行情資料日',), today),
    'opz': lambda today: status_done('opz', ('資料日',), today),
}


def market_closed(now):
    """True only when TWSE clearly answers 'no data' for today after 15:00.
    Any network problem returns False, so the run goes ahead (never skip by mistake)."""
    if now.time() < HOLIDAY_CHECK_AFTER:
        return False
    url = TWSE_DAY_URL.format(now.strftime('%Y%m%d'))
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=20) as r:
            js = json.loads(r.read().decode('utf-8'))
    except Exception as exc:                      # noqa: BLE001  any failure -> run anyway
        print(f'holiday check skipped: {exc}')
        return False
    return str(js.get('stat', '')).upper() != 'OK'


def main(argv):
    if len(argv) != 2 or argv[1] not in CHECKS:
        print(__doc__)
        return 2
    now = datetime.now(TW)
    today = now.date().isoformat()

    page = argv[1]
    result = CHECKS[page](today)
    done, reason = result[0], result[1]
    mode = result[2] if len(result) > 2 else ''
    if not done and now.time() < EARLIEST[page]:
        done, reason, mode = True, f'{now:%H:%M} 早於 {EARLIEST[page]:%H:%M}，資料還沒公布，交給之後的排程', ''
    if not done and market_closed(now):
        done, reason, mode = True, f'{today} 證交所無交易資料（休市）', ''
    run = 'false' if done else 'true'
    print(f'{page}: run={run}' + (f' mode={mode}' if mode else '') + f'  ({reason})')

    out = os.environ.get('GITHUB_OUTPUT')
    if out:
        with open(out, 'a', encoding='utf-8') as f:
            f.write(f'run={run}\nmode={mode}\n')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
