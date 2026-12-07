"""Phone page for the electronics 5-level screen: today's candidates, daily history, statistics."""
from html import escape

from brk import signals as brk_signals
from brk.report import first_mark, isnum, num, pressure_cell, ratio_cell, signed, table, track_cells
from common.levels import param
from rev.report import link

from .rules import BREAKOUT, PULLBACK

HISTORY_DAYS_SHOWN = 30
DONE_ROWS_SHOWN = 40


def kind_tag(kind):
    cls = 'bo' if kind == BREAKOUT else 'pb'
    return f'<span class="kind {cls}">{escape(kind or "")}</span>'


def streak_tag(r):
    k = r.get('連續天數') or 1
    return '<span class="new">新增</span>' if k <= 1 else f'<span class="keep">續留・第 {k} 天</span>'


def stop_cell(r):
    label = escape(r.get('停損說明') or '')
    return f'<td class="num">{num(r.get("停損"), 2)} <span class="tag">{label}</span></td>'


def head_cells(r):
    return [f'<td>{kind_tag(r.get("型態"))}</td>', f'<td>{link(r["代號"])}</td>',
            f'<td>{escape(r.get("名稱") or "")}</td>', f'<td class="num">{num(r["收盤"], 2)}</td>']


def candidate_cells(r):
    return head_cells(r) + [f'<td class="num">{signed(r.get("漲跌%"))}</td>',
                            f'<td class="num">{num(r.get("量比"), 2)}</td>',
                            stop_cell(r), f'<td class="num">{signed(r.get("停損%"))}</td>',
                            pressure_cell(r), f'<td class="num">{signed(r.get("壓力%"))}</td>',
                            ratio_cell(r.get('報酬風險比')), f'<td>{streak_tag(r)}</td>']


CANDIDATE_HEADS = ['型態', '代號', '名稱', '收盤', '漲跌%', '量比', '停損', '停損%', '壓力', '壓力%', '報酬風險比', '標記']


def history_section(rows, n):
    days = sorted({r['日期'] for r in rows}, reverse=True)[:HISTORY_DAYS_SHOWN]
    if not days:
        return '<p class="note">尚無資料</p>'
    by_day = {d: [r for r in rows if r['日期'] == d] for d in days}
    most = max(len(v) for v in by_day.values()) or 1
    track_heads = ['型態', '代號', '名稱', '收盤', '停損'] + [f'D{k}' for k in range(1, n + 1)] + ['狀態', '先到']
    out = ''
    for d in days:
        day_rows = by_day[d]
        bo = sum(1 for r in day_rows if r['型態'] == BREAKOUT)
        pb = len(day_rows) - bo
        bar = (f'<span class="bar"><i class="b1" style="width:{bo / most * 100:.1f}%"></i>'
               f'<i class="b2" style="width:{pb / most * 100:.1f}%"></i></span>')
        body = table(day_rows, track_heads,
                     lambda r: head_cells(r) + [stop_cell(r)] + track_cells(r, n), text_cols=3)
        out += (f'<details class="day"><summary><span class="d">{escape(d[5:])}</span>{bar}'
                f'<span class="cnt">突破 {bo}・回測 {pb}</span></summary>{body}</details>')
    return out


def stats_section(rows, n):
    out = ''
    for kind in (BREAKOUT, PULLBACK):
        sub = [r for r in rows if r.get('型態') == kind]
        stats = brk_signals.summary(sub, n)
        first = brk_signals.first_summary(sub, n)
        out += f'<h3>{kind_tag(kind)}</h3>'
        out += table(stats, ['天數', '樣本', '平均%', '上漲比例%', '守住停損%'],
                     lambda s: [f'<td>{s["天數"]}</td>', f'<td class="num">{s["樣本"]}</td>',
                                f'<td class="num">{signed(s["平均%"])}</td>',
                                f'<td class="num">{s["上漲比例%"]}</td>', f'<td class="num">{s["站穩比例%"]}</td>'],
                     text_cols=1)
        out += table(first, ['樣本', '先到壓力%', '先跌破停損%', '同日%', '都沒有%', '報酬風險比中位數'],
                     lambda s: [f'<td class="num">{s["樣本"]}</td>', f'<td class="num">{s["先到壓力%"]}</td>',
                                f'<td class="num">{s["先跌破停損%"]}</td>', f'<td class="num">{s["同日%"]}</td>',
                                f'<td class="num">{s["都沒有%"]}</td>',
                                f'<td class="num">{num(s["報酬風險比中位數"], 2)}</td>'], text_cols=0)
    return out


