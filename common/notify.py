"""Daily push to the phone through ntfy (https://ntfy.sh).

Message 1  台指期（強化方向、外資期貨淨部位、高低區間、K/D、MA5/10/20、支撐）
           → 電子股突破（今天的訊號）→ 追蹤中 → 技術篩選
Message 2  型態偵測：三角收斂（今天突破的）→ 頭肩底（今天突破、今天確認右肩的）
Message 3+ 月營收選股：全部自選股（太長時自動拆成幾則）

  python -m common.notify          # daily: send once all pages have today's data (or after 最晚推播時間)
  python -m common.notify test     # a short test message
  python -m common.notify preview  # print the messages, send nothing
  python -m common.notify preview-send   # send the messages now without logging them

Phone: install the ntfy app, tap +, subscribe to the topic in common/notify.json (server ntfy.sh).
Anyone who knows the topic name can read the messages, so keep it hard to guess.

When: .github/workflows/notify.yml runs after each of op-daily, brk-daily and rev-daily finishes.
The messages go out once all three pages have today's data (tools/check_today.py rules). After
最晚推播時間 they go out anyway (rev-daily's last retry at 16:31 always triggers a run), with a note
on the pages that are not up to date. Nothing is sent on a day without trading. A data day is sent
only once (data/notify_sent.json). A failed send never fails the workflow; the next run retries.
"""
import csv
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, time, timedelta, timezone

from brk import main as brk_main
from scr import main as scr_main
from scr.rules import BREAKOUT
from tools import check_today

ROOT = os.path.join(os.path.dirname(__file__), '..')
CONFIG = os.path.join(os.path.dirname(__file__), 'notify.json')
SENT_LOG = os.path.join(ROOT, 'data', 'notify_sent.json')
OP_SIGNALS = os.path.join(ROOT, 'docs', 'op_signals.csv')
REV_STOCKS = os.path.join(ROOT, 'docs', 'rev', 'stocks.json')
REV_STATUS = os.path.join(ROOT, 'docs', 'rev', 'status.json')
TRI_DATA = os.path.join(ROOT, 'docs', 'tri', 'data.json')
HS_DATA = os.path.join(ROOT, 'docs', 'tri', 'hs.json')
MAX_BYTES = 3800                 # ntfy limit is 4096 bytes per message
TIMEOUT_S = 20
SUPPORT_LOW_DAYS = 20
TW = timezone(timedelta(hours=8))


def load_config():
    with open(CONFIG, encoding='utf-8') as f:
        return json.load(f)


