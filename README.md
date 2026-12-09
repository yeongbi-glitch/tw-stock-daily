# tw-stock-daily

台指期籌碼多空判斷（原 Excel「日OP」的 Python 版），GitHub Actions 每個交易日自動更新。

- 手機看：https://yeongbi-glitch.github.io/tw-stock-daily/
- 排程：週一～五 15:07，沒更新到再 15:37、16:07 重試（台灣時間，最多 3 次）
- 手動執行：Actions → op-daily → Run workflow
  - `update`：下載還沒有的交易日
  - `verify`：重新下載指定期間，跟 `data/op_history.csv` 逐欄比對（檢查下載程式）
  - `build`：只重算網頁（改了 `op/config.json` 參數後用）

| 檔案 | 內容 |
|---|---|
| `data/op_history.csv` | 每日原始資料（期交所下載的值），訊號都由它重算 |
| `op/config.json` | 參數（同 Excel「參數」頁：門檻、權重、驗證起始日） |
| `op/signals.py` | SignalHistory 每一欄公式的 Python 版 |
| `op/taifex.py` | 期交所三個頁面的下載與解析 |
| `docs/index.html` | 手機網頁（自動產生） |
| `docs/op_signals.csv` | 全部欄位（自動產生，可用 Excel 開） |

## 電子股突破追蹤（brk/）

- 手機看：https://yeongbi-glitch.github.io/tw-stock-daily/brk/
- 排程：週一～五 15:21，沒更新到再 15:51、16:21 重試（台灣時間，最多 3 次）
- **第一次使用**：Actions → brk-daily → Run workflow → `backfill`（回補約 180 個交易日，約 15 分鐘）
- **補齊歷史統計**：`rescan` = 回補後把每個交易日都重掃一次（約 160 個交易日）。第一次要下載很多天，每次最多跑 30 分鐘（`單次執行上限_分`）就先存檔，結果顯示「請再執行一次」就再按一次 rescan，會接續，通常 2 次完成
- 法人資料存在 `data/brk_chips.csv`，之後改門檻再 rescan 幾乎不用重新下載，幾分鐘就跑完
- 條件：收盤 > 前 20 日最高價、量 ≥ 20 日均量 × 2、外資且投信買超、均量 ≥ 500 張、股價 ≥ 10（`brk/config.json`）
- 法人條件：`啟用_外資條件`／`啟用_投信條件` 開關，`法人條件` 填 `且`（都要買超）或 `或`（任一買超）
- 追蹤：突破後 D1～D5 收盤漲跌% 與是否站穩突破價，滿 5 天標記 有效突破／假突破／震盪後站回
- 停損／壓力：停損＝突破價；壓力＝收盤上方最近的 120 日高點或 MA60／MA240，上方沒有時標「創高」並以收盤 + 2 × ATR14 當參考；另列報酬風險比，統計區顯示 D1～D5 先碰到壓力還是停損（參數在 `brk/config.json`）

| 檔案 | 內容 |
|---|---|
| `data/brk_history.csv` | 電子股日 K（證交所／櫃買中心官方資料，保留 200 個交易日） |
| `data/brk_days.csv` | 每個交易日上市、上櫃資料是否齊全（缺的會自動補抓） |
| `data/brk_chips.csv` | 電子股每日外資、投信買賣超（張），rescan 用的快取 |
| `data/brk_signals.csv` | 全部突破訊號與 D1～D5 追蹤 |
| `brk/config.json` | 門檻參數 |
| `docs/brk/index.html` | 手機網頁（自動產生） |

離線測試：`python -m unittest tests.test_brk tests.test_levels tests.test_rev_levels tests.test_scr tests.test_baseline tests.test_notify tests.test_tri tests.test_idx -v`

歷史統計不代表未來，也不是投資建議。

## 電子股技術篩選（scr/）

- 手機看：https://yeongbi-glitch.github.io/tw-stock-daily/scr/
- 跟在 brk-daily 後面執行（同一個 workflow），用 `data/brk_history.csv` 的日 K，**不另外下載**
- 5 關：週線（週 MACD、週 MA13／MA26）→ 趨勢（MA20／MA60）→ 動能（日 MACD 翻正或黃金交叉）→ 量能（量 > 5 日均量 × 1.3 且收紅）→ 型態
  - 突破型：過 0～3 關，布林收斂或盤整後，長紅收在布林上軌之上；停損＝長紅低點與 MA20 取高者
  - 回測型：過 0～1 關，MA20 上升、量縮回測 MA20 守住；停損＝MA20 與當日低點取低者
- 流動性：均量 ≥ 500 張、股價 ≥ 10（跟 brk 相同）
- 標記「新增」／「續留・第 N 天」、歷史紀錄（每天的候選，點開看 D1～D5）、依型態分開的統計
- 每次執行都重掃整段歷史，改 `scr/config.json` 門檻後下次執行就全部套用；已經超出歷史範圍的舊訊號保留不動
- 週線需要約 30 週資料，所以 `歷史保留交易日` 改成 260：**第一次請到 Actions → brk-daily → Run workflow → `backfill`**，把歷史補到 260 天
- `data/brk_stocks.csv`：brk 每次執行存下的電子股清單（代號、名稱、市場），篩選頁用它對應名稱