def rules_section(cfg):
    return f'''<ol class="rules">
<li><b>第 0 關 週線</b>：週 MACD 的 DIF ≥ 0 或柱狀體本週剛翻正；收盤站上週 MA13 與週 MA26；週線不是空頭排列（週 MA5 &lt; MA13 &lt; MA26）。至少要 {cfg["週線最少週數"]} 週資料。</li>
<li><b>第 1 關 趨勢</b>：收盤 &gt; MA60、MA20 &gt; MA60、MA20 不低於 {cfg["均線比較天數"]} 天前、MA60 高於 {cfg["均線比較天數"]} 天前。</li>
<li><b>第 2 關 動能</b>：日 OSC 由負翻正；或 DIF 在 3 天內上穿 DEA 且今天柱狀體比昨天大。</li>
<li><b>第 3 關 量能</b>：量 &gt; 前 5 日均量 × {cfg["量能倍數"]:g}，而且收紅 K。</li>
<li><b>第 4 關 型態</b><br>
 {kind_tag(BREAKOUT)} 過 0～3 關；前一天布林帶寬在近 {cfg["布林帶寬天數"]} 天的低 {cfg["收斂分位"]:.0%}，或前 20 天高低區間 ≤ {cfg["盤整幅度上限%"]:g}%；今天長紅（實體 ≥ {cfg["長紅實體%"]:g}%）並收在布林上軌之上。<br>
 {kind_tag(PULLBACK)} 過 0～1 關；MA20 上升，最低價回測到 MA20 的 {cfg["回測容許%"]:g}% 以內、收盤守住 MA20，量 &lt; 前 5 日均量 × {cfg["量縮倍數"]:g}。</li>
</ol>
<p class="note">流動性：前 20 日均量 ≥ {cfg["最低均量_張"]} 張、收盤 ≥ {cfg["最低股價"]:g}。
停損：突破型＝長紅最低價與 MA20 取高者；回測型＝MA20 與當日最低價取低者。
壓力＝收盤上方最近的 {param(cfg, "壓力_高點天數")} 日高點或 MA{"／MA".join(str(x) for x in param(cfg, "壓力_均線"))}，上方沒有時標「創高」，以收盤 + {float(param(cfg, "創高_ATR倍數")):g} × ATR 當參考。
D1～D{cfg["追蹤天數"]}：之後第幾個交易日收盤相對訊號日收盤的漲跌%；「站穩」＝收盤仍高於停損。</p>'''


