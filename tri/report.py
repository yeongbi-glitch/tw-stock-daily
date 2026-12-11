"""Phone page for 收斂三角: pattern list, K-line chart with the trend lines, and the breakout follow-up.

The page is static: index.html loads data.json (written by tri/main.py) and draws the charts with
TradingView Lightweight Charts (Apache-2.0, loaded from jsDelivr; the TradingView logo on the chart
is the attribution the licence asks for). The breakout follow-up table is rendered here in Python.
"""
from html import escape

from rev.report import link

LWC_URL = 'https://cdn.jsdelivr.net/npm/lightweight-charts@5.3.0/dist/lightweight-charts.standalone.production.js'
SIGNAL_ROWS_SHOWN = 40


def isnum(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def signed(v, d=2):
    if not isnum(v):
        return '–'
    cls = 'up' if v > 0 else ('down' if v < 0 else '')
    return f'<span class="{cls}">{v:+.{d}f}</span>'


def num(v, d=2):
    return '–' if not isnum(v) else f'{v:,.{d}f}'


def stats(rows, n, up_only=False):
    """Per direction over finished breakouts: count, mean D1..Dn %, % reaching 保守目標 / 失效 first."""
    out = []
    directions = (('up', '向上突破'),) if up_only else (('up', '向上突破'), ('down', '向下突破'))
    for direction, label in directions:
        done = [r for r in rows if r.get('方向') == direction and (r.get('追蹤天數') or 0) >= n]
        if not done:
            out.append(f'<tr><td>{label}</td><td class="num">0</td>' + '<td class="num">–</td>' * (n + 3) + '</tr>')
            continue
        cells = ''
        for k in range(1, n + 1):
            vals = [r[f'D{k}%'] for r in done if isnum(r.get(f'D{k}%'))]
            cells += f'<td class="num">{signed(sum(vals) / len(vals)) if vals else "–"}</td>'
        first = [str(r.get('先到') or '') for r in done]
        pct = lambda key: f'{sum(1 for f in first if f.startswith(key)) / len(done) * 100:.0f}%'
        out.append(f'<tr><td>{label}</td><td class="num">{len(done)}</td>{cells}'
                   f'<td class="num">{pct("目標")}</td><td class="num">{pct("失效")}</td>'
                   f'<td class="num">{pct("都沒有")}</td></tr>')
    head = ('<tr><th>方向</th><th class="num">樣本</th>' + ''.join(f'<th class="num">D{k}%</th>' for k in range(1, n + 1))
            + '<th class="num">先到保守目標</th><th class="num">先到失效</th><th class="num">都沒有</th></tr>')
    return f'<div class="scroll"><table>{head}{"".join(out)}</table></div>'


def signal_table(rows, n):
    if not rows:
        return '<p class="note">還沒有突破紀錄。每天偵測到新的突破就會記下來，之後追蹤 D1～D{}。</p>'.format(n)
    head = ('<tr><th>突破日</th><th>代號</th><th>名稱</th><th>週期</th><th>類型</th><th>方向</th>'
            '<th class="num">收盤</th><th class="num">保守目標</th><th class="num">失效價</th>'
            + ''.join(f'<th class="num">D{k}%</th>' for k in range(1, n + 1)) + '<th>先到</th></tr>')
    body = ''
    tf = {'1d': '日', '1w': '週'}
    kind = {'ascending': '上升', 'descending': '下降', 'symmetrical': '對稱', 'ihs': '頭肩底'}
    for r in rows[:SIGNAL_ROWS_SHOWN]:
        up = r.get('方向') == 'up'
        first = escape(str(r.get('先到') or '·'))
        cls = 'up' if first.startswith('目標') else ('down' if first.startswith('失效') else '')
        body += ('<tr>' f'<td>{escape(r["日期"][5:])}</td><td>{link(r["代號"])}</td><td>{escape(r.get("名稱") or "")}</td>'
                 f'<td>{tf.get(r.get("週期"), "")}</td><td>{kind.get(r.get("類型"), "")}</td>'
                 f'<td class="{"up" if up else "down"}">{"↑" if up else "↓"}</td>'
                 f'<td class="num">{num(r.get("收盤"))}</td><td class="num">{num(r.get("保守目標"))}</td>'
                 f'<td class="num">{num(r.get("失效價"))}</td>'
                 + ''.join(f'<td class="num">{signed(r.get(f"D{k}%"))}</td>' for k in range(1, n + 1))
                 + f'<td class="{cls}">{first}</td></tr>')
    return f'<div class="scroll"><table>{head}{body}</table></div>'


def render(signal_rows, cfg, hs_rows=None):
    n = cfg['追蹤天數']
    hs_rows = hs_rows or []
    html = PAGE
    for key, value in (('__LWC__', LWC_URL), ('__STATS__', stats(signal_rows, n)),
                       ('__SIGNALS__', signal_table(signal_rows, n)), ('__N__', str(n)),
                       ('__HS_STATS__', stats(hs_rows, n, up_only=True)),
                       ('__HS_SIGNALS__', signal_table(hs_rows, n)),
                       ('__MIN_LOTS__', str(cfg['最低均量_張'])), ('__MIN_PRICE__', f'{cfg["最低股價"]:g}')):
        html = html.replace(key, value)
    return html


PAGE = r'''<!DOCTYPE html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>電子股收斂三角／頭肩底</title>
<style>
 :root { --up:#c62828; --down:#2e7d32; --line:#e3e3e3; --muted:#6b6b6b; --res:#d84315; --sup:#1565c0; }
 * { box-sizing:border-box; }
 body { margin:0; font-family:-apple-system,"PingFang TC","Microsoft JhengHei","Noto Sans TC",sans-serif;
        color:#1d1d1f; background:#fafafa; line-height:1.45; }
 main { max-width:860px; margin:0 auto; padding:14px 12px 40px; }
 nav a { margin-right:14px; font-size:13px; }
 h1 { font-size:18px; margin:10px 0 2px; } h2 { font-size:16px; margin:24px 0 8px; } h3 { font-size:14px; margin:18px 0 6px; }
 .muted, .note { color:var(--muted); font-size:12px; }
 .status { background:#fff; border:1px solid var(--line); border-radius:10px; padding:10px 12px; font-size:12px; margin-top:8px; }
 .status.fail { border-color:#e57373; background:#fdecea; }
 .filters { display:flex; flex-wrap:wrap; gap:6px; margin:10px 0; }
 .facet { display:flex; align-items:center; gap:8px; margin:6px 0; flex-wrap:wrap; }
 .facet .fl { font-size:12px; color:var(--muted); width:2.6em; flex:0 0 auto; }
 .fchips { display:flex; gap:6px; flex-wrap:wrap; flex:1 1 auto; }
 .fchips button { font-size:12px; padding:4px 10px; border:1px solid var(--line); background:#fff; border-radius:14px; color:#1d1d1f; }
 .fchips button b { font-weight:600; margin-left:4px; color:var(--muted); }
 .fchips button[aria-pressed="true"] { background:#1d1d1f; color:#fff; border-color:#1d1d1f; }
 .fchips button[aria-pressed="true"] b { color:#fff; }
 .fchips button:disabled { opacity:.45; }
 .total { font-size:13px; margin:8px 2px 4px; }
 .filters select, .filters input { font-size:13px; padding:5px 8px; border:1px solid var(--line); border-radius:8px; background:#fff; }
 .filters input { flex:1 1 120px; }
 .card { display:block; background:#fff; border:1px solid var(--line); border-radius:10px; padding:9px 12px; margin:6px 0;
         color:inherit; text-decoration:none; }
 .card .top { display:flex; gap:8px; align-items:baseline; flex-wrap:wrap; }
 .card .nm { font-weight:600; flex:1 1 auto; } .card .sc { font-weight:700; font-variant-numeric:tabular-nums; }
 .card .sub { font-size:12px; color:var(--muted); margin-top:2px; }
 .chip { font-size:11px; padding:1px 7px; border-radius:8px; background:#eceff1; color:#455a64; white-space:nowrap; }
 .chip.bu { background:#fdecea; color:var(--up); } .chip.bd { background:#e8f5e9; color:var(--down); }
 .chip.fm { background:#fff4e5; color:#b26a00; }
 table { border-collapse:collapse; background:#fff; font-size:12px; width:100%; }
 th, td { padding:5px 7px; border-bottom:1px solid var(--line); text-align:left; white-space:nowrap; }
 th { background:#f3f3f3; color:var(--muted); font-weight:600; }
 .num { text-align:right; font-variant-numeric:tabular-nums; }
 .scroll { overflow-x:auto; -webkit-overflow-scrolling:touch; border:1px solid var(--line); border-radius:10px; margin-bottom:8px; }
 .up { color:var(--up); } .down { color:var(--down); }
 a { color:#1565c0; text-decoration:none; }
 #chart { height:380px; background:#fff; border:1px solid var(--line); border-radius:10px; overflow:hidden; }
 .pin { background:#fff; border:1px solid var(--line); border-radius:10px; padding:8px 10px 10px; margin:8px 0; }
 .pin .head { display:flex; align-items:center; gap:8px; flex-wrap:wrap; margin-bottom:6px; }
 .pin .head b { font-size:15px; flex:1 1 auto; }
 .pin .tfs button { font-size:12px; padding:3px 10px; border:1px solid var(--line); background:#fff; border-radius:12px; }
 .pin .tfs button[aria-pressed="true"] { background:#1d1d1f; color:#fff; border-color:#1d1d1f; }
 .pin .pchart { height:200px; }
 .jump { display:flex; flex-wrap:wrap; gap:6px; align-items:center; background:#fff; border:1px solid var(--line);
         border-radius:10px; padding:8px 10px; margin:8px 0; font-size:13px; }
 .jump b { margin-right:4px; }
 .jump button { font-size:12px; padding:4px 10px; border:1px solid var(--line); background:#fff; border-radius:14px; color:#1d1d1f; }
 .jump button.go { background:#1d1d1f; color:#fff; border-color:#1d1d1f; margin-left:auto; }
 .pin .psum { font-size:12px; color:#333; margin-top:6px; }
 .legend { display:flex; flex-wrap:wrap; gap:4px 12px; font-size:12px; color:var(--muted); margin:6px 2px; }
 .legend i { display:inline-block; width:14px; height:3px; vertical-align:middle; margin-right:4px; }
 .legend i.dash { height:0; border-top:2px dashed; }
 .summary { background:#fff; border:1px solid var(--line); border-radius:10px; padding:10px 12px; font-size:13px; }
 dl.facts { display:grid; grid-template-columns:max-content 1fr; gap:4px 14px; background:#fff; border:1px solid var(--line);
            border-radius:10px; padding:10px 12px; margin:0; font-size:13px; }
 dl.facts dt { color:var(--muted); } dl.facts dd { margin:0; font-variant-numeric:tabular-nums; }
 .bars { background:#fff; border:1px solid var(--line); border-radius:10px; padding:8px 12px; }
 .bar { display:grid; grid-template-columns:7em 1fr 4.5em; gap:8px; align-items:center; font-size:12px; margin:5px 0; }
 .bar .track { height:8px; background:#eee; border-radius:4px; overflow:hidden; }
 .bar .fill { height:100%; background:#5c6bc0; }
 .back { display:inline-block; margin:6px 0; font-size:13px; }
 .modes { display:flex; gap:6px; margin:10px 0 4px; }
 .modes button { flex:1 1 0; font-size:14px; padding:7px 10px; border:1px solid var(--line); background:#fff; border-radius:10px; color:#1d1d1f; }
 .modes button[aria-pressed="true"] { background:#1d1d1f; color:#fff; border-color:#1d1d1f; font-weight:600; }
 .chip.wl { background:#e3f2fd; color:#1565c0; }
 table.checks td.ok { color:var(--down); } table.checks td.ng { color:var(--up); }
 .prov { color:#b26a00; font-size:11px; }
 [hidden] { display:none !important; }
</style>
<script src="__LWC__" crossorigin="anonymous"></script>
</head><body><main>
<nav><a href="../">← 台指期籌碼</a><a href="../rev/">月營收選股</a><a href="../brk/">電子股突破</a><a href="../scr/">技術篩選</a><a href="../opz/">結算區間</a><a href="#track">突破追蹤</a></nav>
<h1>電子股收斂三角／頭肩底</h1>
<div class="muted" id="updated">讀取中…</div>
<div class="modes" id="modes"><button type="button" data-mode="tri" aria-pressed="true">三角收斂</button><button type="button" data-mode="hs" aria-pressed="false">頭肩底</button></div>

<section id="list-view">
 <div class="jump" id="jump"></div>
 <div id="pins"></div>
 <div class="status" id="status"></div>
 <div id="tri-part">
 <p class="note">阻力線（連高點）和支撐線（連低點）往右收斂。日線＋週線，範圍是上市櫃電子股（前 20 日均量 ≥ __MIN_LOTS__ 張、股價 ≥ __MIN_PRICE__）。
 方向以實際突破為準：統計上下降三角也有一半以上是向上突破。點一檔看 K 線圖。</p>
 <div id="filters"></div>
 <div class="facet"><span class="fl">狀態</span><div class="fchips" data-key="狀態"></div></div>
 <div class="facet"><span class="fl">類型</span><div class="fchips" data-key="類型"></div></div>
 <div class="facet"><span class="fl">週期</span><div class="fchips" data-key="週期"></div></div>
 <div class="facet"><span class="fl">排序</span>
  <div class="filters" style="margin:0;flex:1 1 auto">
   <select id="f-sort">
    <option value="score">分數高到低</option><option value="fit">貼線程度高到低</option>
    <option value="near">離趨勢線最近</option><option value="breakout">最新突破</option>
    <option value="apex">最接近頂點</option><option value="high52">最接近 52 週高點</option>
    <option value="code">代號</option></select>
   <input id="f-q" type="search" placeholder="代號或名稱">
  </div>
 </div>
 <div class="total" id="total"></div>
 <div id="list"></div>

 <h2 id="track">突破後追蹤（D1～D__N__）</h2>
 <div class="note">每天偵測到的新突破都會記下來。收盤是突破那根 K 線的收盤；先到＝D1～D__N__ 先碰到保守目標（看當日最高／最低價）還是失效價（看收盤）。向下突破的漲跌% 是負的才符合預期。</div>
 __STATS__
 __SIGNALS__
 <p class="note">下載：<a href="signals.csv">signals.csv</a>、<a href="data.json">data.json</a>。型態偵測工具，不是投資建議。</p>
 </div>

 <div id="hs-part" hidden>
 <p class="note">頭肩底：左肩（LS）、頸線點（N1）、頭（H）、頸線點（N2）、右肩（RS）五個點，頸線連 N1 和 N2。
 日線＋週線，範圍同上。右肩形成中＝N2 之後的最低點暫定為右肩；右肩已確認＝右肩右邊已有幾根 K 線的低點都比它高；已突破＝右肩確認後有 K 線最高價穿過頸線。點一檔看 K 線圖。</p>
 <div id="hs-filters"></div>
 <div class="facet"><span class="fl">狀態</span><div class="fchips" data-key="狀態"></div></div>
 <div class="facet"><span class="fl" style="width:4.2em">頸線斜率</span><div class="fchips" data-key="頸線趨勢"></div></div>
 <div class="facet"><span class="fl">週期</span><div class="fchips" data-key="週期"></div></div>
 <div class="facet"><span class="fl">排序</span>
  <div class="filters" style="margin:0;flex:1 1 auto">
   <select id="h-sort">
    <option value="score">分數高到低</option><option value="shape">形狀分高到低</option>
    <option value="dist">離頸線最近</option><option value="recent">最新訊號</option>
    <option value="high52">接近 52 週高點</option><option value="name">名稱</option></select>
   <input id="h-q" type="search" placeholder="代號或名稱">
  </div>
 </div>
 <div class="total" id="h-total"></div>
 <div id="h-list"></div>

 <h2 id="h-track">頭肩底突破後追蹤（D1～D__N__）</h2>
 <div class="note">每天偵測到的新突破（已突破）都會記下來。先到＝D1～D__N__ 先碰到 TP1（看當日最高價）還是失效價＝頭部低點（看收盤）。</div>
 __HS_STATS__
 __HS_SIGNALS__
 <p class="note">下載：<a href="hs_signals.csv">hs_signals.csv</a>、<a href="hs.json">hs.json</a>。型態偵測工具，不是投資建議。</p>
 </div>
</section>

<section id="detail-view" hidden>
 <a class="back" href="#">← 回清單</a>
 <h2 id="d-title" style="margin-top:4px"></h2>
 <div id="chart"></div>
 <div class="legend" id="legend-tri">
  <span><i style="background:var(--res)"></i>阻力線</span><span><i style="background:var(--sup)"></i>支撐線</span>
  <span>● 觸碰點</span><span><i class="dash" style="border-color:#ef6c00"></i>保守目標</span>
  <span><i class="dash" style="border-color:#c62828"></i>目標價</span><span><i class="dash" style="border-color:#616161"></i>失效價</span>
 </div>
 <div class="legend" id="legend-hs" hidden>
  <span><i style="background:#6a1b9a"></i>頸線</span><span>LS 左肩・N1/N2 頸線點・H 頭・RS 右肩</span>
  <span><i class="dash" style="border-color:#ef6c00"></i>TP1</span><span><i class="dash" style="border-color:#c62828"></i>TP2</span>
  <span><i class="dash" style="border-color:#616161"></i>失效價（頭部低點）</span>
 </div>
 <p class="summary" id="d-summary"></p>
 <div id="d-body"></div>
</section>
</main>
<script>
"use strict";
var DATA = null, HS = { results: [] }, MODE = "tri", charts = [], pinTf = {};
var TF = { "1d": "日線", "1w": "週線" };
var STATUS_CHIP = { forming: "fm", breakout_up: "bu", breakout_down: "bd", trend: "" };
var PARTS = [["觸碰次數", 20], ["貼線程度", 15], ["收斂程度", 20], ["型態填滿", 15], ["突破／接近突破", 20], ["類型明確", 10]];

function $(id) { return document.getElementById(id); }
function esc(s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
  return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
function px(v) { return v == null ? "–" : Number(v).toLocaleString("zh-TW", { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }
function pct(v, d) { return v == null ? "–" : (v * 100).toFixed(d == null ? 0 : d) + "%"; }
function spct(v) { return v == null ? "–" : (v >= 0 ? "+" : "") + (v * 100).toFixed(2) + "%"; }
function day(s) { return s ? s.slice(5).replace("-", "/") : "–"; }

function slopeText(p) { return p == null ? "" : "每根 " + (p >= 0 ? "+" : "") + p.toFixed(2) + "%"; }

function summary(r) {
  if (!r["狀態"]) return "目前沒有收斂三角。最新收盤 " + px(r["目前價"]) + "（" + r["最後K線"] + "）。";
  if (r["狀態"] === "trend") {
    var where = r["突破壓力"] ? "收盤已站上壓力線。" : (r["跌破支撐"] ? "收盤已跌破支撐線。" : "");
    return "目前沒有收斂三角，畫的是近期趨勢線（" + r["類型名稱"] + "）。壓力線 " + px(r["目前阻力"]) + "（" + spct(r["距阻力"]) +
      "，" + slopeText(r["阻力每根%"]) + "）、支撐線 " + px(r["目前支撐"]) + "（" + spct(r["距支撐"]) + "，" +
      slopeText(r["支撐每根%"]) + "）。最新收盤 " + px(r["目前價"]) + "（" + r["最後K線"] + "）。" + where;
  }
  var touch = "阻力線 " + r["阻力觸碰"] + " 次、支撐線 " + r["支撐觸碰"] + " 次觸碰";
  var close = "最新收盤 " + px(r["目前價"]) + "。";
  if (r["狀態"] !== "forming") {
    return r["類型名稱"] + "，" + day(r["突破日"]) + " 那根 K 線收盤" + (r["狀態"] === "breakout_up" ? "站上阻力線" : "跌破支撐線") +
      "（" + r["狀態名稱"] + "），到現在過了 " + r["突破後根數"] + " 根。" + touch + "，突破時已走到頂點的 " + pct(r["收斂進度"]) + "。" + close;
  }
  return r["類型名稱"] + "，收斂中：" + touch + "，已走到頂點的 " + pct(r["目前收斂進度"]) + (r["接近頂點"] ? "（接近頂點）" : "") +
    "。" + close + "距阻力線 " + spct(r["距阻力"]) + "、距支撐線 " + spct(r["距支撐"]) + "。";
}

// facets: [key in a record, [value, label]...]; "" = 全部
var FACETS = {
  "狀態": [["", "全部"], ["forming", "收斂中"], ["breakout_up", "向上突破"], ["breakout_down", "向下突破"]],
  "類型": [["", "全部"], ["descending", "下降三角"], ["symmetrical", "對稱三角"], ["ascending", "上升三角"]],
  "週期": [["", "全部"], ["1d", "日線"], ["1w", "週線"]]
};
var FILTER = { "狀態": "", "類型": "", "週期": "" };

function matchSearch(r) {
  var q = $("f-q").value.trim();
  return !q || r["代號"].indexOf(q) >= 0 || (r["名稱"] || "").indexOf(q) >= 0;
}

function matches(r, skip) {
  return Object.keys(FILTER).every(function (k) { return k === skip || !FILTER[k] || r[k] === FILTER[k]; }) && matchSearch(r);
}

function nearLine(r) {            // distance to the nearer line; breakouts go last
  if (r["狀態"] !== "forming") return 9;
  return Math.min(Math.abs(r["距阻力"]), Math.abs(r["距支撐"]));
}

function facetsView() {
  var all = DATA.results || [];
  Array.prototype.forEach.call(document.querySelectorAll("#tri-part .fchips"), function (box) {
    var key = box.getAttribute("data-key");
    var pool = all.filter(function (r) { return matches(r, key); });   // counts follow the other filters
    box.innerHTML = FACETS[key].map(function (o) {
      var n = o[0] ? pool.filter(function (r) { return r[key] === o[0]; }).length : pool.length;
      return '<button type="button" data-key="' + key + '" data-val="' + o[0] + '" aria-pressed="' + (FILTER[key] === o[0]) + '"' +
        (n === 0 && FILTER[key] !== o[0] ? " disabled" : "") + ">" + o[1] + "<b>" + n + "</b></button>";
    }).join("");
  });
}

function jumpView() {             // a short bar above the pinned charts: counts + jump to the filters
  if (MODE === "hs") { hsJumpView(); return; }
  var all = DATA.results || [];
  var n = function (k) { return all.filter(function (r) { return r["狀態"] === k; }).length; };
  $("jump").innerHTML = "<b>個股三角 " + all.length + " 個</b>" +
    '<button type="button" data-jump="forming">收斂中 ' + n("forming") + "</button>" +
    '<button type="button" data-jump="breakout_up">向上突破 ' + n("breakout_up") + "</button>" +
    '<button type="button" data-jump="breakout_down">向下突破 ' + n("breakout_down") + "</button>" +
    '<button type="button" class="go" data-jump="">篩選 ↓</button>';
}

function listView() {
  var sort = $("f-sort").value;
  jumpView();
  facetsView();
  var rows = (DATA.results || []).filter(function (r) { return matches(r, null); });
  rows.sort(function (a, b) {
    if (sort === "fit") return b["分數拆解"]["貼線程度"] - a["分數拆解"]["貼線程度"] || b["分數"] - a["分數"];
    if (sort === "near") return nearLine(a) - nearLine(b) || b["分數"] - a["分數"];
    if (sort === "apex") return b["目前收斂進度"] - a["目前收斂進度"];
    if (sort === "breakout") return (b["突破日"] || "").localeCompare(a["突破日"] || "") || b["分數"] - a["分數"];
    if (sort === "high52") return (b["距52週高"] == null ? -9 : b["距52週高"]) - (a["距52週高"] == null ? -9 : a["距52週高"]);
    if (sort === "code") return a["代號"].localeCompare(b["代號"]);
    return b["分數"] - a["分數"];
  });
  $("total").textContent = "共 " + rows.length + " 個型態" + (rows.length !== (DATA.results || []).length ? "（全部 " + DATA.results.length + " 個）" : "");
  $("list").innerHTML = rows.length ? rows.map(function (r) {
    var sub = r["狀態"] === "forming"
      ? "收斂 " + pct(r["目前收斂進度"]) + "・距阻力 " + spct(r["距阻力"]) + "・距支撐 " + spct(r["距支撐"])
      : day(r["突破日"]) + " 突破・保守目標 " + px(r["保守目標"]) + "・失效 " + px(r["失效價"]);
    if (sort === "high52" && r["距52週高"] != null) sub += "・距 52 週高 " + spct(r["距52週高"]);
    return '<a class="card" href="#p=' + esc(r.id) + '"><div class="top"><span class="nm">' + esc(r["代號"]) + " " + esc(r["名稱"]) +
      '</span><span class="chip">' + TF[r["週期"]] + '</span><span class="chip">' + esc(r["類型名稱"]) +
      '</span><span class="chip ' + STATUS_CHIP[r["狀態"]] + '">' + esc(r["狀態名稱"]) + '</span><span class="sc">' +
      r["分數"].toFixed(1) + '</span></div><div class="sub">收盤 ' + px(r["目前價"]) + "・" + sub + "</div></a>";
  }).join("") : '<p class="note">沒有符合條件的型態。</p>';
}

function clearCharts() { charts.forEach(function (c) { c.remove(); }); charts = []; }

function drawChart(el, r) {
  el.innerHTML = "";
  if (!window.LightweightCharts) { el.innerHTML = '<p class="note" style="padding:12px">圖表元件載入失敗，請重新整理。</p>'; return; }
  var LC = window.LightweightCharts;
  var chart = LC.createChart(el, {
    autoSize: true,
    layout: { background: { color: "#ffffff" }, textColor: "#333", fontSize: 11 },
    grid: { vertLines: { color: "#f2f2f2" }, horzLines: { color: "#f2f2f2" } },
    rightPriceScale: { borderVisible: false },
    timeScale: { borderVisible: false, rightOffset: 2 },
    localization: { locale: "zh-TW" }
  });
  var candles = chart.addSeries(LC.CandlestickSeries, {
    upColor: "#c62828", downColor: "#2e7d32", borderVisible: false, wickUpColor: "#c62828", wickDownColor: "#2e7d32",
    priceLineVisible: false, lastValueVisible: true,
    priceFormat: r["目前價"] >= 1000 ? { type: "price", precision: 0, minMove: 1 } : { type: "price", precision: 2, minMove: 0.01 }
  });
  var data = r.bars.map(function (b) { return { time: b[0], open: b[1], high: b[2], low: b[3], close: b[4] }; });
  r["未來K線"].forEach(function (t) { data.push({ time: t }); });           // empty slots up to the apex
  candles.setData(data);
  if (r.bars.some(function (b) { return b[5] > 0; })) {              // 加權指數 has no volume
    var vol = chart.addSeries(LC.HistogramSeries, { priceFormat: { type: "volume" }, priceScaleId: "vol",
      priceLineVisible: false, lastValueVisible: false });
    chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    vol.setData(r.bars.map(function (b) { return { time: b[0], value: b[5], color: b[4] >= b[1] ? "rgba(198,40,40,.35)" : "rgba(46,125,50,.35)" }; }));
  }
  charts.push(chart);
  if (!r["狀態"]) { chart.timeScale().fitContent(); return; }      // nothing found: K lines only
  var trend = r["狀態"] === "trend";                                 // recent trend lines: dashed, no targets
  function line(points, color) {
    var s = chart.addSeries(LC.LineSeries, { color: color, lineWidth: 2, lineStyle: trend ? 2 : 0,
      priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, pointMarkersVisible: false });
    s.setData(points.map(function (p) { return { time: p[0], value: p[1] }; }));
  }
  line(r["阻力線"], "#d84315");
  line(r["支撐線"], "#1565c0");
  var marks = r["觸碰"].map(function (t) {
    return { time: t[0], position: t[2] === "resistance" ? "aboveBar" : "belowBar", shape: "circle", size: 0.7,
      color: t[2] === "resistance" ? "#d84315" : "#1565c0" };
  });
  if (r["突破"]) {
    var up = r["狀態"] === "breakout_up";
    marks.push({ time: r["突破"][0], position: up ? "belowBar" : "aboveBar", shape: up ? "arrowUp" : "arrowDown",
      color: up ? "#c62828" : "#2e7d32", text: "突破" });
  }
  marks.sort(function (a, b) { return a.time < b.time ? -1 : a.time > b.time ? 1 : 0; });
  LC.createSeriesMarkers(candles, marks);
  if (trend) { chart.timeScale().fitContent(); return; }
  candles.createPriceLine({ price: r["保守目標"], color: "#ef6c00", lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "保守目標" });
  candles.createPriceLine({ price: r["目標價"], color: "#c62828", lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "目標" });
  candles.createPriceLine({ price: r["失效價"], color: "#616161", lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "失效" });
  chart.timeScale().fitContent();
}

function scoreBar(label, value, max) {
  var v = value == null ? 0 : value;
  return '<div class="bar"><span>' + label + '</span><span class="track"><span class="fill" style="display:block;width:' +
    Math.max(0, Math.min(100, v / max * 100)).toFixed(1) + '%"></span></span><span class="num">' + v.toFixed(1) + " / " + max + "</span></div>";
}

function allRecords() {
  var out = (DATA.results || []).slice();
  (DATA.pinned || []).forEach(function (p) { ["1d", "1w"].forEach(function (tf) { if (p[tf]) out.push(p[tf]); }); });
  return out;
}

function tvSymbol(r) {
  if (r["代號"] === "TAIEX") return "TWSE:TAIEX";
  if (r["代號"] === "TX") return "TAIFEX:TXF1!";
  return (r["市場"] === "TPEX" ? "TPEX:" : "TWSE:") + r["代號"];
}

function pinsView() {
  var pins = DATA.pinned || [];
  $("pins").innerHTML = pins.map(function (p, i) {
    var tf = pinTf[p["代號"]] || "1d";
    var r = p[tf] || p["1d"];
    var chip = r["狀態"] ? ' <span class="chip">' + esc(r["類型名稱"]) + '</span> <span class="chip ' + STATUS_CHIP[r["狀態"]] + '">' +
      esc(r["狀態名稱"]) + "</span>" : "";
    var more = r["狀態"] && r["狀態"] !== "trend" ? ' <a href="#p=' + esc(r.id) + '">看詳細 →</a>' : "";
    return '<div class="pin"><div class="head"><b>' + esc(p["名稱"]) + chip + '</b><span class="tfs">' +
      ["1d", "1w"].map(function (t) {
        return '<button type="button" data-code="' + esc(p["代號"]) + '" data-tf="' + t + '" aria-pressed="' + (t === tf) + '">' + TF[t] + "</button>";
      }).join(" ") + '</span></div><div class="pchart" id="pin-' + i + '"></div><div class="psum">' + esc(summary(r)) +
      more + "</div></div>";
  }).join("");
  pins.forEach(function (p, i) { drawChart($("pin-" + i), p[pinTf[p["代號"]] || "1d"] || p["1d"]); });
}

function detailView(id) {
  var r = allRecords().filter(function (x) { return x.id === id; })[0];
  if (!r) { location.hash = ""; return; }
  var up = r["目標方向"] === "up";
  var est = r["目標為預估"] ? "（預估）" : "";
  var tv = tvSymbol(r);
  $("d-title").innerHTML = esc(r["代號"] + " " + r["名稱"]) + ' <span class="chip">' + TF[r["週期"]] + '</span> <span class="chip">' +
    esc(r["類型名稱"]) + '</span> <span class="chip ' + STATUS_CHIP[r["狀態"]] + '">' + esc(r["狀態名稱"]) + "</span> " +
    '<span style="font-size:13px">分數 ' + r["分數"].toFixed(1) + '</span> <a style="font-size:12px" target="_blank" rel="noopener" ' +
    'href="https://www.tradingview.com/chart/?symbol=' + encodeURIComponent(tv) + '">TradingView ↗</a>';
  $("d-summary").textContent = summary(r);
  var touches = r["觸碰"].map(function (t) {
    return "<tr><td>" + (t[2] === "resistance" ? '<span style="color:#d84315">阻力</span>' : '<span style="color:#1565c0">支撐</span>') +
      "</td><td>" + t[0] + '</td><td class="num">' + px(t[1]) + "</td></tr>";
  }).join("");
  $("d-body").innerHTML =
    "<h3>目標與失效</h3><dl class=\"facts\">" +
    "<dt>" + (r["目標為預估"] ? "預估突破價（目前" + (up ? "阻力線" : "支撐線") + "）" : "突破價（突破那根的" + (up ? "阻力線" : "支撐線") + "價）") + "</dt><dd>" + px(r["突破價"]) + "</dd>" +
    "<dt>目標價" + est + "</dt><dd>" + px(r["目標價"]) + "</dd>" +
    "<dt>保守目標" + est + "</dt><dd>" + px(r["保守目標"]) + "</dd>" +
    "<dt>失效價</dt><dd>" + px(r["失效價"]) + "</dd></dl>" +
    '<p class="note">目標價＝突破價' + (up ? "＋" : "−") + "三角形高度 " + px(r["高度"]) + "（" + (up ? "向上" : "向下") +
    (r["目標為預估"] ? "；還沒突破，依" + (r["類型"] === "symmetrical" ? "較常見的向上方向" : "型態偏向") + "預估" : "") +
    "）；保守目標＝高度 × " + pct(r["達標率"]) + "（Bulkowski 統計的" + esc(r["類型名稱"]) + (up ? "向上" : "向下") +
    "突破達標比例，美股日線，僅供參考）。失效價：" + esc(r["失效說明"]) + "，就不成立。</p>" +
    "<h3>量測</h3><dl class=\"facts\">" +
    "<dt>類型</dt><dd>" + esc(r["類型名稱"]) + "</dd>" +
    "<dt>觸碰次數</dt><dd>阻力 " + r["阻力觸碰"] + "／支撐 " + r["支撐觸碰"] + "</dd>" +
    "<dt>收斂進度（到頂點）</dt><dd>" + pct(r["收斂進度"]) + (r["接近頂點"] ? "（接近頂點）" : "") + "</dd>" +
    "<dt>起點寬度</dt><dd>" + pct(r["起點寬度%"], 1) + "</dd>" +
    "<dt>型態長度</dt><dd>" + r["型態根數"] + " 根（" + day(r["起點"]) + " 起）</dd>" +
    "<dt>頂點</dt><dd>" + r["頂點"] + (r["頂點在幾根後"] > 0 ? "（約 " + Math.round(r["頂點在幾根後"]) + " 根後）" : "") + "</dd>" +
    "<dt>目前價</dt><dd>" + px(r["目前價"]) + "</dd>" +
    (r["52週高點"] != null ? "<dt>52 週高點</dt><dd>" + px(r["52週高點"]) + "（" + spct(r["距52週高"]) + "）</dd>" : "") +
    "<dt>目前阻力線價</dt><dd>" + px(r["目前阻力"]) + "（" + spct(r["距阻力"]) + "）</dd>" +
    "<dt>目前支撐線價</dt><dd>" + px(r["目前支撐"]) + "（" + spct(r["距支撐"]) + "）</dd>" +
    "<dt>最後一根 K 線</dt><dd>" + r["最後K線"] + (r["週期"] === "1w" ? "（當週）" : "") + "</dd></dl>" +
    (r["類型"] === "descending" ? '<p class="note">下降三角傳統上偏空，但 Bulkowski 的統計裡有一半以上向上突破；方向請以實際突破為準。</p>' : "") +
    "<h3>分數拆解</h3><div class=\"bars\">" + PARTS.map(function (p) { return scoreBar(p[0], r["分數拆解"][p[0]], p[1]); }).join("") + "</div>" +
    "<h3>觸碰點</h3><div class=\"scroll\"><table><tr><th>線</th><th>K 線</th><th class=\"num\">價格</th></tr>" + touches + "</table></div>";
  drawChart($("chart"), r);
}

function route() {
  var m = /^#p=([0-9A-Za-z]+-1[dw])$/.exec(location.hash);   // triangle: stocks, TAIEX, TX
  var h = /^#h=([0-9A-Za-z]+-1[dw])$/.exec(location.hash);   // 頭肩底
  $("list-view").hidden = !!(m || h);
  $("detail-view").hidden = !(m || h);
  $("legend-tri").hidden = !m;
  $("legend-hs").hidden = !h;
  $("modes").hidden = !!(m || h);
  clearCharts();
  if (m) { detailView(m[1]); window.scrollTo(0, 0); }
  else if (h) { MODE = "hs"; hsDetailView(h[1]); window.scrollTo(0, 0); }
  else { pinsView(); showMode(); }
}

function showMode() {
  Array.prototype.forEach.call(document.querySelectorAll("#modes button"), function (b) {
    b.setAttribute("aria-pressed", String(b.getAttribute("data-mode") === MODE));
  });
  $("tri-part").hidden = MODE !== "tri";
  $("hs-part").hidden = MODE !== "hs";
  if (MODE === "hs") hsListView(); else listView();
}

function setMode(m) {
  MODE = m === "hs" ? "hs" : "tri";
  try { localStorage.setItem("tri-mode", MODE); } catch (e) { /* storage unavailable: keep in memory */ }
  showMode();
}

/* ------------------------------------------------------------------ 頭肩底 */
var HS_STATUS_CHIP = { forming: "fm", watchlist: "wl", confirmed: "bu" };
var HS_FACETS = {
  "狀態": [["", "全部"], ["forming", "右肩形成中"], ["watchlist", "右肩已確認"], ["confirmed", "已突破"]],
  "頸線趨勢": [["", "全部"], ["down", "下降"], ["flat", "水平"], ["up", "上升"]],
  "週期": [["", "全部"], ["1d", "日線"], ["1w", "週線"]]
};
var HS_FILTER = { "狀態": "", "頸線趨勢": "", "週期": "" };
var HS_PARTS = [["左右肩對稱", 30], ["頭部深度", 25], ["頸線平緩", 25], ["突破／接近頸線", 20]];
var HS_POINT_NAME = { LS: "左肩", N1: "頸線點", H: "頭", N2: "頸線點", RS: "右肩" };

function hsMatches(r, skip) {
  var q = $("h-q").value.trim();
  return Object.keys(HS_FILTER).every(function (k) { return k === skip || !HS_FILTER[k] || r[k] === HS_FILTER[k]; }) &&
    (!q || r["代號"].indexOf(q) >= 0 || (r["名稱"] || "").indexOf(q) >= 0);
}

function hsJumpView() {
  var all = HS.results || [];
  var n = function (k) { return all.filter(function (r) { return r["狀態"] === k; }).length; };
  $("jump").innerHTML = "<b>頭肩底 " + all.length + " 個</b>" +
    '<button type="button" data-hjump="forming">右肩形成中 ' + n("forming") + "</button>" +
    '<button type="button" data-hjump="watchlist">右肩已確認 ' + n("watchlist") + "</button>" +
    '<button type="button" data-hjump="confirmed">已突破 ' + n("confirmed") + "</button>" +
    '<button type="button" class="go" data-hjump="">篩選 ↓</button>';
}

function hsFacetsView() {
  var all = HS.results || [];
  Array.prototype.forEach.call(document.querySelectorAll("#hs-part .fchips"), function (box) {
    var key = box.getAttribute("data-key");
    var pool = all.filter(function (r) { return hsMatches(r, key); });
    box.innerHTML = HS_FACETS[key].map(function (o) {
      var n = o[0] ? pool.filter(function (r) { return r[key] === o[0]; }).length : pool.length;
      return '<button type="button" data-key="' + key + '" data-val="' + o[0] + '" aria-pressed="' + (HS_FILTER[key] === o[0]) + '"' +
        (n === 0 && HS_FILTER[key] !== o[0] ? " disabled" : "") + ">" + o[1] + "<b>" + n + "</b></button>";
    }).join("");
  });
}

function neckSide(r) {
  var d = r["距頸線"];
  if (d == null) return "–";
  return d > 0 ? "高於頸線 " + pct(d, 1) : (d < 0 ? "低於頸線 " + pct(-d, 1) : "正好在頸線上");
}

var HS_SORTS = {
  score: function (a, b) { return b["分數"] - a["分數"]; },
  shape: function (a, b) { return (b["形狀分"] - a["形狀分"]) || (b["分數"] - a["分數"]); },
  dist: function (a, b) { return (Math.abs(a["距頸線"]) - Math.abs(b["距頸線"])) || (b["分數"] - a["分數"]); },
  recent: function (a, b) { return (b["訊號日"] || "").localeCompare(a["訊號日"] || "") || (b["分數"] - a["分數"]); },
  high52: function (a, b) {
    var x = a["為52週高"] == null ? -1 : a["為52週高"], y = b["為52週高"] == null ? -1 : b["為52週高"];
    return (y - x) || (b["分數"] - a["分數"]);
  },
  name: function (a, b) { return a["代號"].localeCompare(b["代號"]); }
};

function hsListView() {
  jumpView();
  hsFacetsView();
  var all = HS.results || [];
  var rows = all.filter(function (r) { return hsMatches(r, null); }).sort(HS_SORTS[$("h-sort").value] || HS_SORTS.score);
  $("h-total").textContent = "共 " + rows.length + " 個型態" + (rows.length !== all.length ? "（全部 " + all.length + " 個）" : "");
  $("h-list").innerHTML = rows.length ? rows.map(function (r) {
    var sub = "收盤 " + px(r["目前價"]) + "・" + neckSide(r) + "・TP1 " + px(r["TP1"]) + "・失效 " + px(r["失效價"]);
    if ($("h-sort").value === "high52" && r["為52週高"] != null) sub += "・為 52 週高點的 " + pct(r["為52週高"]);
    return '<a class="card" href="#h=' + esc(r.id) + '"><div class="top"><span class="nm">' + esc(r["代號"]) + " " + esc(r["名稱"]) +
      '</span><span class="chip">' + TF[r["週期"]] + '</span><span class="chip">頸線' + esc(r["頸線趨勢名稱"]) +
      '</span><span class="chip ' + HS_STATUS_CHIP[r["狀態"]] + '">' + esc(r["狀態名稱"]) + '</span><span class="sc">' +
      r["分數"].toFixed(1) + '</span></div><div class="sub">' + sub + "</div></a>";
  }).join("") : '<p class="note">沒有符合條件的型態。</p>';
}

function hsSummary(r) {
  var close = "最新收盤 " + px(r["目前價"]) + "，" + neckSide(r) + "。";
  if (r["狀態"] === "confirmed") {
    return day(r["突破日"]) + " 那根 K 線最高價（含影線）穿過頸線，到現在過了 " + r["突破後根數"] + " 根。" + close;
  }
  if (r["狀態"] === "forming") {
    return "右肩形成中：N2 之後的最低點（" + day(r["點日期"]["RS"]) + "）暫定為右肩，會隨新 K 線變動。" + close;
  }
  return "右肩在 " + day(r["點日期"]["RS"]) + " 成形，" + day(r["右肩確認日"]) + " 確認；之後 " + r["右肩後根數"] +
    " 根 K 線還沒有突破頸線。" + close;
}

function drawHs(el, r) {
  el.innerHTML = "";
  if (!window.LightweightCharts) { el.innerHTML = '<p class="note" style="padding:12px">圖表元件載入失敗，請重新整理。</p>'; return; }
  var LC = window.LightweightCharts;
  var chart = LC.createChart(el, {
    autoSize: true,
    layout: { background: { color: "#ffffff" }, textColor: "#333", fontSize: 11 },
    grid: { vertLines: { color: "#f2f2f2" }, horzLines: { color: "#f2f2f2" } },
    rightPriceScale: { borderVisible: false }, timeScale: { borderVisible: false, rightOffset: 2 },
    localization: { locale: "zh-TW" }
  });
  charts.push(chart);
  var candles = chart.addSeries(LC.CandlestickSeries, {
    upColor: "#c62828", downColor: "#2e7d32", borderVisible: false, wickUpColor: "#c62828", wickDownColor: "#2e7d32",
    priceLineVisible: false, lastValueVisible: true,
    priceFormat: r["目前價"] >= 1000 ? { type: "price", precision: 0, minMove: 1 } : { type: "price", precision: 2, minMove: 0.01 }
  });
  var data = r.bars.map(function (b) { return { time: b[0], open: b[1], high: b[2], low: b[3], close: b[4] }; });
  r["未來K線"].forEach(function (t) { data.push({ time: t }); });
  candles.setData(data);
  var vol = chart.addSeries(LC.HistogramSeries, { priceFormat: { type: "volume" }, priceScaleId: "vol",
    priceLineVisible: false, lastValueVisible: false });
  chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
  vol.setData(r.bars.map(function (b) { return { time: b[0], value: b[5], color: b[4] >= b[1] ? "rgba(198,40,40,.35)" : "rgba(46,125,50,.35)" }; }));
  var neck = chart.addSeries(LC.LineSeries, { color: "#6a1b9a", lineWidth: 2, priceLineVisible: false, lastValueVisible: false,
    crosshairMarkerVisible: false, pointMarkersVisible: false });
  neck.setData(r["頸線"].map(function (p) { return { time: p[0], value: p[1] }; }));
  var skel = chart.addSeries(LC.LineSeries, { color: "rgba(106,27,154,.35)", lineWidth: 1, lineStyle: 2, priceLineVisible: false,
    lastValueVisible: false, crosshairMarkerVisible: false, pointMarkersVisible: false });
  skel.setData(["LS", "N1", "H", "N2", "RS"].map(function (k) { return { time: r["點"][k][0], value: r["點"][k][1] }; }));
  var marks = ["LS", "N1", "H", "N2", "RS"].map(function (k) {
    var low = k !== "N1" && k !== "N2";
    var text = k === "RS" && r["暫定右肩"] ? "RS?" : k;
    return { time: r["點"][k][0], position: low ? "belowBar" : "aboveBar", shape: "circle", size: 0.8,
      color: k === "H" ? "#c62828" : "#6a1b9a", text: text };
  });
  if (r["突破"]) marks.push({ time: r["突破"][0], position: "belowBar", shape: "arrowUp", color: "#c62828", text: "突破" });
  marks.sort(function (a, b) { return a.time < b.time ? -1 : a.time > b.time ? 1 : 0; });
  LC.createSeriesMarkers(candles, marks);
  candles.createPriceLine({ price: r["TP1"], color: "#ef6c00", lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "TP1" });
  candles.createPriceLine({ price: r["TP2"], color: "#c62828", lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "TP2" });
  candles.createPriceLine({ price: r["失效價"], color: "#616161", lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "失效" });
  chart.timeScale().fitContent();
}

function hsDetailView(id) {
  var r = (HS.results || []).filter(function (x) { return x.id === id; })[0];
  if (!r) { location.hash = ""; return; }
  var est = r["突破"] ? "" : "（預估）";
  var tv = (r["市場"] === "TPEX" ? "TPEX:" : "TWSE:") + r["代號"];
  $("d-title").innerHTML = esc(r["代號"] + " " + r["名稱"]) + ' <span class="chip">' + TF[r["週期"]] + '</span> <span class="chip">頸線' +
    esc(r["頸線趨勢名稱"]) + '</span> <span class="chip ' + HS_STATUS_CHIP[r["狀態"]] + '">' + esc(r["狀態名稱"]) + "</span> " +
    '<span style="font-size:13px">分數 ' + r["分數"].toFixed(1) + '</span> <a style="font-size:12px" target="_blank" rel="noopener" ' +
    'href="https://www.tradingview.com/chart/?symbol=' + encodeURIComponent(tv) + '">TradingView ↗</a>';
  $("d-summary").textContent = hsSummary(r);
  var checks = r["形狀驗證"].map(function (c) {
    var v = c.value == null ? "—" : (c.value * 100).toFixed(1) + "%";
    var res = c.value == null ? "不適用" : (c.pass ? "通過" : "未通過");
    return "<tr><td>" + c.id + "</td><td style='white-space:normal'>" + esc(c.text) + '</td><td class="num">' + v +
      '</td><td class="num">' + (c.limit * 100).toFixed(1) + '%</td><td class="' + (c.pass ? "ok" : "ng") + '">' + res + "</td></tr>";
  }).join("");
  var points = ["LS", "N1", "H", "N2", "RS"].map(function (k) {
    var prov = k === "RS" && r["暫定右肩"];
    return "<tr><td>" + k + (prov ? ' <span class="prov">暫定</span>' : "") + "</td><td>" + HS_POINT_NAME[k] + "</td><td>" +
      r["點日期"][k] + '</td><td class="num">' + px(r["點"][k][1]) + "</td></tr>";
  }).join("");
  $("d-body").innerHTML =
    "<h3>形狀驗證　<span style='font-weight:400;font-size:12px'>形狀分 " + r["形狀分"].toFixed(1) + " / 100</span></h3>" +
    '<div class="scroll"><table class="checks"><tr><th>項目</th><th>條件</th><th class="num">數值</th><th class="num">門檻</th><th>結果</th></tr>' +
    checks + "</table></div>" +
    '<p class="note">數值和門檻都是「頭高」的比例（頭高＝頭部低點到頸線的距離，對數價）；V3a、V4 例外，V3a 是收盤高出頸線的幅度，V4 是形狀距離。' +
    "全部通過才會列在清單上。形狀分表示 V1、V2 離門檻多遠：0 是剛好卡在門檻，越高形狀越乾淨。</p>" +
    "<h3>分數拆解</h3><div class='bars'>" + HS_PARTS.map(function (p) { return scoreBar(p[0], r["分數拆解"][p[0]], p[1]); }).join("") + "</div>" +
    "<h3>目標與失效</h3><dl class='facts'>" +
    "<dt>" + (r["突破"] ? "突破價（突破那根的頸線價）" : "預估突破價（目前頸線）") + "</dt><dd>" + px(r["突破價"]) + "</dd>" +
    "<dt>TP1</dt><dd>" + px(r["TP1"]) + "</dd>" +
    "<dt>TP2" + est + "</dt><dd>" + px(r["TP2"]) + "</dd>" +
    "<dt>失效價（頭部低點）</dt><dd>" + px(r["失效價"]) + "</dd></dl>" +
    '<p class="note">TP1＝以頭部低點為 0、頸線中點為 1 的對數斐波那契 ' + r["TP1斐波那契"] + "；TP2＝突破價 ×（1＋頭到頸線漲幅）。" +
    (r["突破"] ? "" : "還沒突破，TP2 的突破價先用目前頸線價，會隨頸線移動。") + "收盤跌破失效價，型態就不成立。</p>" +
    "<h3>量測</h3><dl class='facts'>" +
    "<dt>左肩跌幅</dt><dd>" + pct(r["左肩跌幅"], 1) + "</dd>" +
    "<dt>右肩跌幅" + (r["暫定右肩"] ? "（暫定）" : "") + "</dt><dd>" + pct(r["右肩跌幅"], 1) + "</dd>" +
    "<dt>頭到頸線漲幅</dt><dd>" + pct(r["頭到頸線漲幅"], 1) + "</dd>" +
    "<dt>頸線斜率（N1→N2）</dt><dd>" + spct(r["頸線斜率"]) + "（" + esc(r["頸線趨勢名稱"]) + "）</dd>" +
    "<dt>目前價</dt><dd>" + px(r["目前價"]) + "</dd>" +
    (r["52週位置"] != null ? "<dt>52 週區間位置</dt><dd>" + pct(r["52週位置"]) + "（為 52 週高點的 " + pct(r["為52週高"]) + "）</dd>" : "") +
    "<dt>目前頸線價</dt><dd>" + px(r["目前頸線"]) + "（" + neckSide(r) + "）</dd>" +
    "<dt>突破量比</dt><dd>" + (r["突破量比"] == null ? (r["突破"] ? "—" : "未突破") : r["突破量比"].toFixed(2) + " 倍") + "</dd>" +
    "<dt>最後一根 K 線</dt><dd>" + r["最後K線"] + (r["週期"] === "1w" ? "（當週）" : "") + "</dd></dl>" +
    '<p class="note">52 週區間位置：0% 在一年最低、100% 在一年最高（用收盤價）。</p>' +
    "<h3>五個點</h3><div class='scroll'><table><tr><th>點</th><th></th><th>K 線</th><th class='num'>價格</th></tr>" + points + "</table></div>";
  drawHs($("chart"), r);
}

$("f-sort").addEventListener("change", listView);
$("f-q").addEventListener("input", listView);
$("modes").addEventListener("click", function (e) {
  var b = e.target.closest("button[data-mode]");
  if (!b) return;
  setMode(b.getAttribute("data-mode"));
});
$("h-sort").addEventListener("change", hsListView);
$("h-q").addEventListener("input", hsListView);
document.querySelector("#list-view").addEventListener("click", function (e) {
  var hj = e.target.closest("button[data-hjump]");
  if (hj) {
    var hv = hj.getAttribute("data-hjump");
    if (hv) HS_FILTER["狀態"] = hv;
    hsListView();
    $("hs-filters").scrollIntoView({ behavior: "smooth", block: "start" });
    return;
  }
  var hb = e.target.closest("#hs-part .fchips button");
  if (hb) { HS_FILTER[hb.getAttribute("data-key")] = hb.getAttribute("data-val"); hsListView(); return; }
  var j = e.target.closest("button[data-jump]");
  if (j) {                        // set the status filter (or keep it) and scroll to the filters
    var v = j.getAttribute("data-jump");
    if (v) FILTER["狀態"] = v;
    listView();
    $("filters").scrollIntoView({ behavior: "smooth", block: "start" });
    return;
  }
  var b = e.target.closest(".fchips button");
  if (!b) return;
  FILTER[b.getAttribute("data-key")] = b.getAttribute("data-val");
  listView();
});
window.addEventListener("hashchange", route);
$("pins").addEventListener("click", function (e) {
  var b = e.target.closest("button[data-tf]");
  if (!b) return;
  pinTf[b.getAttribute("data-code")] = b.getAttribute("data-tf");
  clearCharts();
  pinsView();
});

try { MODE = localStorage.getItem("tri-mode") === "hs" ? "hs" : "tri"; } catch (e) { MODE = "tri"; }
Promise.all([
  fetch("data.json", { cache: "no-cache" }).then(function (r) { return r.json(); }),
  fetch("hs.json", { cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : { results: [] }; })
    .catch(function () { return { results: [] }; })
]).then(function (both) {
  var d = both[0];
  DATA = d;
  HS = both[1] || { results: [] };
  var st = d.status || {};
  $("updated").textContent = "行情資料日 " + (st["行情資料日"] || "–") + "・頁面更新 " + (st["上次執行"] || "–") + "（台灣時間）";
  var box = $("status");
  box.textContent = st["結果"] || "–";
  if (String(st["結果"] || "").indexOf("FAIL") === 0) box.className = "status fail";
  route();
}).catch(function () { $("updated").textContent = "資料讀取失敗，請重新整理。"; });
</script>
</body></html>
'''