| 檔案 | 內容 |
|---|---|
| `scr/rules.py` | 5 關規則 |
| `scr/indicators.py` | MA、EMA、MACD、布林、週線（純 Python） |
| `scr/config.json` | 門檻參數 |
| `data/scr_signals.csv` | 全部候選與 D1～D5 追蹤 |
| `docs/scr/index.html` | 手機網頁（自動產生） |

## 電子股收斂三角（tri/）

- 手機看：https://yeongbi-glitch.github.io/tw-stock-daily/tri/
- 日線＋週線（週線由日 K 合成），跟在 brk-daily 後面執行，**不另外下載**
- 範圍：上市櫃電子股，前 20 日均量 ≥ 100 張、股價 ≥ 10（`tri/config.json`）
- 偵測：轉折點連成阻力線（高點）和支撐線（低點），往右收斂；依兩條線的斜度分成上升、下降、對稱三角；收盤超出線外 1% 算突破
- 頁面：清單（狀態、類型、週期的篩選按鈕都顯示數量，數量會跟著其他篩選變；排序：分數、貼線程度、離趨勢線最近、最新突破、最接近頂點、最接近 52 週高點、代號；顯示共幾個型態）→ 點進去是 K 線圖，畫出阻力線、支撐線、觸碰點、突破點、目標價、保守目標、失效價（圖表元件：TradingView Lightweight Charts）
  - **目標與失效**：目標價＝突破價 ± 三角形高度；保守目標＝高度 × Bulkowski 達標率；失效價＝向上突破跌破型態內最後一個低點、向下突破站上最後一個高點（上升三角向下突破＝站回阻力線）
  - **量測**：類型、觸碰次數、收斂進度、起點寬度、型態長度、頂點、目前價與兩條線的距離
  - **分數拆解**（滿分 100）：觸碰次數 20、貼線程度 15、收斂程度 20、型態填滿 15、突破／接近突破 20、類型明確 10
- 突破後追蹤：每天偵測到的新突破記在 `data/tri_signals.csv`，追蹤 D1～D5 與先到保守目標還是失效價
- **最上面固定兩張圖：加權指數、台指期（全日盤）**，日線／週線可切換，不受篩選影響
  - 有收斂三角：畫三角形（實線），可點進詳細頁看目標與失效、量測、分數拆解
  - 沒有收斂三角：畫**近期趨勢線**（虛線，型態不限：通道、楔形、擴散…）。壓力線＝最近一個高點連到更早的高點，期間沒有任何高點在線上方；支撐線同理連低點。日線看最近 120 根、週線 52 根；最近剛形成、右邊還不夠根數的高低點也可以當端點
  - 兩條線同方向且斜率差在 1.5 倍以內叫「通道」，越來越寬叫「擴散」，越來越窄叫「楔形」
  - 台指期全日盤＝前一晚夜盤＋當天日盤合成一根：開盤取夜盤開盤、高低取兩盤、收盤取日盤收盤，近月＝日盤成交量最大的月合約
  - 資料由 `idx/` 下載（brk-daily 裡執行）：第一次回補約 14 個月（證交所、期交所各一個月一次），之後每天各 1 次
- 參數參考 chasen8/head-shoulders-site 公開的設定；偵測程式是自己寫的，結果不會完全一樣（12/04 的電子股日線＋週線 12 個型態對到 10 個）

| 檔案 | 內容 |
|---|---|
| `tri/detect.py` | 偵測（純 Python） |
| `idx/` | 下載加權指數（證交所）與台指期全日盤（期交所），存 `data/index_history.csv` |
| `tri/config.json` | 參數 |
| `docs/tri/data.json` | 目前的型態與圖表資料（頁面和推播讀這個） |
| `data/tri_signals.csv` | 突破紀錄與追蹤 |

## 手機推播（ntfy，common/notify.py）

每個交易日收盤後推到手機，內容依序：

1. **台指期**：強化方向、外資期貨淨部位、高低區間、K/D、MA5/10/20、支撐
   - 支撐＝收盤下方最近的價位：低區間、高區間、MA5/10/20、前 20 日最低價（不含今天）中低於收盤的最高者
2. **電子股突破**：今天的突破（收盤、停損、壓力、報酬風險比），接著**突破追蹤中**（Dk 漲跌%、站穩／跌破）
3. **技術篩選**：今天的突破型／回測型候選（收盤、停損、壓力、報酬風險比）
   **三角收斂**：今天突破的型態（週期、類型、方向、保守目標、失效價）和收斂中的數量
4. **月營收選股**：全部自選股（☑／☐、綜合評分、類型、停損、壓力），太長會自動拆成幾則

