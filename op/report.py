"""Phone-friendly HTML page: latest verdict first, then signal details, recent days, hit rates."""
from datetime import date
from html import escape

from .signals import isnum

RECENT_DAYS = 20

SIGNALS = [  # (column, label, weight key or None)
    ('R', '金額訊號', '權重_金額'),
    ('W', 'PCR訊號', '權重_PCR'),
    ('X', '變化量訊號', '權重_變化量'),
    ('Z', '外資空單5日', '權重_外資5日'),
    ('AA', 'PCR 5日均線', '權重_PCR均線'),
    ('AB', '價格vs前日區間', '權重_區間'),
]
EXTRA = [
    ('D', 'KD(9)'),
    ('E', '均線 5/10/20'),
    ('Y', '綜合方向(R/W/X)'),
    ('AP', '低區間測試'),
    ('AQ', '高區間測試'),
    ('AJ', '假設1 淨額相對'),
    ('AK', '假設2 成本相對'),
    ('AL', '假設3 PCR相對'),
]
BACKTEST = [('Q', '強化版方向')] + [(c, n) for c, n, _ in SIGNALS] + \
           [('Y', '綜合方向'), ('D', 'KD'), ('E', '均線'), ('AJ', '假設1'), ('AK', '假設2'), ('AL', '假設3')]


def tone(text):
    t = '' if text is None else str(text)
    if '▲' in t:
        return 'up'
    if '▼' in t:
        return 'down'
    return 'flat'


def fmt(v, digits=0):
    if v is None or v == '':
        return '–'
    if isnum(v):
        return f'{v:,.{digits}f}'
    return escape(str(v))


def chip(text):
    return f'<span class="chip {tone(text)}">{fmt(text)}</span>'


def hit_rate(rows, col, since=None):
    """Next-day hit rate of ▲ / ▼ calls (— is not counted)."""
    calls = hits = 0
    for r in rows:
        if since and r['A'] < since:
            continue
        move = r.get('AG')
        t = tone(r.get(col))
        if not isnum(move) or move == 0 or t == 'flat':
            continue
        calls += 1
        hits += (t == 'up') == (move > 0)
    return calls, hits