def isnum(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def to_float(v):
    try:
        return float(str(v).replace(',', '').strip())
    except (TypeError, ValueError):
        return None


def fmt(v, d=2):
    return '–' if not isnum(v) else f'{v:,.{d}f}'


def pct(v):
    return '' if not isnum(v) else f'{v:+.1f}%'


def short_day(iso):
    return iso[5:].replace('-', '/') if iso else '–'


def read_json(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


# ------------------------------------------------------------------ 台指期
def op_rows():
    if not os.path.exists(OP_SIGNALS):
        return []
    with open(OP_SIGNALS, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def op_support(rows):
    """(price, label): the highest level below the latest close among 低區間, 高區間, MA5/10/20
    and the lowest low of the previous 20 days (today excluded). (None, '') when none is below."""
    last = rows[-1]
    close = to_float(last.get('成交價'))
    if close is None:
        return None, ''
    candidates = []
    for key in ('低區間', '高區間', 'MA5', 'MA10', 'MA20'):
        v = to_float(last.get(key))
        if v is not None:
            candidates.append((v, key))
    lows = [to_float(r.get('最低')) for r in rows[-SUPPORT_LOW_DAYS - 1:-1]]
    lows = [v for v in lows if v is not None]
    if lows:
        candidates.append((min(lows), f'前{len(lows)}日低'))
    below = [c for c in candidates if c[0] < close]
    if not below:
        return None, ''
    return max(below, key=lambda c: c[0])


def op_section(rows):
    """(lines, 強化方向)."""
    if not rows:
        return ['【台指期】尚無資料'], ''
    r = rows[-1]
    ma = [to_float(r.get(x)) for x in ('MA5', 'MA10', 'MA20')]
    support, label = op_support(rows)
    lines = [
        f'【台指期 {short_day(r.get("日期"))}】{fmt(to_float(r.get("成交價")), 0)} {str(r.get("漲跌") or "").strip()}',
        f'強化方向：{r.get("強化版方向") or "–"}',
        f'外資期貨淨部位：{fmt(to_float(r.get("外資淨部位")), 0)}',
        f'高低區間：{fmt(to_float(r.get("低區間")), 0)}～{fmt(to_float(r.get("高區間")), 0)}',
        f'K/D：{fmt(to_float(r.get("K值")), 1)} / {fmt(to_float(r.get("D值")), 1)}',
        f'MA5/10/20：{" / ".join(fmt(v, 0) for v in ma)}',
        f'支撐：{fmt(support, 0)}（{label}）' if support is not None else '支撐：–（下方沒有參考價位）',
    ]
    return lines, str(r.get('強化版方向') or '')


# ------------------------------------------------------------------ 突破
def stock_line(r):
    """代號 名稱 收盤｜停損 x(-y%)｜壓力 x(+y%)｜風報 z"""
    stop = r.get('停損')
    if stop is None:
        stop = r.get('突破價')                       # breakout page: the stop is the breakout level
    rr = r.get('報酬風險比')
    return (f'{r["代號"]} {r.get("名稱") or ""} {fmt(r.get("收盤"))}'
            f'｜停損 {fmt(stop)}({pct(r.get("停損%"))})'
            f'｜壓力 {fmt(r.get("壓力"))}({pct(r.get("壓力%"))})'
            + (f'｜風報 {rr:.1f}' if isnum(rr) else ''))


def track_line(r):
    """日期 代號 名稱 Dk 漲跌% 站穩/跌破"""
    k = r.get('追蹤天數') or 0
    head = f'{short_day(r["日期"])} {r["代號"]} {r.get("名稱") or ""}'
    if not k:
        return f'{head} 待追蹤'
    return f'{head} D{k} {pct(r.get(f"D{k}%"))} {r.get(f"D{k}") or ""}'.rstrip()


def brk_section(cfg, day):
    """(lines, number of breakouts on day)."""
    rows = brk_main.load_signals()
    n = int(brk_main.load_config()['追蹤天數'])
    today = [r for r in rows if r['日期'] == day]
    active = [r for r in rows if r['日期'] != day and (r.get('追蹤天數') or 0) < n]
    n_max = int(cfg['每段最多檔數'])
    lines = [f'【電子股突破】{len(today)} 檔']
    lines += [stock_line(r) for r in today[:n_max]] or ['（無）']
    if len(today) > n_max:
        lines.append(f'…另 {len(today) - n_max} 檔')
    lines.append('')
    lines.append(f'【突破追蹤中】{len(active)} 檔')
    lines += [track_line(r) for r in active[:n_max]] or ['（無）']
    if len(active) > n_max:
        lines.append(f'…另 {len(active) - n_max} 檔')
    return lines, len(today)


def scr_section(cfg, day):
    rows = [r for r in scr_main.load_signals() if r['日期'] == day]
    bo = sum(1 for r in rows if r['型態'] == BREAKOUT)
    n_max = int(cfg['每段最多檔數'])
    lines = [f'【技術篩選】突破型 {bo}・回測型 {len(rows) - bo}']
    lines += [f'{r["型態"][:2]} ' + stock_line(r) for r in rows[:n_max]] or ['（無）']
    if len(rows) > n_max:
        lines.append(f'…另 {len(rows) - n_max} 檔')
    return lines


def tri_section(cfg, day):
    """Today's 收斂三角 breakouts (target, invalidation), then how many are still forming."""
    results = read_json(TRI_DATA, {}).get('results', [])
    today = [r for r in results if r.get('突破日') == day]
    forming = sum(1 for r in results if r.get('狀態') == 'forming')
    n_max = int(cfg['每段最多檔數'])
    lines = [f'【三角收斂】今天突破 {len(today)}・收斂中 {forming}']
    for r in today[:n_max]:
        arrow = '↑' if r.get('目標方向') == 'up' else '↓'
        lines.append(f'{r["週期名稱"][:1]} {r["代號"]} {r.get("名稱") or ""} {r["類型名稱"][:2]}{arrow} {fmt(r.get("目前價"))}'
                     f'｜保守目標 {fmt(r.get("保守目標"))}｜失效 {fmt(r.get("失效價"))}')
    if not today:
        lines.append('（今天沒有新突破）')
    elif len(today) > n_max:
        lines.append(f'…另 {len(today) - n_max} 檔')
    return lines


def hs_section(cfg, day):
    """頭肩底: today's breakouts and right shoulders confirmed today, then the counts per status."""
    results = read_json(HS_DATA, {}).get('results', [])
    broke = [r for r in results if r.get('狀態') == 'confirmed' and r.get('突破日') == day]
    confirmed = [r for r in results if r.get('狀態') == 'watchlist' and r.get('右肩確認日') == day]
    count = {k: sum(1 for r in results if r.get('狀態') == k) for k in ('forming', 'watchlist', 'confirmed')}
    n_max = int(cfg['每段最多檔數'])
    lines = [f'【頭肩底】今天突破 {len(broke)}・今天確認右肩 {len(confirmed)}'
             f'（形成中 {count["forming"]}・已確認 {count["watchlist"]}・已突破 {count["confirmed"]}）']
    for label, rows in (('突破', broke), ('右肩', confirmed)):
        for r in rows[:n_max]:
            lines.append(f'{label} {r["週期名稱"][:1]} {r["代號"]} {r.get("名稱") or ""} 頸線{r.get("頸線趨勢名稱") or ""} '
                         f'{fmt(r.get("目前價"))}｜TP1 {fmt(r.get("TP1"))}｜失效 {fmt(r.get("失效價"))}')
        if len(rows) > n_max:
            lines.append(f'…另 {len(rows) - n_max} 檔')
    if not broke and not confirmed:
        lines.append('（今天沒有新突破或新確認的右肩）')
    return lines


# ------------------------------------------------------------------ 月營收選股
PASS_MARKS = ('☑', '☐')


def rev_order(rows):
    """Passed stocks by 排名 first, then the others by 綜合評分 (high to low)."""
    def key(r):
        passed = r.get('是否通過') == PASS_MARKS[0]
        rank = r['排名'] if isnum(r.get('排名')) else 9999
        score = r['綜合評分'] if isnum(r.get('綜合評分')) else -9999
        return (0 if passed else 1, rank if passed else 0, -score)
    return sorted(rows, key=key)


def rev_line(i, r):
    """序號. 代號 名稱 股價 ☑評分 類型｜損 x 壓 y"""
    mark = r.get('是否通過') if r.get('是否通過') in PASS_MARKS else ''
    text = (f'{i}. {r.get("股號")} {r.get("公司名稱") or ""} {fmt(r.get("股價"), 1)} '
            f'{mark}{fmt(r.get("綜合評分"), 1)} {r.get("類型") or ""}').rstrip()
    if isnum(r.get('停損')) or isnum(r.get('壓力')):
        text += f'｜損 {fmt(r.get("停損"), 1)} 壓 {fmt(r.get("壓力"), 1)}'
    return text


def rev_messages(day):
    """[(title, body)] for the whole watch list, split so each body fits MAX_BYTES."""
    rows = read_json(REV_STOCKS, [])
    if not rows:
        return []
    rows = rev_order(rows)
    price_day = str(read_json(REV_STATUS, {}).get('股價資料日') or '')
    passed = sum(1 for r in rows if r.get('是否通過') == PASS_MARKS[0])
    note = '' if price_day == day else f'（股價資料日 {price_day or "–"}，今天的還沒更新）'
    head = '☑ 通過／☐ 未通過，數字是綜合評分；通過的依排名，其餘依評分'
    chunks, cur = [], []
    for ln in (rev_line(i, r) for i, r in enumerate(rows, 1)):
        trial = '\n'.join([note, head] + cur + [ln])
        if cur and len(trial.encode('utf-8')) > MAX_BYTES:
            chunks.append(cur)
            cur = [ln]
        else:
            cur.append(ln)
    if cur:
        chunks.append(cur)
    out = []
    for i, chunk in enumerate(chunks, 1):
        part = f'（{i}/{len(chunks)}）' if len(chunks) > 1 else ''
        title = f'月營收選股 {short_day(day)}：通過 {passed}／{len(rows)}{part}'
        out.append((title, '\n'.join(([note] if note else []) + ([head] if i == 1 else []) + chunk)))
    return out


# ------------------------------------------------------------------ assemble
def pages_done(today):
    """{page: done} with the same rules as the retries (tools/check_today.py)."""
    out = {}
    for page, check in check_today.CHECKS.items():
        try:
            out[page] = bool(check(today)[0])
        except (OSError, ValueError, IndexError, KeyError):
            out[page] = False
    return out


def data_day():
    """The newest trading day the pages have: brk 行情資料日 or the last 台指期 row."""
    day = str(brk_main.load_json('status.json', {}).get('行情資料日') or '')
    rows = op_rows()
    if rows and str(rows[-1].get('日期', '')) > day:
        day = rows[-1]['日期']
    return day


def build_messages(cfg, done=None):
    """(data day, [(title, body, tags)]) in sending order."""
    day = data_day()
    op_lines, direction = op_section(op_rows())
    brk_lines, n_brk = brk_section(cfg, day)
    lines = op_lines + [''] + brk_lines
    if cfg.get('推播技術篩選'):
        lines += [''] + scr_section(cfg, day)
    missing = [name for page, name in (('op', '台指期'), ('brk', '突破'), ('rev', '月營收'))
               if done is not None and not done.get(page, True)]
    if missing:
        lines = [f'（{"、".join(missing)} 今天的資料還不完整）'] + lines
    lines += ['', '只是技術面與籌碼面整理，不是投資建議。']
    body = '\n'.join(lines)
    while len(body.encode('utf-8')) > MAX_BYTES:
        body = body[:-50]
    title = f'台股盤後 {short_day(day)}｜{direction or "台指期"}｜突破 {n_brk}'
    messages = [(title, body, ['chart_with_upwards_trend'])]
    # message 2: chart patterns (三角收斂, 頭肩底), so message 1 never gets cut
    pattern = []
    if cfg.get('推播三角收斂', True):
        pattern += tri_section(cfg, day) + ['']
    if cfg.get('推播頭肩底', True):
        pattern += hs_section(cfg, day) + ['']
    if pattern:
        body2 = '\n'.join(pattern + ['型態偵測工具，不是投資建議。'])
        while len(body2.encode('utf-8')) > MAX_BYTES:
            body2 = body2[:-50]
        messages.append((f'型態偵測 {short_day(day)}', body2, ['triangular_ruler']))
    messages += [(t, b, ['memo']) for t, b in rev_messages(day)]
    return day, messages


# Buttons per message (ntfy shows at most 3), chosen by the message's first tag.
BUTTONS = {
    'chart_with_upwards_trend': [('突破', 'brk/'), ('技術篩選', 'scr/'), ('結算區間', 'opz/')],
    'triangular_ruler': [('三角收斂', 'tri/'), ('技術篩選', 'scr/'), ('結算區間', 'opz/')],
    'memo': [('月營收', 'rev/'), ('突破', 'brk/'), ('結算區間', 'opz/')],
    'dart': [('結算區間', 'opz/'), ('台指期', ''), ('技術篩選', 'scr/')],     # opz-daily 的區間移動提醒
}
DEFAULT_BUTTONS = BUTTONS['chart_with_upwards_trend']


def buttons_for(tags):
    """[(label, page path)] for a message; at most 3 (ntfy limit)."""
    return BUTTONS.get(tags[0] if tags else '', DEFAULT_BUTTONS)[:3]


def send(cfg, title, body, tags):
    """POST one message as JSON (UTF-8 safe). Returns True on HTTP 200."""
    topic = str(cfg.get('ntfy主題') or '').strip()
    if not topic:
        print('notify: ntfy主題 is empty, nothing sent')
        return False
    base = str(cfg.get('ntfy伺服器') or 'https://ntfy.sh').rstrip('/')
    page = cfg['網頁']
    payload = {'topic': topic, 'title': title, 'message': body, 'tags': tags,
               'priority': int(cfg.get('優先度', 3)), 'click': page,
               # ntfy allows 3 buttons; tapping the notification itself opens the 台指期 page
               'actions': [{'action': 'view', 'label': label, 'url': page + path}
                           for label, path in buttons_for(tags)]}
    req = urllib.request.Request(base, data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
                                 headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            ok = resp.status == 200
    except (urllib.error.URLError, OSError) as e:
        print(f'notify: send failed: {e}')
        return False
    print(f'notify: sent「{title}」' if ok else 'notify: unexpected response')
    return ok


def send_all(cfg, messages):
    """Send every message (in order); True only if all went through."""
    results = [send(cfg, t, b, tags) for t, b, tags in messages]
    return all(results)


def already_sent(day):
    return read_json(SENT_LOG, {}).get('上次推播資料日') == day


def mark_sent(day):
    os.makedirs(os.path.dirname(SENT_LOG), exist_ok=True)
    with open(SENT_LOG, 'w', encoding='utf-8') as f:
        json.dump({'上次推播資料日': day}, f, ensure_ascii=False, indent=1)


def past_deadline(cfg, now):
    hh, mm = (int(x) for x in str(cfg['最晚推播時間']).split(':'))
    return now.time() >= time(hh, mm)


def daily(cfg, now=None):
    """Send today's messages once. Returns a short reason (for the log and tests)."""
    now = now or datetime.now(TW)
    today = now.date().isoformat()
    if not cfg.get('啟用', True):
        return 'disabled'
    day = data_day()
    if day != today:
        return f'no data for {today} yet (latest {day or "–"})'
    if already_sent(day):
        return f'already sent for {day}'
    done = pages_done(today)
    if not all(done.values()) and not past_deadline(cfg, now):
        return f'waiting for pages: {done}'
    _, messages = build_messages(cfg, done)
    if send_all(cfg, messages):
        mark_sent(day)
        return f'sent {len(messages)} message(s)'
    return 'send failed, the next run retries'


def main(argv):
    cmd = argv[1] if len(argv) > 1 else 'daily'
    cfg = load_config()
    if cmd in ('test', 'test-send'):
        send(cfg, '台股盤後推播測試', '收到這則就設定成功了。每個交易日收盤後會推送當天的整理。', ['white_check_mark'])
        return 0
    if cmd in ('preview', 'preview-send'):
        _, messages = build_messages(cfg, pages_done(datetime.now(TW).date().isoformat()))
        if cmd == 'preview-send':
            send_all(cfg, messages)
        else:
            for t, b, _ in messages:
                print(f'=== {t}  ({len(b.encode("utf-8"))} bytes)\n{b}\n')
        return 0
    if cmd == 'daily':
        print('notify:', daily(cfg))
        return 0                              # never fail the workflow because of a push
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
