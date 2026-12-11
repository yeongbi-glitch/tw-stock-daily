"""Phone page for the breakout scan: today's breakouts, D1..D5 follow-up, statistics."""
from html import escape

from rev.report import link

from common.levels import param

from . import signals

DONE_ROWS_SHOWN = 40


def isnum(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def num(v, d=0):
    return '–' if not isnum(v) else f'{v:,.{d}f}'


def signed(v, d=2):
    if not isnum(v):
        return '–'
    cls = 'up' if v > 0 else ('down' if v < 0 else '')
    return f'<span class="{cls}">{v:+.{d}f}</span>'


def mark(v):
    if v == signals.HOLD:
        return '<span class="up">站穩</span>'
    if v == signals.BROKEN:
        return '<span class="down">跌破</span>'
    return ''


def table(rows, heads, cells, text_cols=3):
    if not rows:
        return '<p class="note">無</p>'
    th = ''.join(f'<th{" class=num" if i >= text_cols else ""}>{h}</th>' for i, h in enumerate(heads))
    body = ''.join('<tr>' + ''.join(cells(r)) + '</tr>' for r in rows)
    return f'<div class="scroll"><table><tr>{th}</tr>{body}</table></div>'


def base_cells(r):
    return [f'<td>{escape(r["日期"][5:])}</td>', f'<td>{link(r["代號"])}</td>',
            f'<td>{escape(r.get("名稱") or "")}</td>', f'<td class="num">{num(r["收盤"], 2)}</td>',
            f'<td class="num">{num(r["突破價"], 2)}</td>']


def track_cells(r, n):
    out = []
    for k in range(1, n + 1):
        v = r.get(f'D{k}%')
        out.append(f'<td class="num">{signed(v)} {mark(r.get(f"D{k}"))}</td>' if isnum(v)
                   else '<td class="num">·</td>')
    return out + [f'<td>{escape(r.get("狀態") or "")}</td>', f'<td>{first_mark(r.get("先到"))}</td>']


def first_mark(v):
    if not v:
        return '·'
    if v.startswith(signals.FIRST_PRESSURE):
        return f'<span class="up">{escape(v)}</span>'
    if v.startswith(signals.FIRST_STOP):
        return f'<span class="down">{escape(v)}</span>'
    return escape(v)


def pressure_cell(r):
    label = r.get('壓力說明') or ''
    if not isnum(r.get('壓力')):
        return f'<td class="num">– <span class="tag">{escape(label)}</span></td>'
    return f'<td class="num">{num(r["壓力"], 2)} <span class="tag">{escape(label)}</span></td>'


def ratio_cell(v):
    if not isnum(v):
        return '<td class="num">–</td>'
    cls = 'good' if v >= 2 else ('weak' if v < 1 else '')
    return f'<td class="num"><span class="{cls}">{v:.2f}</span></td>'


def lv_mult(cfg):
    return f'{float(param(cfg, "創高_ATR倍數")):g}'


def chip_rule(cfg):
    parts = []
    if cfg['啟用_外資條件']:
        parts.append(f'外資買超 ≥ {cfg["外資買超_張"]} 張')
    if cfg['啟用_投信條件']:
        parts.append(f'投信買超 ≥ {cfg["投信買超_張"]} 張')
    if not parts:
        return '不看法人'
    joiner = ' 或 ' if cfg['法人條件'] == '或' else ' 且 '
    return '（' + joiner.join(parts) + '）' if len(parts) > 1 else parts[0]


def t_cell(v):
    if not isnum(v):
        return '<td class="num">–</td>'
    cls = 'good' if abs(v) >= 2 else 'weak'
    return f'<td class="num"><span class="{cls}">{v:.2f}</span></td>'


STATS_HEADS = ['天數', '樣本', '平均%', '基準%', '超額%', '贏基準%', 't值', '上漲比例%']


def stats_table(stats, hold_head='站穩比例%'):
    """D1..Dn statistics with the same-day baseline (common/baseline.py)."""
    return table(stats, STATS_HEADS + [hold_head],
                 lambda s: [f'<td>{s["天數"]}</td>', f'<td class="num">{s["樣本"]}</td>',
                            f'<td class="num">{signed(s["平均%"])}</td>',
                            f'<td class="num">{signed(s.get("基準%"))}</td>',
                            f'<td class="num"><b>{signed(s.get("超額%"))}</b></td>',
                            f'<td class="num">{num(s.get("贏基準%"), 1)}</td>',
                            t_cell(s.get('t值')),
                            f'<td class="num">{s["上漲比例%"]}</td>', f'<td class="num">{s["站穩比例%"]}</td>'],
                 text_cols=1)


BASELINE_NOTE = ('基準％＝同一天所有電子股（均量、股價門檻相同）之後第 k 天的平均漲跌％；'
                 '超額％＝訊號的漲跌％ − 基準％，正的才代表贏過大盤；贏基準％＝超額 &gt; 0 的比例；'
                 't 值＝超額％除以它的誤差（同一天的訊號會一起漲跌，誤差依訊號日分群計算），'
                 '|t| ≥ 2 紅字，小於 2 代表差異可能只是運氣。')


def render(rows, status, cfg, now, base=None):
    n = cfg['追蹤天數']
    st = status or {}
    latest = str(st.get('行情資料日') or (rows[0]['日期'] if rows else ''))   # newest data day
    today = [r for r in rows if r['日期'] == latest]
    active = [r for r in rows if r['日期'] != latest and (r.get('追蹤天數') or 0) < n]
    done = [r for r in rows if (r.get('追蹤天數') or 0) >= n][:DONE_ROWS_SHOWN]
    stats = signals.summary(rows, n, base)
    fail = str(st.get('結果', '')).startswith('FAIL')
    dk = [f'D{k}' for k in range(1, n + 1)]

    today_html = table(today, ['日期', '代號', '名稱', '收盤', '突破價＝停損', '停損%', '壓力', '壓力%', '報酬風險比',
                               '突破%', '量(張)', '量比', '外資(張)', '投信(張)'],
                       lambda r: base_cells(r) + [f'<td class="num">{signed(r.get("停損%"))}</td>',
                                                  pressure_cell(r),
                                                  f'<td class="num">{signed(r.get("壓力%"))}</td>',
                                                  ratio_cell(r.get('報酬風險比')),
                                                  f'<td class="num">{signed(r["突破幅度%"])}</td>',
                                                  f'<td class="num">{num(r["成交量(張)"])}</td>',
                                                  f'<td class="num">{num(r["量比"], 2)}</td>',
                                                  f'<td class="num">{signed(r.get("外資(張)"), 0)}</td>',
                                                  f'<td class="num">{signed(r.get("投信(張)"), 0)}</td>'])
    track_heads = ['日期', '代號', '名稱', '突破日收', '突破價', '壓力'] + dk + ['狀態', '先到']
    active_html = table(active, track_heads, lambda r: base_cells(r) + [pressure_cell(r)] + track_cells(r, n))
    done_html = table(done, track_heads, lambda r: base_cells(r) + [pressure_cell(r)] + track_cells(r, n))
    first_html = table(signals.first_summary(rows, n),
                       ['樣本', '先到壓力%', '先跌破停損%', '同日%', '都沒有%', '報酬風險比中位數'],
                       lambda s: [f'<td class="num">{s["樣本"]}</td>', f'<td class="num">{s["先到壓力%"]}</td>',
                                  f'<td class="num">{s["先跌破停損%"]}</td>', f'<td class="num">{s["同日%"]}</td>',
                                  f'<td class="num">{s["都沒有%"]}</td>',
                                  f'<td class="num">{num(s["報酬風險比中位數"], 2)}</td>'], text_cols=0)
    stats_html = stats_table(stats)

    return f'''<!DOCTYPE html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>電子股突破 {escape(str(st.get("行情資料日", "")))}</title>
<style>
 :root {{ --up:#c62828; --down:#2e7d32; --line:#e3e3e3; --muted:#6b6b6b; }}
 * {{ box-sizing:border-box; }}
 body {{ margin:0; font-family:-apple-system,"PingFang TC","Microsoft JhengHei","Noto Sans TC",sans-serif;
        color:#1d1d1f; background:#fafafa; line-height:1.45; }}
 main {{ max-width:820px; margin:0 auto; padding:14px 12px 40px; }}
 nav a {{ margin-right:14px; font-size:13px; }}
 h1 {{ font-size:18px; margin:10px 0 2px; }} h2 {{ font-size:16px; margin:26px 0 8px; }}
 .muted, .note {{ color:var(--muted); font-size:12px; }}
 .status {{ background:#fff; border:1px solid var(--line); border-radius:10px; padding:10px 12px; font-size:12px; margin-top:8px; }}
 .status.fail {{ border-color:#e57373; background:#fdecea; }}
 .status div {{ display:flex; justify-content:space-between; gap:8px; }}
 .status div > span:first-child {{ white-space:nowrap; }}
 table {{ border-collapse:collapse; background:#fff; font-size:12px; width:100%; }}
 th, td {{ padding:5px 7px; border-bottom:1px solid var(--line); text-align:left; white-space:nowrap; }}
 th {{ background:#f3f3f3; color:var(--muted); font-weight:600; position:sticky; top:0; }}
 .num {{ text-align:right; font-variant-numeric:tabular-nums; }}
 .scroll {{ overflow-x:auto; -webkit-overflow-scrolling:touch; border:1px solid var(--line); border-radius:10px; }}
 .up {{ color:var(--up); }} .down {{ color:var(--down); }}
 a {{ color:#1565c0; text-decoration:none; }}
 .tag {{ color:var(--muted); font-size:11px; }}
 .good {{ color:var(--up); font-weight:600; }} .weak {{ color:var(--muted); }}
</style></head><body><main>
<nav><a href="../">← 台指期籌碼</a><a href="../rev/">月營收選股</a><a href="../scr/">技術篩選</a><a href="../tri/">三角收斂</a><a href="../opz/">結算區間</a><a href="#today">最新突破</a><a href="#track">追蹤中</a><a href="#stats">統計</a></nav>
<h1>電子股突破追蹤</h1>
<div class="muted">頁面更新 {now.strftime("%Y-%m-%d %H:%M")}（台灣時間）</div>
<div class="status{' fail' if fail else ''}">
 <div><span>結果</span><b>{escape(str(st.get("結果", "–")))}</b></div>
 <div><span>上次成功</span><span>{escape(str(st.get("上次成功", "–")))}</span></div>
 <div><span>行情資料日／歷史交易日</span><span>{escape(str(st.get("行情資料日", "–")))}／{escape(str(st.get("歷史交易日數", "–")))}</span></div>
 <div><span>法人資料</span><span>{escape(str(st.get("法人資料", "–")))}</span></div>
</div>
<p class="note">條件：收盤 &gt; 前 {cfg["新高天數"]} 日最高價、量 ≥ 前 {cfg["均量天數"]} 日均量 × {cfg["量能倍數"]:g}、
{chip_rule(cfg)}、均量 ≥ {cfg["最低均量_張"]} 張、股價 ≥ {cfg["最低股價"]:g}。範圍：上市櫃電子類股（{len(cfg["產業代碼"])} 個產業）。</p>

<h2 id="today">最新突破 {escape(latest)}（{len(today)} 檔）</h2>
<div class="note">停損＝突破價（收盤跌回前高以下就是假突破）。壓力＝收盤上方最近的前高或長均線；
上方沒有壓力時標「創高」，以收盤 + {lv_mult(cfg)} × ATR 當參考。報酬風險比＝(壓力−收盤)÷(收盤−停損)，≥ 2 紅字、&lt; 1 灰字；停損距離很小（例如不到 1%）時這個比值會很大，參考價值低。</div>
{today_html}

<h2 id="track">追蹤中（{len(active)} 檔）</h2>
<div class="note">D1～D{n}：突破後第幾個交易日收盤相對突破日收盤的漲跌%；站穩＝收盤仍高於突破價（前高）。</div>
{active_html}

<h2 id="stats">歷史統計（已追蹤滿 {n} 日）</h2>
<div class="note">{BASELINE_NOTE}</div>
{stats_html}
<h3 style="font-size:14px;margin:16px 0 6px">D1～D{n} 先碰到壓力還是停損</h3>
<div class="note">壓力看當日最高價、停損看收盤價；同一天兩者都碰到記「同日」。</div>
{first_html}

<h2>最近完成追蹤</h2>
{done_html}

<p class="note" style="margin-top:24px">下載：<a href="signals.csv">signals.csv</a>（全部訊號與追蹤）。歷史統計不代表未來，也不是投資建議。</p>
</main></body></html>
'''
