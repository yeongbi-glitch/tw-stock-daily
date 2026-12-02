# tw-stock-daily

台指期籌碼多空判斷（原 Excel「日OP」的 Python 版），GitHub Actions 每個交易日自動更新。

- 手機看：https://yeongbi-glitch.github.io/tw-stock-daily/
- 排程：週一～五 15:17、16:47（台灣時間，第二次是資料晚公布時補抓）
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
- 排程：週一～五 17:07、18:37（台灣時間，第二次是上櫃／投信資料晚公布時補抓）
- **第一次使用**：Actions → brk-daily → Run workflow → `backfill`（回補約 180 個交易日，約 15 分鐘）
- **補齊歷史統計**：`rescan` = 回補後把每個交易日都重掃一次（約 160 個交易日的訊號，約 25～30 分鐘）
- 條件：收盤 > 前 20 日最高價、量 ≥ 20 日均量 × 2、外資且投信買超、均量 ≥ 500 張、股價 ≥ 10（`brk/config.json`）
- 法人條件：`啟用_外資條件`／`啟用_投信條件` 開關，`法人條件` 填 `且`（都要買超）或 `或`（任一買超）
- 追蹤：突破後 D1～D5 收盤漲跌% 與是否站穩突破價，滿 5 天標記 有效突破／假突破／震盪後站回

| 檔案 | 內容 |
|---|---|
| `data/brk_history.csv` | 電子股日 K（證交所／櫃買中心官方資料，保留 200 個交易日） |
| `data/brk_days.csv` | 每個交易日上市、上櫃資料是否齊全（缺的會自動補抓） |
| `data/brk_signals.csv` | 全部突破訊號與 D1～D5 追蹤 |
| `brk/config.json` | 門檻參數 |
| `docs/brk/index.html` | 手機網頁（自動產生） |

離線測試：`python -m unittest tests.test_brk -v`

歷史統計不代表未來，也不是投資建議。
