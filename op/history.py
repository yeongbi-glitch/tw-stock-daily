"""Read / write data/op_history.csv (raw downloaded values only; signals are recomputed)."""
import csv
import os
from datetime import date

from .signals import RAW_FIELDS

HISTORY = os.path.join(os.path.dirname(__file__), '..', 'data', 'op_history.csv')


def _num(text):
    text = text.strip()
    if text == '':
        return None
    v = float(text)
    return int(v) if v.is_integer() else v


def load(path=HISTORY):
    rows = []
    with open(path, encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            row = {}
            for k in RAW_FIELDS:
                v = r.get(k, '')
                if k == '日期':
                    row[k] = date.fromisoformat(v)
                elif k == '漲跌':
                    row[k] = v
                else:
                    row[k] = _num(v)
            rows.append(row)
    rows.sort(key=lambda x: x['日期'])
    return rows


def save(rows, path=HISTORY):
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=RAW_FIELDS)
        w.writeheader()
        for r in rows:
            out = dict(r)
            out['日期'] = r['日期'].isoformat()
            w.writerow({k: ('' if out[k] is None else out[k]) for k in RAW_FIELDS})
