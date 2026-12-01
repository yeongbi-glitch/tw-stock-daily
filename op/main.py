"""Entry point.

  python -m op.main update                 # download missing days, rebuild outputs
  python -m op.main verify 2026-11-17 2026-11-30
                                           # re-download days already in the history and
                                           # compare every raw value (parser check)
  python -m op.main build                  # rebuild outputs only (after editing config.json)
"""
import csv
import json
import os
import sys
from datetime import date, datetime, time, timedelta, timezone

from . import history, report, signals, taifex

ROOT = os.path.join(os.path.dirname(__file__), '..')
DOCS = os.path.join(ROOT, 'docs')
CONFIG = os.path.join(os.path.dirname(__file__), 'config.json')
TW = timezone(timedelta(hours=8))
READY_AFTER = time(14, 30)      # same cut-off as the VBA button


def load_config():
    with open(CONFIG, encoding='utf-8') as f:
        return json.load(f)


def last_wanted_day():
    now = datetime.now(TW)
    return now.date() if now.time() >= READY_AFTER else now.date() - timedelta(days=1)


def update():
    rows = history.load()
    start = rows[-1]['日期'] + timedelta(days=1)
    end = last_wanted_day()
    added = 0
    day = start
    while day <= end:
        if day.weekday() < 5:
            print(f'{day}: downloading')
            status, row = taifex.download_day(day)
            if status == taifex.OK:
                rows.append(row)
                added += 1
                print(f'{day}: OK  close={row["成交價"]}  foreign={row["外資淨部位"]}')
            elif status == taifex.NO_TRADING:
                print(f'{day}: no trading')
            else:
                print(f'{day}: data not complete yet, will retry on the next run')
                break
        day += timedelta(days=1)
    if added:
        history.save(rows)
    print(f'added {added} day(s)')
    build()


def build():
    p = load_config()
    raw = history.load()
    rows = signals.compute(raw, p)
    os.makedirs(DOCS, exist_ok=True)

    with open(os.path.join(DOCS, 'op_signals.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow([signals.HEADERS[c] for c in signals.HEADERS])
        for r in rows:
            out = []
            for c in signals.HEADERS:
                v = r.get(c)
                if isinstance(v, date):
                    v = v.isoformat()
                elif isinstance(v, float):
                    v = round(v, 4)
                out.append('' if v is None else v)
            w.writerow(out)

    html = report.render(rows, p, datetime.now(TW))
    with open(os.path.join(DOCS, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(html)
    print(f'built docs/ with {len(rows)} rows, latest {rows[-1]["A"]}')


def verify(start, end):
    """Re-download days that are already in the history and compare each raw value."""
    rows = {r['日期']: r for r in history.load()}
    lines = []
    checked = mism = 0
    for d in sorted(k for k in rows if start <= k <= end):
        status, got = taifex.download_day(d)
        if status != taifex.OK:
            lines.append(f'{d}  {status}')
            mism += 1
            continue
        diffs = []
        for k in signals.RAW_FIELDS[1:]:
            want, have = rows[d][k], got.get(k)
            if k == '漲跌':
                same = str(want).strip() == str(have).strip()
            elif want is None:
                same = True          # history has no value (e.g. no high / low before 10/08)
            else:
                same = have is not None and abs(float(want) - float(have)) < 1e-6
            if not same:
                diffs.append(f'{k}: excel={want} web={have}')
        checked += 1
        mism += bool(diffs)
        lines.append(f'{d}  {"MATCH" if not diffs else "DIFF  " + "; ".join(diffs)}')
    lines.append(f'checked {checked} day(s), {mism} with differences')
    text = '\n'.join(lines)
    print(text)
    os.makedirs(DOCS, exist_ok=True)
    with open(os.path.join(DOCS, 'verify_report.txt'), 'w', encoding='utf-8') as f:
        f.write(text + '\n')


def main(argv):
    cmd = argv[1] if len(argv) > 1 else 'update'
    if cmd == 'update':
        update()
    elif cmd == 'build':
        build()
    elif cmd == 'verify':
        start = date.fromisoformat(argv[2]) if len(argv) > 2 else date.today() - timedelta(days=14)
        end = date.fromisoformat(argv[3]) if len(argv) > 3 else date.today()
        verify(start, end)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
