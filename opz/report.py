"""把 model.Result 畫成 HTML（仿「五期雙模型籌碼重疊比較」與「明日結算模型鎖定」）。

全部用伺服器端產生的 SVG，不需要 JavaScript，手機直式（寬 360）也看得清楚。
"""
from html import escape

from .model import NEAR_PTS, REGIME_TEXT

NEAR_TXT = f'{NEAR_PTS:,}'

C_OI = '#6b8fd6'
C_FLOW = '#e09a45'
C_OVER = '#2a9d83'
C_SETTLE = '#e5484d'
C_EXP = '#8e8e93'

W = 360                    # SVG 寬（viewBox）
PAD_L, PAD_R = 46, 14      # 左邊留給期別標籤


def _fmt(x):
    return f'{x:,.0f}'


def _ticks(lo, hi, n=4):
    """取整齊的刻度（500 的倍數起跳）。"""
    span = hi - lo
    step = 500
    for s in (500, 1000, 2000, 2500, 5000):
        step = s
        if span / s <= n:
            break
    start = int(lo // step + 1) * step
    return list(range(start, int(hi) + 1, step))


class Scale:
    def __init__(self, lo, hi):
        pad = (hi - lo) * 0.04 or 100
        self.lo, self.hi = lo - pad, hi + pad

    def x(self, v):
        v = min(max(v, self.lo), self.hi)
        return PAD_L + (v - self.lo) / (self.hi - self.lo) * (W - PAD_L - PAD_R)


def _bar(sc, z, y, h, color):
    x0, x1 = sc.x(z.lo), sc.x(z.hi)
    return f'<rect x="{x0:.1f}" y="{y}" width="{max(x1 - x0, 2):.1f}" height="{h}" rx="3" fill="{color}"/>'


def _edge_labels(sc, z, y):
    """區間兩端數字；太近時改成上下錯開，避免重疊（原圖的問題）。"""
    x0, x1 = sc.x(z.lo), sc.x(z.hi)
    close = x1 - x0 < 84
    y1 = y - 11 if close else y
    return (f'<text x="{x0:.1f}" y="{y}" class="num" text-anchor="start">{_fmt(z.lo)}</text>'
            f'<text x="{x1:.1f}" y="{y1}" class="num" text-anchor="end">{_fmt(z.hi)}</text>')


# ------------------------------------------------------------------ 五期比較
def history_svg(results):
    vals = []
    for r in results:
        vals += [r.oi_zone.lo, r.oi_zone.hi, r.flow_zone.lo, r.flow_zone.hi]
        if r.settle is not None:
            vals.append(r.settle)
    sc = Scale(min(vals), max(vals))
    row_h = 104
    top = 22
    h = top + row_h * len(results) + 8
    out = [f'<svg viewBox="0 0 {W} {h}" class="chart" role="img" aria-label="五期雙模型比較">']
    for t in _ticks(sc.lo, sc.hi):
        x = sc.x(t)
        out.append(f'<line x1="{x:.1f}" y1="{top - 4}" x2="{x:.1f}" y2="{h - 8}" class="grid"/>'
                   f'<text x="{x:.1f}" y="12" class="axis" text-anchor="middle">{t}</text>')
    for i, r in enumerate(results):
        y = top + i * row_h
        out.append(f'<text x="4" y="{y + 30}" class="period">{escape(r.label)}</text>')
        out.append(_edge_labels(sc, r.oi_zone, y + 12))
        out.append(_bar(sc, r.oi_zone, y + 16, 14, C_OI))
        out.append(_bar(sc, r.flow_zone, y + 36, 14, C_FLOW))
        if r.overlap is not None:
            out.append(_bar(sc, r.overlap, y + 56, 14, C_OVER))
        else:
            out.append(f'<text x="{PAD_L}" y="{y + 67}" class="note">無重疊</text>')
        if r.settle is not None:
            x = sc.x(r.settle)
            out.append(f'<line x1="{x:.1f}" y1="{y + 14}" x2="{x:.1f}" y2="{y + 74}" '
                       f'stroke="{C_SETTLE}" stroke-width="2"/>'
                       f'<circle cx="{x:.1f}" cy="{y + 74}" r="3" fill="{C_SETTLE}"/>'
                       f'<text x="{x:.1f}" y="{y + 90}" class="settle" text-anchor="middle">'
                       f'{_fmt(r.settle)}</text>')
        if i < len(results) - 1:
            out.append(f'<line x1="0" y1="{y + row_h - 4}" x2="{W}" y2="{y + row_h - 4}" class="sep"/>')
    out.append('</svg>')
    return ''.join(out)


def _hit(z, s):
    if z is None:
        return '<td class="na">—</td>'
    if z.contains(s):
        return '<td class="ok">✓</td>'
    return f'<td class="ng">✗ {_fmt(z.miss(s))}</td>'


def history_table(results):
    done = [r for r in results if r.settle is not None]
    rows = []
    for r in done:
        rows.append(f'<tr><td>{escape(r.label)}</td><td>{_fmt(r.settle)}</td>'
                    f'{_hit(r.oi_zone, r.settle)}{_hit(r.flow_zone, r.settle)}{_hit(r.overlap, r.settle)}'
                    f'<td>{_fmt(abs(r.settle - r.center))}</td></tr>')

    def rate(get):
        n = sum(1 for r in done if get(r) is not None and get(r).contains(r.settle))
        return f'{n}/{len(done)}'
    rows.append(f'<tr class="sum"><td colspan="2">命中</td><td>{rate(lambda r: r.oi_zone)}</td>'
                f'<td>{rate(lambda r: r.flow_zone)}</td><td>{rate(lambda r: r.overlap)}</td><td></td></tr>')
    return ('<table class="tbl"><tr><th>期別</th><th>結算</th><th>OI</th><th>內外盤</th>'
            '<th>重疊</th><th>距MaxPain</th></tr>' + ''.join(rows) + '</table>')


# ------------------------------------------------------------------ 明日鎖定
def lock_svg(r):
    z, o, e = r.oi_zone, r.overlap, r.expected
    pts = [z.lo, z.hi] + ([e.lo, e.hi] if e else [])
    sc = Scale(min(pts), max(pts))
    out = [f'<svg viewBox="0 0 {W} 250" class="chart" role="img" aria-label="下一期結算模型">']
    xc = sc.x(r.center)
    out.append(f'<text x="{xc:.1f}" y="18" class="big" text-anchor="middle">{_fmt(r.center)}</text>')
    out.append(f'<text x="{sc.x(z.lo):.1f}" y="40" class="num" text-anchor="start">{_fmt(z.lo)}</text>'
               f'<text x="{sc.x(z.hi):.1f}" y="40" class="num" text-anchor="end">{_fmt(z.hi)}</text>')
    out.append(_bar(sc, z, 48, 24, C_OI))
    out.append(f'<text x="{sc.x(z.lo) + 8:.1f}" y="65" class="inbar">OI莊家獲利區</text>')
    out.append(f'<line x1="{xc:.1f}" y1="26" x2="{xc:.1f}" y2="80" class="ink" stroke-width="2.5"/>')
    if o is None:
        out.append(f'<text x="{W / 2}" y="120" class="note" text-anchor="middle">兩模型無重疊</text>')
    else:
        x0 = sc.x(o.lo)
        out.append(f'<text x="{x0:.1f}" y="100" class="num" text-anchor="end">{_fmt(o.lo)}</text>')
        out.append(_bar(sc, o, 106, 24, C_OVER))
        if sc.x(o.hi) - x0 > 84:
            out.append(f'<text x="{(x0 + sc.x(o.hi)) / 2:.1f}" y="123" class="inbar" '
                       f'text-anchor="middle">共同獲利區</text>')
        xm = sc.x(o.mid)
        out.append(f'<line x1="{xm:.1f}" y1="92" x2="{xm:.1f}" y2="146" class="ink" stroke-dasharray="3 3"/>'
                   f'<text x="{xm:.1f}" y="164" class="big" text-anchor="middle">{_fmt(o.mid)}</text>'
                   f'<text x="{xm:.1f}" y="182" class="small" text-anchor="middle">重疊區中點</text>')
    if e is not None:
        out.append(_edge_labels(sc, e, 204))
        out.append(_bar(sc, e, 210, 18, C_EXP))
        xf = sc.x(r.fut_close)
        out.append(f'<line x1="{xf:.1f}" y1="206" x2="{xf:.1f}" y2="232" class="ink" stroke-width="1.5"/>'
                   f'<text x="{xf:.1f}" y="246" class="small" text-anchor="middle">'
                   f'預期波動（收盤 {_fmt(r.fut_close)} ± {_fmt(r.straddle)}）</text>')
    out.append('</svg>')
    return ''.join(out)


def lock_table(r):
    z, o = r.oi_zone, r.overlap
    rows = [('OI莊家模型中心（Max Pain）', _fmt(r.center)),
            ('OI莊家獲利區', f'{_fmt(z.lo)} ~ {_fmt(z.hi)}'),
            ('Call 最大／次大 OI', f'{_fmt(r.call_k)} ／ {_fmt(r.call_k2)}'),
            ('Put 最大／次大 OI', f'{_fmt(r.put_k)} ／ {_fmt(r.put_k2)}'),
            ('內外盤情境', REGIME_TEXT[r.regime]),
            ('外盤比例', f'{r.buy_ratio * 100:.1f}%'),
            ('期貨 OI 增減', f'{r.fut_oi_chg:+,.0f} 口'),
            ('內外盤獲利區', f'{_fmt(r.flow_zone.lo)} ~ {_fmt(r.flow_zone.hi)}')]
    if r.expected is not None:
        rows.append(('預期波動區間（價平 ' + _fmt(r.atm) + '）',
                     f'{_fmt(r.expected.lo)} ~ {_fmt(r.expected.hi)}'))
    if o is not None:
        rows += [('雙模型結算研究區間', f'{_fmt(o.lo)} ~ {_fmt(o.hi)}'),
                 ('雙模型結算研究中心', _fmt(o.mid)),
                 ('區間相較OI模型縮減', f'{r.shrink * 100:.1f}%')]
        if abs(o.hi - z.hi) < 1 or abs(o.lo - z.lo) < 1:
            rows.append(('提醒', '重疊區貼齊 OI 區一端，等同單邊訊號'))
    return '<table class="kv">' + ''.join(
        f'<tr><td>{escape(k)}</td><td>{escape(v)}</td></tr>' for k, v in rows) + '</table>'


# ------------------------------------------------------------------ 頁面
CSS = """
:root{--bg:#fff;--card:#fff;--fg:#1d1d1f;--mute:#6e6e73;--line:#e5e5ea;--grid:#d1d1d6}
@media (prefers-color-scheme:dark){:root{--bg:#000;--card:#1c1c1e;--fg:#f2f2f7;--mute:#a1a1a6;--line:#38383a;--grid:#48484a}}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 -apple-system,"PingFang TC","Noto Sans TC",sans-serif}
main{max-width:720px;margin:0 auto;padding:12px}
h1{font-size:20px;margin:8px 4px 4px}
h2{font-size:17px;margin:0 0 8px}
.sub{color:var(--mute);font-size:13px;margin:0 4px 12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px;margin-bottom:14px}
.legend{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:13px;margin-bottom:6px}
.legend i{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:5px;vertical-align:-1px}
.chart{width:100%;height:auto;display:block}
.chart text{fill:var(--fg)}
.axis,.small{font-size:10px;fill:var(--mute)!important}
.num{font-size:10.5px}
.period{font-size:13px;font-weight:700}
.big{font-size:15px;font-weight:700}
.inbar{font-size:11.5px;fill:#fff!important}
.settle{font-size:12px;font-weight:700;fill:#e5484d!important}
.note{font-size:11px;fill:var(--mute)!important}
.grid{stroke:var(--grid);stroke-dasharray:2 3}
.sep{stroke:var(--line)}
.ink{stroke:var(--fg)}
table{width:100%;border-collapse:collapse;font-size:13.5px;margin-top:10px}
td,th{padding:7px 3px;border-top:1px solid var(--line);text-align:right;white-space:nowrap}
.tbl{font-size:12.5px}
td:first-child,th:first-child{text-align:left}
.kv td:first-child{color:var(--mute)}
.ok{color:#2a9d83}.ng{color:#e5484d}.na{color:var(--mute)}
.sum td{font-weight:700}
.warn{background:#fff4d6;color:#7a5b00;border-radius:10px;padding:8px 10px;font-size:13px;margin:0 0 12px}
@media (prefers-color-scheme:dark){.warn{background:#3a2f00;color:#ffd666}}
.foot{color:var(--mute);font-size:12px}
.nav{display:flex;flex-wrap:wrap;gap:4px 12px;font-size:13px;margin:4px 4px 6px}
.nav a{color:#0a66c2;text-decoration:none}
.status{font-size:12px;color:var(--mute);margin:0 4px 10px}
.alert .dir{font-size:24px;font-weight:700;margin:2px 0}
.alert .dir.up{color:#e5484d}.alert .dir.down{color:#2a9d83}.alert .dir.flat{color:var(--mute)}
.alert .zone{font-size:17px;font-weight:600;margin:2px 0 6px}
.alert .chg{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:13px}
.alert .chg b.up{color:#e5484d}.alert .chg b.down{color:#2a9d83}
"""


NAV = ('<nav class="nav"><a href="../">← 台指期籌碼</a><a href="../rev/">月營收選股</a><a href="../brk/">電子股突破</a>'
       '<a href="../scr/">技術篩選</a><a href="../tri/">三角收斂</a><a href="#alert">移動提醒</a><a href="#lock">下一期</a><a href="#hist">歷史</a></nav>')


def _delta(name, v):
    cls = 'up' if v > 0 else 'down' if v < 0 else ''
    return f'<span>{escape(name)} <b class="{cls}">{v:+,.0f}</b></span>'


def zone_text(sh):
    """提醒區間的一行文字（網頁與推播共用）。"""
    z = sh.zone
    if sh.direction == 'up':
        return f'上看 {_fmt(z.lo)} ～ {_fmt(z.hi)}（Call 牆 {_fmt(sh.target)}）'
    if sh.direction == 'down':
        return f'下看 {_fmt(z.lo)} ～ {_fmt(z.hi)}（Put 牆 {_fmt(sh.target)}）'
    return f'區間 {_fmt(z.lo)} ～ {_fmt(z.hi)}'


def stats_text(st):
    if not st.n_next and not st.n_settle:
        return '過去尚無往上／往下的判斷紀錄'
    parts = []
    if st.n_next:
        parts.append(f'隔天方向一致 {st.hit_next}/{st.n_next}')
    if st.n_settle:
        parts.append(f'結算方向一致 {st.hit_settle}/{st.n_settle}、落在提醒區間 {st.in_zone}/{st.n_settle}')
    return '過去判斷：' + '；'.join(parts)


def alert_card(sh, st):
    """區間移動提醒卡片。"""
    if sh is None:
        return ''
    r = sh.today
    cls = sh.direction or 'flat'
    head = f'{escape(r.label)}（{r.expiry:%m/%d} 結算）· {r.trade_day:%m/%d} 比前一交易日'
    chg = ''
    if sh.prev is not None:
        chg = ('<div class="chg">' + _delta('Call 牆', sh.d_call) + _delta('Put 牆', sh.d_put)
               + _delta('Max Pain', sh.d_mp) + '</div>')
    exp = ''
    if r.expected is not None:
        exp = f'<p class="note">預期波動 {_fmt(r.expected.lo)} ～ {_fmt(r.expected.hi)}（收盤 ± 價平權利金）</p>'
    notes = ''.join(f'<p class="note">{escape(n)}</p>' for n in sh.notes)
    return (f'<section class="card alert" id="alert"><h2>區間移動提醒</h2>'
            f'<p class="note">{head}</p><div class="dir {cls}">{escape(sh.label)}</div>'
            f'<div class="zone">{escape(zone_text(sh))}</div>{chg}{exp}{notes}'
            f'<p class="note">{escape(stats_text(st))}。判斷：Call 牆、Put 牆、Max Pain 三項中至少兩項同向移動。'
            '命中率在五成上下時等於沒有預測力；僅供參考，不構成交易建議。</p></section>')


def render(history, lock, status, title='台指選擇權結算區間', alert=''):
    """history: 已結算的 Result list（含 settle）；lock: 最新一天的 Result；status: 狀態字串。"""
    legend = (f'<div class="legend"><span><i style="background:{C_OI}"></i>OI莊家獲利區</span>'
              f'<span><i style="background:{C_FLOW}"></i>內外盤獲利區</span>'
              f'<span><i style="background:{C_OVER}"></i>重疊區</span>'
              f'<span><i style="background:{C_SETTLE}"></i>實際結算</span></div>')
    lock_html = '<p class="note">尚無資料</p>'
    sub = ''
    if lock is not None:
        sub = (f'{lock.trade_day:%Y/%m/%d} 盤後計算 · 下一期 {escape(lock.label)}'
               f'（{lock.expiry:%m/%d} 結算）')
        lock_html = (f'<h2>下一期結算模型 · {escape(lock.label)}</h2>{lock_svg(lock)}{lock_table(lock)}'
                     + ''.join(f'<p class="note">{escape(n)}</p>' for n in lock.notes))
    hist_html = '<p class="note">累積中：每期結算後加入</p>'
    if history:
        hist_html = (f'{legend}{history_svg(history)}{history_table(history)}'
                     '<p class="foot">每期用結算日前一個交易日的盤後資料計算。✗ 後的數字為結算價距區間邊緣的點數。</p>')
    return f"""<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)}</title>
<style>{CSS}</style></head><body><main>
{NAV}
<h1>{escape(title)}</h1>
<p class="sub">{sub}</p>
<p class="status">{escape(status)}</p>
{alert}
<section class="card" id="lock">{lock_html}</section>
<section class="card" id="hist"><h2>近 {len(history)} 期雙模型籌碼重疊比較</h2>{hist_html}</section>
<section class="card foot">
<b>計算方式（每期只用前一個交易日的盤後資料）</b><br>
OI 莊家獲利區：前日期貨收盤下方 {NEAR_TXT} 點內 Put 最大 OI 履約價 − 其結算價 ～ 上方 {NEAR_TXT} 點內 Call 最大 OI 履約價 + 其結算價（賣方損益兩平）。中心為 Max Pain。<br>
內外盤獲利區：期貨逐筆以 tick rule 分內外盤，依「價格方向 × 內外盤力道 × 期貨 OI 增減」四種情境，
新多 [外盤均價, Call 牆]、空單回補 [外盤均價, Max Pain 或當日高]、新空 [Put 牆, 內盤均價]、多單停損 [Max Pain 或當日低, 內盤均價]，方向不一致時取當日高低。<br>
重疊區：兩區交集；縮減 = 1 − 重疊寬 ÷ OI 寬。預期波動區間：前日收盤 ± 價平 Call + Put 結算價。<br>
資料：期交所選擇權／期貨每日行情、期貨逐筆（只保留約 30 個交易日）、選擇權最後結算價。僅供研究，不構成交易建議。
</section></main></body></html>"""