def render(rows, p, now):
    last = rows[-1]
    since = date.fromisoformat(p['驗證起始日'])
    score_range = sum(p[k] for _, _, k in SIGNALS)

    sig_rows = ''.join(
        f'<tr><td>{escape(label)}<span class="w">×{p[key]}</span></td><td>{chip(last.get(col))}</td></tr>'
        for col, label, key in SIGNALS)
    extra_rows = ''.join(
        f'<tr><td>{escape(label)}</td><td>{chip(last.get(col))}</td></tr>' for col, label in EXTRA)

    recent = ''.join(
        '<tr>'
        f'<td>{r["A"].strftime("%m/%d")}</td>'
        f'<td class="num">{fmt(r["B"])}</td>'
        f'<td class="num {tone(r["C"])}">{fmt(r["AF"])}</td>'
        f'<td>{chip(r["Q"])}</td>'
        f'<td>{chip(r["D"])}</td>'
        f'<td>{chip(r["E"])}</td>'
        f'<td class="num">{fmt(r["F"])}</td>'
        f'<td class="num">{fmt(r["S"], 2)}</td>'
        f'<td class="num">{fmt(r["O"])}～{fmt(r["P"])}</td>'
        f'<td class="num g">{fmt(r["I"])}</td>'
        f'<td class="num">{fmt(r["J"])}</td>'
        f'<td class="num">{fmt(r["K"], 1)}</td>'
        f'<td class="num g">{fmt(r["L"])}</td>'
        f'<td class="num">{fmt(r["M"])}</td>'
        f'<td class="num">{fmt(r["N"], 1)}</td>'
        '</tr>'
        for r in reversed(rows[-RECENT_DAYS:]))

    bt = ''
    for col, name in BACKTEST:
        n_all, h_all = hit_rate(rows, col)
        n_new, h_new = hit_rate(rows, col, since)
        pa = f'{h_all / n_all:.0%}' if n_all else '–'
        pn = f'{h_new / n_new:.0%}' if n_new else '–'
        bt += f'<tr><td>{escape(name)}</td><td class="num">{pa}</td><td class="num">{n_all}</td>' \
              f'<td class="num">{pn}</td><td class="num">{n_new}</td></tr>'

    return f'''<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>台指期籌碼多空 {last["A"].isoformat()}</title>
<style>
  :root {{ --up:#c62828; --upbg:#fdecea; --down:#2e7d32; --downbg:#e8f5e9; --flat:#616161; --flatbg:#f1f1f1;
          --line:#e3e3e3; --ink:#1d1d1f; --muted:#6b6b6b; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:-apple-system,"PingFang TC","Microsoft JhengHei","Noto Sans TC",sans-serif;
         color:var(--ink); background:#fafafa; line-height:1.45; }}
  main {{ max-width:760px; margin:0 auto; padding:16px 14px 40px; }}
  h1 {{ font-size:18px; margin:0 0 2px; }}
  h2 {{ font-size:15px; margin:26px 0 8px; }}
  .muted {{ color:var(--muted); font-size:12px; }}
  .hero {{ background:#fff; border:1px solid var(--line); border-radius:12px; padding:16px; margin-top:12px; }}
  .hero .verdict {{ font-size:26px; font-weight:700; }}
  .hero .price {{ font-size:15px; margin-top:4px; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:8px; margin-top:12px; }}
  .kv {{ background:#fff; border:1px solid var(--line); border-radius:10px; padding:10px 12px; }}
  .kv b {{ display:block; font-size:16px; font-variant-numeric:tabular-nums; }}
  .kv span {{ font-size:12px; color:var(--muted); }}
  table {{ width:100%; border-collapse:collapse; background:#fff; border:1px solid var(--line);
          border-radius:10px; overflow:hidden; font-size:13px; }}
  th, td {{ padding:7px 8px; border-bottom:1px solid var(--line); text-align:left; vertical-align:middle; }}
  th {{ background:#f5f5f5; font-weight:600; font-size:12px; color:var(--muted); }}
  tr:last-child td {{ border-bottom:none; }}
  .num {{ text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }}
  .scroll {{ overflow-x:auto; -webkit-overflow-scrolling:touch; }}
  .scroll table {{ min-width:640px; }}
  .scroll table.recent {{ min-width:1180px; overflow:visible; border-collapse:separate; border-spacing:0; }}
  table.recent td:first-child, table.recent tr:first-child th:first-child {{ position:sticky; left:0; background:#fff; z-index:1; }}
  table.recent tr:first-child th:first-child {{ background:#f5f5f5; }}
  table.recent th.grp {{ text-align:center; border-bottom:1px solid var(--line); }}
  table.recent .g {{ border-left:1px solid var(--line); }}
  .chip {{ display:inline-block; padding:2px 7px; border-radius:6px; font-size:12px; white-space:nowrap; }}
  .chip.up, .verdict.up {{ color:var(--up); }} .chip.up {{ background:var(--upbg); }}
  .chip.down, .verdict.down {{ color:var(--down); }} .chip.down {{ background:var(--downbg); }}
  .chip.flat {{ color:var(--flat); background:var(--flatbg); }}
  td.up {{ color:var(--up); }} td.down {{ color:var(--down); }}
  .w {{ color:var(--muted); font-size:11px; margin-left:4px; }}
  .note {{ font-size:12px; color:var(--muted); margin-top:6px; }}
  a {{ color:#1565c0; }}
</style>
</head>
<body>
<main>
  <nav style="font-size:13px;margin-bottom:6px"><a href="rev/">月營收選股 →</a>　<a href="brk/">電子股突破 →</a>　<a href="scr/">技術篩選 →</a>　<a href="tri/">三角收斂 →</a>　<a href="opz/">結算區間 →</a></nav>
  <h1>台指期籌碼多空判斷</h1>
  <div class="muted">資料日 {last["A"].isoformat()}　·　頁面更新 {now.strftime("%Y-%m-%d %H:%M")}（台灣時間）</div>

  <section class="hero">
    <div class="muted">強化版方向（綜合評分，範圍 ±{score_range}，門檻 ±{p["方向門檻"]}）</div>
    <div class="verdict {tone(last["Q"])}">{fmt(last["Q"])}</div>
    <div class="price">台指期近月 <b>{fmt(last["B"])}</b>
      <span class="{tone(last["C"])}" style="color:var(--{tone(last["C"])})">{fmt(last["C"])}</span></div>
  </section>

  <div class="grid">
    <div class="kv"><span>外資期貨淨部位</span><b>{fmt(last["F"])}</b></div>
    <div class="kv"><span>PCR（賣權÷買權淨口數）</span><b>{fmt(last["S"], 2)}</b></div>
    <div class="kv"><span>買權成本 / 賣權成本</span><b>{fmt(last["K"], 1)} / {fmt(last["N"], 1)}</b></div>
    <div class="kv"><span>區間 低～高</span><b>{fmt(last["O"])}～{fmt(last["P"])}</b></div>
    <div class="kv"><span>K / D</span><b>{fmt(last["AR"], 1)} / {fmt(last["AS"], 1)}</b></div>
    <div class="kv"><span>MA5 / MA10 / MA20</span><b>{fmt(last["AT"])} / {fmt(last["AU"])} / {fmt(last["AV"])}</b></div>
  </div>

  <h2>計分訊號（×權重）</h2>
  <table>{sig_rows}</table>

  <h2>其他判斷（不計分）</h2>
  <table>{extra_rows}</table>

  <h2>近 {RECENT_DAYS} 個交易日</h2>
  <div class="scroll"><table class="recent">
    <tr><th rowspan="2">日期</th><th rowspan="2" class="num">收盤</th><th rowspan="2" class="num">漲跌</th>
        <th rowspan="2">強化版方向</th><th rowspan="2">KD</th><th rowspan="2">均線</th>
        <th rowspan="2" class="num">外資淨部位</th><th rowspan="2" class="num">PCR</th>
        <th rowspan="2" class="num">區間 低～高</th>
        <th colspan="3" class="grp g">外資買權</th><th colspan="3" class="grp g">外資賣權</th></tr>
    <tr><th class="num g">口數</th><th class="num">金額</th><th class="num">成本</th>
        <th class="num g">口數</th><th class="num">金額</th><th class="num">成本</th></tr>
    {recent}
  </table></div>
  <div class="note">買權／賣權為外資臺指選擇權未平倉淨口數與淨金額（千元）；成本 = 金額 × 20 ÷ 口數（點）。區間：低 = 收盤 − 買權成本，高 = 收盤 + 賣權成本。表格可左右滑動。</div>

  <h2>隔日命中率</h2>
  <table>
    <tr><th>訊號</th><th class="num">全部</th><th class="num">次數</th>
        <th class="num">{since.strftime("%m/%d")} 起</th><th class="num">次數</th></tr>
    {bt}
  </table>
  <div class="note">只計 ▲／▼ 的日子；隔日漲跌為 0 不計。樣本少於約 30 次時，命中率跟丟銅板分不出來。歷史統計不代表未來，也不是投資建議。</div>

  <h2>下載</h2>
  <div class="note"><a href="op_signals.csv">op_signals.csv</a>（全部欄位，可用 Excel 開啟）</div>
</main>
</body>
</html>
'''
