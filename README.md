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

歷史統計不代表未來，也不是投資建議。