- 手機設定：App Store 安裝 **ntfy** → 按「＋」→ Topic 填 `common/notify.json` 裡的 `ntfy主題` → Subscribe（伺服器用預設的 ntfy.sh）
- 測試：Actions → **notify** → Run workflow（`test` 送測試訊息；`preview` 立刻送出今天的內容，不記錄）
- 時機：`notify` workflow 在 op-daily、brk-daily、rev-daily 每次跑完後執行；三頁都有今天的資料才送。到 `最晚推播時間`（16:30）還沒齊就照送，並註明哪一頁還不完整（rev-daily 16:31 的排程一定會觸發最後一次）
- 每個資料日只推一次（記錄在 `data/notify_sent.json`）；沒交易的日子不推；推播失敗不影響網頁更新，下次執行會再推
- 主題名稱等於密碼：知道名稱的人都看得到訊息，要換就改 `ntfy主題` 並在 App 重新訂閱
- 通知下方有「突破」「技術篩選」「月營收」三個按鈕（ntfy 最多 3 個）；點通知本身開台指期頁
- 關閉：`啟用` 改成 `false`；不推技術篩選：`推播技術篩選` 改成 `false`

## 同日基準與超額報酬（common/baseline.py）

突破頁面和技術篩選頁的「歷史統計」都會跟同一天的電子股平均比較：

- 基準％＝同一天所有電子股（均量 ≥ 500 張、股價 ≥ 10）之後第 k 天的平均漲跌％
- 超額％＝訊號的漲跌％ − 基準％；正的才代表贏過大盤
- 贏基準％＝超額 > 0 的訊號比例
- t 值＝超額％除以它的誤差（同一天的訊號會一起漲跌，誤差依訊號日分群計算）；|t| < 2 代表差異可能只是運氣
- `data/baseline.csv`：每天的基準，brk 和 scr 執行時重算

## 停損／壓力建議（common/levels.py）

突破頁面和月營收選股的 40 檔共用同一套計算，不需要額外下載資料。

| | 突破頁面 | 月營收選股 |
|---|---|---|
| 停損 | 突破價（跌回前高以下＝假突破） | 近 20 日最低價、MA60、股價 − 2 × ATR14 中，低於股價的最高者 |
| 壓力 | 收盤上方最近的 120 日高點或 MA60／MA240 | 同左 |
| 創高時 | 收盤 + 2 × ATR14，標「創高」 | 同左 |

- 報酬風險比 ＝ (壓力 − 收盤) ÷ (收盤 − 停損)；停損距離很小時比值會很大，參考價值低
- 月營收選股的高低價會跟收盤價一起做分割還原，舊高點不會變成假壓力
- 參數：`停損_低點天數`、`停損_均線`、`停損_ATR倍數`、`壓力_高點天數`、`壓力_均線`、`ATR天數`、`創高_ATR倍數`（缺的鍵用預設值）
- 只是價位參考，不是買賣訊號

## 排程與重試

| 頁面 | 第 1 次 | 重試 | 重試 |
|---|---|---|---|
| 台指期籌碼 op-daily | 15:07 | 15:37 | 16:07 |
| 電子股突破 brk-daily | 15:21 | 15:51 | 16:21 |
| 月營收選股 rev-daily | 15:31 | 16:01 | 16:31 |

- 三個 workflow 各自獨立，同時執行，不會互相取消
- 每次排程先跑 `tools/check_today.py`：今天的資料已經更新就直接結束（幾秒），所以重試只在沒更新到時才真的下載
- 平日休市（颱風、補假）15:00 後證交所查無當日資料 → 視為已完成，不浪費下載額度
- 太早觸發（GitHub 排程曾在 14:46 跑）直接跳過：op 14:30、brk 15:00、rev 15:20 之前不執行
- rev：股價／法人已是今天但周轉率還是前一天（證交所法人資料 12/04 約 16:00 才公布）→ 重試只跑 `turnover` 模式，不用 FinMind 額度
- 手動 Run workflow 不檢查，一律執行
- GitHub 排程本身可能延遲或漏跑，Actions 頁面看得到標示 Scheduled 的執行紀錄

### 外部觸發（cron-job.org）

GitHub 排程對這個 repo 一直沒有觸發，所以改由 cron-job.org 在上表時間呼叫 Run workflow：

- POST `https://api.github.com/repos/yeongbi-glitch/tw-stock-daily/actions/workflows/<op-daily|brk-daily|rev-daily>.yml/dispatches`
- Header：`Accept: application/vnd.github+json`、`Authorization: Bearer <token>`、`X-GitHub-Api-Version: 2022-11-28`
- Body：`{"ref":"main","inputs":{"auto":"true"}}`（auto = 今天已更新就跳過；成功回應 HTTP 204）
- Token：fine-grained，只限本 repo，權限只開 Actions: Read and write；到期前要換新
- GitHub 自己的排程保留當備援，兩邊都觸發也只會跑一次（第二次會跳過）
