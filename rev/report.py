"""Phone page for the revenue screen: 選股表 cards, ETF配息 tables, 周轉率 table."""
from html import escape

from common.levels import param

from .screen import PASS, isnum

WANTGOO = 'https://www.wantgoo.com/stock/'


def link(code):
    code = str(code)
    url = f'{WANTGOO}etf/{code}/technical-chart' if code.startswith('00') else f'{WANTGOO}{code}/technical-chart'
    return f'<a href="{url}" target="_blank" rel="noopener">{escape(code)}</a>'


def num(v, d=0):
    return '–' if not isnum(v) else f'{v:,.{d}f}'


def pct(v, d=1):
    return '–' if not isnum(v) else f'{v * 100:.{d}f}%'


def signed(v, d=0):
    if not isnum(v):
        return '–'
    cls = 'up' if v > 0 else ('down' if v < 0 else '')
    return f'<span class="{cls}">{v:+,.{d}f}</span>' if v else f'{v:,.{d}f}'


def cls_of(r):
    if r.get('是否通過') == PASS:
        return 'pass'
    if r.get('類型') == '績優':
        return 'good'
    return ''


def level_text(price, label, dist):
    """e.g. 512.0（MA60 −4.8%）; '–' when there is no value."""
    if not isnum(price):
        return escape(label) if label else '–'
    extra = ' '.join(x for x in (escape(label or ''), f'{dist:+.1f}%' if isnum(dist) else '') if x)
    return f'{price:,.2f}（{extra}）' if extra else f'{price:,.2f}'


def ratio_text(v):
    if not isnum(v):
        return '–'
    cls = 'up' if v >= 2 else ('weak' if v < 1 else '')
    return f'<span class="{cls}">{v:.2f}</span>'


def stock_card(r):
    stop_txt = level_text(r.get('停損'), r.get('停損說明'), r.get('停損%'))
    pressure_txt = level_text(r.get('壓力'), r.get('壓力說明'), r.get('壓力%'))
    kv = [
        ('股價', num(r['股價'], 2)), ('PE', num(r['PE'], 2)), ('殖利率', pct(r['殖利率'], 2)),
        ('ROE', pct(r['ROE'])), ('近四季EPS', num(r['近四季EPS'], 2)), ('去年同期EPS', num(r['去年同期EPS'], 2)),
        ('當月營收(千)', num(r['當月營收'])), ('月增率', pct(r['月增率'])), ('年增率', pct(r['年增率'])),
        ('累計年增率', pct(r['累計年增率'])), ('近3月營收(千)', num(r['近3月營收'])),
        ('近3月年增率', pct(r['近3月年增率'])), ('外資20日(張)', signed(r['外資20日買超'])),
        ('投信20日(張)', signed(r['投信20日買超'])), ('MA20', num(r['MA20'], 1)), ('MA60', num(r['MA60'], 1)),
        ('MA240', num(r['MA240'], 1)), ('停損建議', stop_txt), ('壓力建議', pressure_txt),
        ('報酬風險比', ratio_text(r.get('報酬風險比'))), ('近四季FCF(千)', num(r['近四季FCF'])), ('五段ROE(%)', escape(str(r['五段ROE'] or '–'))),
        ('資料段數', num(r['資料段數'])), ('最低ROE', pct(r['最低ROE'])), ('ROE高峰比', num(r['ROE高峰比'], 2)),
        ('現金轉換率', num(r['現金轉換率'], 2)), ('FCF正值段數', num(r['FCF正值段數'])), ('有息負債比', pct(r['有息負債比'])),
    ]
    grid = ''.join(f'<div><span>{k}</span><b>{v}</b></div>' for k, v in kv)
    rank = f'#{r["排名"]}' if isnum(r.get('排名')) else ''
    reason = escape(r.get('原因／提醒') or '')
    note = f'<div class="note">{escape(r["備註"])}</div>' if r.get('備註') else ''
    return f'''<details class="card {cls_of(r)}">
<summary><span class="rank">{rank}</span><span class="nm">{link(r["股號"])} {escape(str(r.get("公司名稱") or ""))}</span>
<span class="mark">{escape(str(r.get("是否通過") or ""))}</span><span class="sc">{num(r.get("綜合評分"), 1)}</span>
<span class="ty">{escape(str(r.get("類型") or ""))}</span>
<span class="sub">股價 {num(r["股價"], 2)}　PE {num(r["PE"], 1)}　近3月年增 {pct(r["近3月年增率"], 0)}</span>
<span class="sub">停損 {stop_txt}　壓力 {pressure_txt}　報酬風險比 {ratio_text(r.get("報酬風險比"))}</span>
{f'<span class="why">{reason}</span>' if reason else ''}</summary>
<div class="grid">{grid}</div>{note}</details>'''