def render(rows, status, cfg, now):
    n = cfg['追蹤天數']
    st = status or {}
    latest = str(st.get('行情資料日') or (rows[0]['日期'] if rows else ''))
    today = [r for r in rows if r['日期'] == latest]
    active = [r for r in rows if r['日期'] != latest and (r.get('追蹤天數') or 0) < n]
    done = [r for r in rows if (r.get('追蹤天數') or 0) >= n][:DONE_ROWS_SHOWN]
    fail = str(st.get('結果', '')).startswith('FAIL')
    bo = sum(1 for r in today if r['型態'] == BREAKOUT)
    track_heads = ['型態', '代號', '名稱', '收盤', '停損'] + [f'D{k}' for k in range(1, n + 1)] + ['狀態', '先到']

    today_html = table(today, CANDIDATE_HEADS, candidate_cells)
    active_html = table(active, ['日期'] + track_heads,
                        lambda r: [f'<td>{escape(r["日期"][5:])}</td>'] + head_cells(r) + [stop_cell(r)]
                        + track_cells(r, n), text_cols=4)
    done_html = table(done, ['日期'] + track_heads,
                      lambda r: [f'<td>{escape(r["日期"][5:])}</td>'] + head_cells(r) + [stop_cell(r)]
                      + track_cells(r, n), text_cols=4)

    return f'''<!DOCTYPE html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>電子股技術篩選 {escape(latest)}</title>
<style>
 :root {{ --up:#c62828; --down:#2e7d32; --line:#e3e3e3; --muted:#6b6b6b; }}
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
 .status div > span:first-child {{ white-space:nowrap; }}
 table {{ border-collapse:collapse; background:#fff; font-size:12px; width:100%; }}
 th, td {{ padding:5px 7px; border-bottom:1px solid var(--line); text-align:left; white-space:nowrap; }}
 th {{ background:#f3f3f3; color:var(--muted); font-weight:600; position:sticky; top:0; }}
 .num {{ text-align:right; font-variant-numeric:tabular-nums; }}
 .scroll {{ overflow-x:auto; -webkit-overflow-scrolling:touch; border:1px solid var(--line); border-radius:10px; margin-bottom:8px; }}
 .up {{ color:var(--up); }} .down {{ color:var(--down); }}
 .good {{ color:var(--up); font-weight:600; }} .weak {{ color:var(--muted); }}
 .tag {{ color:var(--muted); font-size:11px; }}
 a {{ color:#1565c0; text-decoration:none; }}
 .kind {{ font-size:11px; padding:1px 6px; border-radius:8px; }}
 .kind.bo {{ background:#fdecea; color:var(--up); }} .kind.pb {{ background:#eceff1; color:#455a64; }}
 .new {{ font-size:11px; color:#b26a00; font-weight:600; }} .keep {{ font-size:11px; color:var(--muted); }}
 details.day {{ background:#fff; border:1px solid var(--line); border-radius:10px; margin:5px 0; }}
 details.day summary {{ list-style:none; padding:7px 10px; cursor:pointer; display:flex; gap:10px; align-items:center; font-size:12px; }}
 details.day summary::-webkit-details-marker {{ display:none; }}
 details.day .d {{ width:42px; font-variant-numeric:tabular-nums; }} details.day .cnt {{ color:var(--muted); white-space:nowrap; }}
 details.day .scroll {{ margin:0 8px 8px; }}
 .bar {{ flex:1; display:flex; height:10px; background:#f3f3f3; border-radius:5px; overflow:hidden; }}
 .bar i {{ display:block; height:100%; }} .b1 {{ background:#e57373; }} .b2 {{ background:#b0bec5; }}
 ol.rules {{ font-size:13px; padding-left:20px; }} ol.rules li {{ margin:6px 0; }}
</style></head><body><main>
<nav><a href="../">← 台指期籌碼</a><a href="../rev/">月營收選股</a><a href="../brk/">電子股突破</a><a href="#today">今日</a><a href="#hist">歷史</a><a href="#stats">統計</a><a href="#rules">規則</a></nav>
<h1>電子股技術篩選</h1>
<div class="muted">頁面更新 {now.strftime("%Y-%m-%d %H:%M")}（台灣時間）</div>
<div class="status{' fail' if fail else ''}">
 <div><span>結果</span><b>{escape(str(st.get("結果", "–")))}</b></div>
 <div><span>上次成功</span><span>{escape(str(st.get("上次成功", "–")))}</span></div>
 <div><span>行情資料日／歷史交易日</span><span>{escape(str(st.get("行情資料日", "–")))}／{escape(str(st.get("歷史交易日數", "–")))}</span></div>
 <div><span>可篩選起日／電子股檔數</span><span>{escape(str(st.get("可篩選起日", "–")))}／{escape(str(st.get("電子股檔數", "–")))}</span></div>
</div>
<p class="note">週線 → 趨勢 → 動能 → 量能 → 型態 5 關篩選，範圍是上市櫃電子股，資料與「電子股突破」共用（不另外下載）。規則見<a href="#rules">最下方</a>。</p>

<h2 id="today">今日候選 {escape(latest)}（{len(today)} 檔：突破 {bo}・回測 {len(today) - bo}）</h2>
{today_html}

<h2 id="track">追蹤中（{len(active)} 筆）</h2>
{active_html}

<h2 id="hist">歷史紀錄（最近 {HISTORY_DAYS_SHOWN} 個有候選的交易日，點一下展開）</h2>
<div class="note"><span class="kind bo">紅</span> 突破型、<span class="kind pb">灰</span> 回測型。</div>
{history_section(rows, n)}

<h2 id="stats">歷史統計（已追蹤滿 {n} 日）</h2>
<div class="note">守住停損%＝第 k 天收盤仍高於停損的比例；先到＝D1～D{n} 先碰到壓力（當日最高價）還是停損（收盤價）。</div>
{stats_section(rows, n)}

<h2>最近完成追蹤</h2>
{done_html}

<h2 id="rules">規則</h2>
{rules_section(cfg)}

<p class="note" style="margin-top:24px">下載：<a href="signals.csv">signals.csv</a>（全部候選與追蹤）。只是技術面篩選與歷史統計，不是投資建議。</p>
</main></body></html>
'''
