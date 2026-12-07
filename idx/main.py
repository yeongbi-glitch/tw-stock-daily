"""Keep data/index_history.csv up to date: 加權指數 (TAIEX) and 台指期全日盤 (TX) daily bars.

  python -m idx.main          # first run back-fills 保留交易日 days (one request per month and source);
                              # later runs refresh the current month (and the previous one early in a month)

data/index_history.csv  日期,代號,開,高,低,收,量   (代號 TAIEX / TX; TAIEX has no volume)
A failed source is logged and skipped; the file keeps what it had, so the pages never lose data.
"""
import csv
import os
import sys
from datetime import date, datetime, timedelta, timezone

from rev.net import log

from . import fetch

ROOT = os.path.join(os.path.dirname(__file__), '..')
PATH = os.path.join(ROOT, 'data', 'index_history.csv')
TW = timezone(timedelta(hours=8))
KEEP_DAYS = 300                   # trading days kept per code (the triangle scan needs ~260)
BACKFILL_MONTHS = 14
REFRESH_PREVIOUS_UNTIL_DAY = 7    # early in a month, also refresh last month (late corrections)
CODES = {'TAIEX': '加權指數', 'TX': '台指期（全日盤）'}


def load(path=None):
    """{code: {date: (o, h, l, c, v)}}"""
    path = path or PATH
    out = {code: {} for code in CODES}
    if not os.path.exists(path):
        return out
    with open(path, encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            out.setdefault(r['代號'], {})[date.fromisoformat(r['日期'])] = (
                float(r['開']), float(r['高']), float(r['低']), float(r['收']), int(float(r['量'] or 0)))
    return out


def save(hist, path=None):
    path = path or PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['日期', '代號', '開', '高', '低', '收', '量'])
        for code in sorted(hist):
            for d in sorted(hist[code])[-KEEP_DAYS:]:
                o, h, lo, c, v = hist[code][d]
                w.writerow([d.isoformat(), code, f'{o:g}', f'{h:g}', f'{lo:g}', f'{c:g}', v])


def month_starts(today, count):
    """First days of the last `count` months, oldest first, ending with today's month."""
    out, y, m = [], today.year, today.month
    for _ in range(count):
        out.append(date(y, m, 1))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return list(reversed(out))


def month_end(first):
    nxt = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
    return nxt - timedelta(days=1)


def months_to_fetch(bars, today):
    if len(bars) < KEEP_DAYS * 0.8:
        return month_starts(today, BACKFILL_MONTHS)
    return month_starts(today, 2 if today.day <= REFRESH_PREVIOUS_UNTIL_DAY else 1)


def series(code, path=None):
    """Ascending [(date, o, h, l, c, v)] of one code (the shape of brk History.series)."""
    bars = load(path).get(code, {})
    return [(d, *bars[d]) for d in sorted(bars)]


def update(today=None):
    today = today or datetime.now(TW).date()
    hist = load()
    notes = []
    for code, fetch_month in (('TAIEX', lambda m: fetch.fetch_taiex_month(m)),
                              ('TX', lambda m: fetch.fetch_tx_month(m, min(month_end(m), today)))):
        got = 0
        for first in months_to_fetch(hist[code], today):
            try:
                bars = fetch_month(first)
            except fetch.FetchError as e:
                notes.append(f'{code} {first:%Y-%m} 失敗：{e}')
                continue
            hist[code].update(bars)
            got += len(bars)
        last = max(hist[code]) if hist[code] else None
        print(f'{code}: {got} bars fetched, latest {last}')
    save(hist)
    for n in notes:
        log('WARN', f'指數／期貨：{n}')
    return 0


def main(argv):
    return update()


if __name__ == '__main__':
    sys.exit(main(sys.argv))