def etf_section(blocks):
    out = ''
    for title, labels, rows in blocks:
        head = ''.join(f'<th class="num">{escape(l)}</th>' for l in labels)
        body = ''
        for r in rows:
            cells = ''.join('<td class="num">' + ('' if v is None else format(v, '.3f')) + '</td>'
                            for v in r['periods'])
            total = '–' if r['year_total'] is None else format(r['year_total'], '.3f')
            body += (f'<tr><td>{link(r["code"])}</td><td>{escape(r["name"] or "")}</td>'
                     f'<td class="num">{num(r["price"], 2)}</td><td class="num">{total}</td>'
                     f'<td class="num">{pct(r["yield"], 2)}</td>{cells}</tr>')
        out += (f'<h3>{escape(title)}</h3><div class="scroll"><table><tr><th>股號</th><th>名稱</th>'
                f'<th class="num">股價</th><th class="num">近12月配息</th><th class="num">殖利率</th>{head}</tr>'
                f'{body}</table></div>')
    return out or '<p class="note">尚無資料</p>'


def turnover_section(t):
    rows = t.get('rows') or []
    if not rows:
        return '<p class="note">尚無資料</p>'
    heads = ['#', '代碼', '股票', '成交價', '漲跌%', '周漲跌%', '周轉率%', '成交量', '成交值(億)',
             '外資1日', '投信1日', '外資3日', '投信3日', '外資5日', '投信5日']
    body = ''
    for r in rows:
        body += ('<tr>' f'<td class="num">{r[0]}</td><td>{link(r[1])}</td><td>{escape(str(r[2]))}</td>'
                 f'<td class="num">{num(r[3], 2)}</td><td class="num">{signed(r[5], 2)}</td>'
                 f'<td class="num">{signed(r[6], 2)}</td><td class="num">{num(r[12], 2)}</td>'
                 f'<td class="num">{num(r[10])}</td><td class="num">{num(r[11], 2)}</td>'
                 + ''.join(f'<td class="num">{signed(v)}</td>' for v in r[13:19]) + '</tr>')
    th = ''.join(f'<th{" class=num" if i not in (1, 2) else ""}>{h}</th>' for i, h in enumerate(heads))
    return (f'<p class="note">{escape(t.get("note", ""))}</p>'
            f'<div class="scroll"><table class="wide"><tr>{th}</tr>{body}</table></div>')


def render(rows, etf_blocks, turnover_data, status, cfg, now):
    passed = sum(1 for r in rows if r.get('是否通過') == PASS)
    cards = ''.join(stock_card(r) for r in rows) or '<p class="note">尚無資料</p>'
    st = status or {}
    fail = str(st.get('結果', '')).startswith('FAIL')
    return f'''<!DOCTYPE html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>月營收選股 {escape(str(st.get("股價資料日", "")))}</title>
<style>
 :root {{ --up:#c62828; --down:#2e7d32; --line:#e3e3e3; --muted:#6b6b6b; --pass:#fff4e5; --passb:#f0a020; }}
 * {{ box-sizing:border-box; }}
 body {{ margin:0; font-family:-apple-system,"PingFang TC","Microsoft JhengHei","Noto Sans TC",sans-serif;
        color:#1d1d1f; background:#fafafa; line-height:1.45; }}
 main {{ max-width:820px; margin:0 auto; padding:14px 12px 40px; }}
 nav a {{ margin-right:14px; font-size:13px; }}
 h1 {{ font-size:18px; margin:10px 0 2px; }} h2 {{ font-size:16px; margin:26px 0 8px; }} h3 {{ font-size:14px; margin:16px 0 6px; }}
 .muted, .note {{ color:var(--muted); font-size:12px; }}
 .status {{ background:#fff; border:1px solid var(--line); border-radius:10px; padding:10px 12px; font-size:12px; margin-top:8px; }}
 .status.fail {{ border-color:#e57373; background:#fdecea; }}
 .status div {{ display:flex; justify-content:space-between; gap:8px; }}
 .card {{ background:#fff; border:1px solid var(--line); border-radius:10px; margin:6px 0; }}
 .card.pass {{ background:var(--pass); border-color:var(--passb); }}
 summary {{ list-style:none; padding:9px 12px; cursor:pointer; display:flex; flex-wrap:wrap; gap:4px 10px; align-items:baseline; }}
 summary::-webkit-details-marker {{ display:none; }}
 .rank {{ font-weight:700; color:#b26a00; min-width:24px; }} .nm {{ font-weight:600; flex:1 1 auto; }}
 .mark {{ font-size:16px; }} .sc {{ font-weight:700; font-variant-numeric:tabular-nums; }}
 .ty {{ font-size:12px; color:var(--muted); }}
 .sub {{ flex-basis:100%; font-size:12px; color:var(--muted); }}
 .why {{ flex-basis:100%; font-size:12px; color:#8d4b00; }}
 .grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(120px,1fr)); gap:6px; padding:0 12px 12px; }}
 .grid div {{ border-top:1px solid var(--line); padding-top:4px; }}
 .grid span {{ display:block; font-size:11px; color:var(--muted); }} .grid b {{ font-size:13px; font-weight:600; }}
 .card .note {{ padding:0 12px 10px; }}
 table {{ border-collapse:collapse; background:#fff; font-size:12px; width:100%; }}
 th, td {{ padding:5px 7px; border-bottom:1px solid var(--line); text-align:left; white-space:nowrap; }}
 th {{ background:#f3f3f3; color:var(--muted); font-weight:600; position:sticky; top:0; }}
 .num {{ text-align:right; font-variant-numeric:tabular-nums; }}
 .scroll {{ overflow-x:auto; -webkit-overflow-scrolling:touch; border:1px solid var(--line); border-radius:10px; }}
 .scroll.tall {{ max-height:70vh; overflow:auto; }}
 .up {{ color:var(--up); }} .down {{ color:var(--down); }} .weak {{ color:var(--muted); }}
 a {{ color:#1565c0; text-decoration:none; }}
</style></head><body><main>
<nav><a href="../">← 台指期籌碼</a><a href="../brk/">電子股突破</a><a href="../scr/">技術篩選</a><a href="../tri/">三角收斂</a><a href="../opz/">結算區間</a><a href="#stocks">選股表</a><a href="#etf">ETF配息</a><a href="#turnover">周轉率</a></nav>
<h1>月營收選股</h1>
<div class="muted">頁面更新 {now.strftime("%Y-%m-%d %H:%M")}（台灣時間）</div>
<div class="status{' fail' if fail else ''}">
 <div><span>結果</span><b>{escape(str(st.get("結果", "–")))}</b></div>
 <div><span>上次成功</span><span>{escape(str(st.get("上次成功", "–")))}</span></div>
 <div><span>月營收／財報</span><span>{escape(str(st.get("月營收資料月", "–")))}／{escape(str(st.get("最新財報季", "–")))}</span></div>
 <div><span>股價／法人／本益比</span><span>{escape(str(st.get("股價資料日", "–")))}／{escape(str(st.get("法人資料日", "–")))}／{escape(str(st.get("本益比資料日", "–")))}</span></div>
 <div><span>周轉率</span><span>{escape(str(st.get("周轉率", "–")))}</span></div>
</div>

<h2 id="stocks">選股表（通過 {passed} 檔／共 {len(rows)} 檔）</h2>
<div class="note">☑ 通過（橘底）、☐ 未通過；點一下展開全部欄位。股號連到玩股網技術線圖。門檻：近3月年增率 &gt; {cfg["門檻_年增率"]:.0%}、累計年增率 &gt; {cfg["門檻_累計年增率"]:.0%}、類型＝績優、EPS 成長、FCF &gt; {cfg["門檻_FCF"]}。</div>
<div class="note">停損＝近 {param(cfg, "停損_低點天數")} 日最低價、MA{param(cfg, "停損_均線")}、股價 − {float(param(cfg, "停損_ATR倍數")):g} × ATR 三者中，低於股價的最高者；
壓力＝股價上方最近的 {param(cfg, "壓力_高點天數")} 日高點或 MA{"／MA".join(str(n) for n in param(cfg, "壓力_均線"))}，上方沒有時標「創高」並以股價 + {float(param(cfg, "創高_ATR倍數")):g} × ATR 當參考。
報酬風險比＝(壓力−股價)÷(股價−停損)，≥ 2 紅字、&lt; 1 灰字。只是價位參考，不是買賣訊號。</div>
{cards}

<h2 id="etf">ETF配息</h2>
<div class="note">近12月配息＝最近 365 天內除息的現金配息合計；各期依除息日歸月或歸季，最右欄是進行中的月或季。</div>
{etf_section(etf_blocks)}

<h2 id="turnover">周轉率前 200 名</h2>
{turnover_section(turnover_data or {})}

<p class="note" style="margin-top:24px">下載：<a href="stocks.csv">stocks.csv</a>　<a href="etf.csv">etf.csv</a>　<a href="turnover.csv">turnover.csv</a>。歷史統計與篩選結果不是投資建議。</p>
</main></body></html>
'''
