# market-data

每天由 GitHub Actions 抓取行情，給 Claude 的排程任務（台股 ETF 晨報、美股晨報）直接讀取。
排程任務的雲端環境連不到證交所、鉅亨網、台銀與 TradingView，但連得到 GitHub，所以由這裡代抓。

只放公開行情數據，不放帳本、持股或成本。

## 排程

台北時間週一～六 05:13、06:37、07:53、08:41、09:47 各排一次（週六是 2026-11-07 加的備援：週五收盤平常由下面 cron-job.org 週五美東 17:15＝台北週六 06:15 那次抓）。日線完整（美股、台股與 24 小時交易的總經品項最後日期都到台北今天的前一個平日，且沒有待核對的單一來源 K 棒）之後，其餘幾次只更新 ETF 淨值（投信收盤後才公布，晨報前要再抓一次）。冬令時間 05:13 是美東 16:13，期貨還沒收，會由 06:37（美東 17:37）那次補上。

GitHub 的排程常延遲（實測 2.5～5 小時），偶爾整個漏跑，所以排多次。另外由 cron-job.org 在**美東 17:15（週一～五，America/New_York）**用 workflow_dispatch 準時觸發一次完整抓取（2026-10-20 設定；token 只限本 repo 的 Actions 讀寫，2027-10-20 到期），期貨能在 17:10～18:00 收到當天收盤。需要立刻更新時，到 Actions → fetch-market-data → Run workflow。

另外兩個只由 cron-job.org（或手動）觸發的 workflow，不排程，也不影響上面的略過判斷（news 只更新 meta.json 的 news/*）：
- `news-headlines`（`news.yml` → `news.py`）：台北 08:20 與 11:10（週一～五；11:10 是 2026-11-03 為 11:30 的第二次新聞晨報加的），更新 `data/news/`，給 08:40 的「新聞與社群晨報」排程讀。
- `intraday-snapshot`（`intraday.yml`）：**2026-11-03 停用**（MIS 網站條款禁止程式下載；檔案保留停用前內容、不再更新，meta 標 `disabled`）：workflow 只留手動觸發、什麼都不做，請在 cron-job.org 暫停 intraday 三個工作。盤中價改由網站在使用者瀏覽器自己查（富果，不轉發）。
- `longterm-macro`（`longterm.yml` → `longterm.py`）：GitHub 排程（2026-10-29 使用者同意加入，cron-job.org 沒設）：景氣燈號每月 27 日～次月 3 日台北 17:40、巴菲特指標每週六台北 09:40；已經有該有的月份／季度就略過、不 commit。也可手動觸發（兩份都重抓）。更新 `data/longterm/`（回測用的長週期資料），meta 只更新 longterm/*。只抓資料，不接進晨報。

會推送的 workflow（fetch、news、longterm）都用 `publish.py`：每次從最新的 main 重新套用自己的檔案與自己負責的 meta 資料集（fetch 負責 news/*、longterm/* 以外的全部，news 只負責 news/*，longterm 只負責 longterm/*），被拒就重來（最多 5 次），不會衝突，也不會蓋掉別人的更新。

## 檔案

| 路徑 | 內容 | 來源（主 / 核對） |
|---|---|---|
| `data/us/<代號>.csv` | 美股日線，已收盤的交易日，最近兩年（2026-11-07 從一年延長） | MoneyDJ / Yahoo；最後一根 K 棒兩家一致才採用，不一致或缺一家時用 Nasdaq 官方當裁判 |
| `data/tw/<代號>_norm.csv` | 台股日線，已收盤的交易日，約 24 個月（`tw_months`；2026-11-07 從 13 個月延長，網站持股體檢要算近 1 年在 200 日均線下的天數）（`config.json` 的 `tw`：三檔 ETF，2026-11-07 起加 0050 與 2330）。價格沒有還原分割：0050 2025-06-18 一拆四，前一天 188.65、當天 47.57 | FinMind（歷史）＋證交所 OpenAPI STOCK_DAY_ALL／櫃買 OpenAPI 收盤行情（最新一天）/ 鉅亨網；00411A 另有 MoneyDJ。2026-11-03 起不再抓證交所 STOCK_DAY 與櫃買網站（換之前逐日比對全同；上櫃成交量仍是張） |
| `data/tw/0056_norm.csv`、`00878_norm.csv`、`00919_norm.csv`、`00735_norm.csv`、`00679B_norm.csv` | 追蹤用 ETF 日線（`config.json` 的 `tw_watch`；前三檔算殖利率用，00735、00679B 是帳本已賣出的持股、網站組合績效用），格式同上、約 24 個月（上櫃的 00679B 成交量是張）；meta 是 `tw_watch/<代號>`（不在 tw/ 底下，不影響「日線已完整」判斷） | FinMind TaiwanStockPrice（歷史）/ 證交所 OpenAPI STOCK_DAY_ALL、櫃買 OpenAPI（最新一天，同一天以它為準並核對） |
| `data/tw/quotes.json` | 抓取當下的盤中快照（備援用） | 鉅亨網 |
| `data/tw/intraday.json` | **2026-11-03 停用**（MIS 網站條款禁止程式下載；檔案保留停用前內容、不再更新，meta 標 `disabled`）：證交所盤中快照（`slot`：早盤＝盤中 11:00 前、午前＝11:00～11:44、午間＝11:45 起、盤外＝不是盤中）：三檔 ETF 與加權指數（TAIEX）的現價 `price`、漲跌、開高低、昨收、累積成交張數、最後成交時間（`time`），ETF 另有最佳一檔買賣價 `bid1`／`ask1`。`price_field` 標價格來源：`z` 最後成交價、`z_retry` 那一刻沒成交（MIS 的 z 是「-」）隔幾秒重抓拿到的（`price_retries` 第幾次，最多 3 次、約 30 秒）、`pz` 前一筆成交價、`bid_ask_mid` 仍沒成交時用買賣中間價、`bid1`／`ask1` 只有單邊報價、`null` 都沒有（原因在 `price_note`）；change 用採用的價格計算。`limit_up`／`limit_down` 不合理就是 null（上櫃的 00411A 無漲跌幅限制，MIS 給 9999.95），原因在 `limit_note`。`session` 標盤前／盤中／收盤後／休市日，只有盤中 `is_trading=true`，其他時段 `note` 寫明價格是哪一天幾點的資料；每檔 `is_today` 標資料日期是不是今天 | 證交所 mis.twse.com.tw getStockInfo；`intraday.py`，由 cron-job.org 約台北 10:05 觸發 |
| `data/tw/nav_history.csv` | **2026-11-03 停用**（MIS 網站條款禁止程式下載；檔案保留停用前內容、不再更新，meta 標 `disabled`）：ETF 每日淨值與當日收盤折溢價：date,code,nav,close,premium_pct,source（逐日累積） | 證交所基本市況報導網站 mis.twse.com.tw |
| `data/tw/nav_raw.json` | **2026-11-03 停用**（MIS 網站條款禁止程式下載；檔案保留停用前內容、不再更新，meta 標 `disabled`）：最新一次抓到的淨值原始資料，含盤中預估淨值（f）與預估折溢價（g） | 同上 |
| `data/fx/usdtwd_mid.csv` | 美元兌台幣收盤（市場中間價），約 2 年。台銀網站擋 GitHub 伺服器，即期賣出由排程任務自己抓，這份是備援 | Yahoo |
| `data/fx/usdtwd_bot_sell.csv` | 台銀美元即期賣出：date,rate，約 13 個月，16:30 前不收當天。格式同上，可直接當排程的 fx_csv（台銀網站擋 GitHub，改由 FinMind 取得，已與台銀網頁 6 個月表逐筆比對一致） | FinMind TaiwanExchangeRate / 與 usdtwd_mid 核對價差 |
| `data/tv/snapshot.json` | TradingView 日線技術面快照 | TradingView scanner |
| `data/radar.json`、`data/radar.md` | 技術面雷達判讀（結構、位置、訊號矛盾、關鍵價位）。指標由 repo 日線自己算，TradingView 只提供綜合評分，且只在數據一致時採用 | `radar.py`、`indicators.py` |
| `data/macro/<名稱>.csv` | 美股指數與總經日線，已收盤的交易日，約 2 年：SPX、IXIC、SOX、VIX、TNX（10 年期殖利率 %）、DXY、GOLD、WTI、TSM、KOSPI（韓國綜合指數，2026-11-07 加；代號對照見 `config.json` 的 `macro`）。DXY、GOLD、WTI 是 24 小時交易：不收週末列；交易日在美東 17:00 結束、18:00 晚盤開盤後 Yahoo 的當天 K 棒會變成晚盤未完成資料，所以只在美東 17:10～18:00 收當天，其餘時間只到前一天（meta 的 `cutoff`、`cutoff_rule`；晚盤重抓時沿用先前收到的乾淨 K 棒，記在 `last_kept_from_previous`） | Yahoo / 鉅亨網（SPX、IXIC、SOX、DXY）、MoneyDJ（TSM，最後一根多數決同 us/） |
| `data/sentiment/cnn_fear_greed.json` | CNN 恐懼貪婪目前分數與評等、前收／一週／一月／一年前，以及 7 個分項 | CNN dataviz |
| `data/sentiment/cnn_fear_greed.csv` | 恐懼貪婪每日收盤分數：date,score,rating（逐日累積） | 同上 |
| `data/sentiment/taifex_vix.csv` | **2026-11-03 停用**（期交所網站下載區，期交所 OpenAPI 沒有 VIX；檔案保留停用前內容，meta 標 `disabled`）：臺指選擇權波動率指數每日收盤：date,vix（逐日累積） | 期交所月檔 |
| `data/valuation/us.json` | 可買標的最新估值：個股 Forward PE、PEG，VOO 本益比；頁面股價與交易日、隱含預估 EPS 與一週前比較（變動超過 ±20% 標記）、Yahoo 下次財報日 | stockanalysis / 頁面股價與 repo 日線核對；財報日 Yahoo |
| `data/valuation/us_history.csv` | 估值每日紀錄：date,symbol,price,fwd_pe,peg,pe（逐日累積，空白＝n/a） | 同上 |
| `data/calendar/calendar.json` | 行事曆：台股開休市（entries 含「開始交易日」等其實有交易的日子，closed 是平日休市日）、FOMC 會議（今年與已公布的明年，sep＝有經濟預測）、可買個股下次財報日；CPI 目前標「未取得」；**`cbc`（2026-12-11 加）台灣央行理監事聯席會議，2027-01-01 起自動取得**：每次完整抓取讀央行官網的新聞稿 RSS（`https://www.cbc.gov.tw/tw/rss-302-1.xml`，網站宣告採政府資料開放授權條款第 1 版、註明出處；`/robots.txt` 回的是首頁、沒有任何 Disallow），找標題「N年中央銀行理監事聯席會議預定日期」的那則（每年 12 月中旬央行公布隔年日期），從說明欄解析出日期併進去；`calendar.json` 的 `cbc` 有 `dates`（今天以後的預定日期，升冪、跨年度）、`next`、`year_dates`（各年度全部日期）、`sources`（各年度的來源新聞稿網址、標題、發布日）。各年度日期的優先順序：這次 RSS 抓到的 ＞ 上一次檔案裡留下的 ＞ `config.json` 的 `cbc.year_dates`（手動寫的起點與備援，2026、2027 已寫入，來源見 `year_sources`）。RSS 抓不到或解析不出來就沿用上一次的結果，meta 的 `auto_check`、`auto_check_ok` 寫原因（不算錯誤、不影響 ok／stale 摘要）；已經沒有今天以後的日期（央行還沒公布下一年度或這次沒抓到）時 meta `calendar/cbc` 才標 stale | 證交所 OpenAPI（2026-11 起不再讀網站 rwd 版；OpenAPI 一次只給一年、12 月就換成明年的，OpenAPI 沒有的年度沿用上一次檔案裡去年起的資料）；Fed 官網；財報日同 valuation |
| `data/chips/tw_insti.csv` | 關注代號三大法人買賣超（股）：date,code,foreign,foreign_dealer,trust,dealer,total（foreign 不含外資自營商，dealer＝自行買賣＋避險；逐日累積） | FinMind TaiwanStockInstitutionalInvestorsBuySell（2026-11-03 起；換之前與證交所 T86、櫃買 dailyTrade 逐筆比對一致）/ 單一來源 |
| `data/chips/tw_market_insti.csv` | 集中市場三大法人買賣差額（元）：date,dealer_self,dealer_hedge,trust,foreign,foreign_dealer,total（逐日累積） | FinMind TaiwanStockTotalInstitutionalInvestors（2026-11-03 起，原證交所 BFI82U，逐筆比對一致）/ 合計＝分項加總 |
| `data/chips/tw_margin.csv` | 集中市場信用交易：date,margin_lots,short_lots,margin_amount_k（融資餘額張、融券餘額張、融資金額仟元；逐日累積） | FinMind TaiwanStockTotalMarginPurchaseShortSale（2026-11-03 起，原證交所 MI_MARGN，逐筆比對一致） |
| `data/chips/tw_stock_margin.csv` | 個股融資融券（`config.json` 的 `stocks`，目前 2330）：date,code,margin_lots,short_lots（融資餘額張、融券餘額張；每次重抓最近 14 天合併） | FinMind TaiwanStockMarginPurchaseShortSale（`stocks.py`，2026-11-07 起） |
| `data/chips/tw_holders.csv` | 集保戶股權分散表（每週）：date,code,level,people,shares,pct；分級 1～15 是 1～999 股 …… 1,000,001 股以上，16 差異數調整、17 合計（核對：1～16 股數加總＝合計）。來源只給最新一週，歷史從 2026-11 起累積 | 集保結算所開放資料（政府資料開放平臺 dataset 11452，政府資料開放授權條款第 1 版，提供機關金管會證期局；憑證要 Python 3.12） |
| `data/fundamentals/tw_revenue.csv` | 個股月營收：month,code,revenue（營收所屬月份 YYYY-MM、元；每次重抓兩年合併） | FinMind TaiwanStockMonthRevenue（`stocks.py`，2026-11-07 起） |
| `data/holdings/<代號>.json` | **2026-11-06 停用，保留到停用前**（投信網站寫明不得轉載，持股改放私人 repo，見下方「注意」）。主動式 ETF（00981A、00411A）最新持股：資料日、每單位淨值、全部持股與權重、期貨與現金、前十大，以及與前一資料日比較（前十大新進／退出、權重變動 ≥1 個百分點、新增／出清）。00411A 持有美股，資料日通常晚一天 | 統一投信 ezmoney / 淨值與 nav_history 核對、權重加總與股票市值核對 |
| `data/holdings/<代號>_history.csv` | 每日持股：date,code,name,shares,weight（逐日累積；2026-11-06 停用，同上） | 同上 |
| `data/news/headlines.json` | 新聞標題（最近 72 小時），格式見下方「新聞標題格式」。約 1.5～2.5 MB（2026-11-24 起已解出原文網址的 Google News 項目 `link` 寫成 `null`，每版比之前小約 20%），讀取時請用程式篩選 | Google News RSS（每個查詢跑兩次：限定白名單網站與不限定；2026-11-03 加半導體供應鏈、Anthropic、OpenAI 查詢，symbols 多 `ANTHROPIC`、`OPENAI`）、中央社官方 RSS（財經、科技、國際、兩岸）、federalreserve.gov RSS（新聞稿、演講）；`news.py`，查詢詞、來源等級與主題詞在 `config.json` 的 `news` |
| `data/news/topics.json` | 話題統計（每次 news.py 後更新，`topics.py`）：`topics[]`（`topic`、`label`、`count_1d` 最近 24 小時、`count_7d`、`count_30d`、`rise`＝(count_7d/7)÷(count_30d/30)、`sample_ids`）、`rising_topic`、`rising_terms[]`（標題詞近 24 小時相對 30 天日平均上升最多的：`term`、`count_1d`、`count_30d`、`score`、`sample_ids`）、`days_available`（2026-11-01 起累積，不足 30 天時 rise 的分母用已有天數）。固定規則計數，不做預測；`topic_history.json` 是逐日累積的計數 | `headlines.json` 的 topics 與標題 |
| `data/news/fed.json` | Fed 新聞稿與演講（最近 7 天）：`items[]` 的 `date`（台北日期）、`title`、`link`、`type`（press／speech）、`published_taipei`、`published_utc` | federalreserve.gov RSS |
| `data/news/nsf.json` | 國安基金官方新聞稿（財政部「國家金融安定基金訊息」列表，最新 10 則）：`items[]` 的 `date`、`title`、`link`；讀不到時保留上一次的檔案（meta `news/nsf` 標 stale）。2026-11-06 加入（news.yml），2027-01-01 起改由 `fetch.yml` 每天抓一次（`nsf.py`，news.yml 不再碰這個檔與 meta `news/nsf`），路徑與格式不變，同時新增中文查詢 `NSF`（國安基金、護盤、救市、限空令） | 財政部 mof.gov.tw（政府資料開放授權條款－第 1 版，出處：財政部）/ 無第二來源 |
| `data/news/headlines.md` | 精簡版給人看：每個查詢列標題提到它的 T1～T2 新聞（最多 15 則）與 T3～T4 3 則 | 同上 |
| `data/dividends/tw_etf.json` | ETF 配息（`config.json` 的 `dividend_etfs`：009816、00981A、0050、0056、00878、00919、00735、00679B），近 4 年起逐次累積：`etfs[代號].events[]` 的 `ex_date`（除息交易日）、`pay_date`（發放日，預告表補的事件為 null）、`cash`（每單位現金元）、`year`（民國年度）、`source`、`official_checked`（與證交所預告表核對過）；`ttm_cash`／`ttm_count`（除息日在最近 365 天）、`last`、`next`。009816 目前沒有配息紀錄。**2026-12-11 起 `config.json` 的 `ex_reference_etfs`（009816、00981A）的事件多一個 `reference_price`（除息參考價，元；還沒除息或 FinMind 查不到是 `null`，`last`／`next` 裡的同一個事件也有），其他 ETF 的事件不加這個欄位**；參考價這次查不到就沿用上一次檔案裡同一天的。meta 多 `reference_price_codes`、`reference_price_missing`（已除息但沒有參考價的日期）、`reference_failed_codes`（參考價那次請求失敗的代號，有就標 stale） | FinMind TaiwanStockDividend / 證交所 OpenAPI TWT48U_ALL（除權除息預告表，核對即將除息的日期與金額）/ FinMind TaiwanStockDividendResult（`reference_price`） |
| `data/dividends/tw_stock.json` | 個股配息（2026-12-11 加，晨報算 2330 扣息後漲跌用）：`config.json` 的 `dividend_stocks`（目前只有 2330），**格式同 `tw_etf.json`（頂層鍵仍叫 `etfs`，內容是個股，另有 `kind: "stock"`）**，`etfs[代號].events[]` 每個事件都有 `reference_price`（除息參考價，元；還沒除息是 `null`）；`cash` 是每股現金（元），四捨五入到小數 4 位（FinMind 的 7.00000137 是股本變動的雜訊，公告是 7 元）。其餘流程、核對、`ttm_cash`／`last`／`next`、失敗沿用上一次都同 `tw_etf.json`。meta 是 `dividends/tw_stock`。例：2330 2026-12-10 除息 7 元、參考價 2112.99。`dividends.py` | 同上 |
| `data/dividends/us.json` | 美股配息（`config.json` 的 `us` 裡 `role` 是 `buy` 的代號：VOO、GOOGL、NVDA、TSLA、SPCX、AAPL、ANT），近 5 年：`symbols[代號].events[]` 的 `ex_date`（除息日，美東日期）、`cash`（每股美元，稅前，已依拆股調整），依除息日排序；`ttm_cash`／`ttm_count`（除息日在最近 365 天，以美東日期算）、`last`（最近一次已除息的事件，沒有則 null）。沒有配息的代號（TSLA、SPCX、ANT）`events` 是空陣列。Yahoo 沒有發放日也沒有未來的除息日，所以沒有 `pay_date`、`next`（美股入帳日請用除息日＋約 7 天估）。某一檔抓不到就沿用上一次檔案裡那一檔的事件（回應全空但上一次有事件也視為抓不到），全部抓不到才把 `dividends/us` 標成失敗，meta 的 `failed_codes` 列出沿用的代號。`us_dividends.py`，2026-11-18 加 | Yahoo chart API `events=div`（`range=5y`）/ 單一來源 |
| `data/dividends/us_extra.json` | 對照標的的美股配息（2026-12-11 加，晨報算 TSM 扣息後漲跌用）：`config.json` 的 `dividend_us_extra`（目前只有 TSM，台積電 ADR，`cash` 是每單位 ADR 的美元、稅前），**格式與 `us.json` 完全相同**（`symbols[代號].events[]`、`ttm_cash`、`ttm_count`、`last`；`ex_date` 是美東日期；沒有 `pay_date`、`next`），抓不到沿用上一次、全部抓不到標 stale。**另開一個檔、不放進 `us.json`**：帳本的 Apps Script（`autoRun_`）會讀 `us.json` 的每一個代號，只要「其他入帳」查得到除息日前的買進紀錄就自動記配息並扣 30% 預扣稅；TSM 不是可買標的，混進去之後日後只要記過一筆 TSM 買進就會被自動記帳。例：TSM 2026-12-10 除息 1.06 美元。meta 是 `dividends/us_extra`。`us_dividends.py` | Yahoo chart API `events=div`（`range=5y`）/ 單一來源 |
| `data/index/TAIEX.csv` | 加權指數日線：date,open,high,low,close,volume_shares,value_twd（成交股數、成交金額元；無表頭），2003-01-02 起，台北 14:30 前不收當天 | 證交所 OpenAPI MI_5MINS_HIST＋FMTQIK（當月，同一天以它為準）/ FinMind TaiwanStockPrice（TAIEX，歷史）；重疊日逐日核對收盤 |
| `data/index/TAIEX_TR.csv` | 加權報酬指數日線：date,close，2003-01-02 起 | 證交所 OpenAPI MFI94U（當月）/ FinMind TaiwanStockTotalReturnIndex（歷史） |
| `data/candidates/universe.json` | 機會頁的候選 ETF 名單（`candidates.py`，2026-11-12 起）：從上市 ETF 挑「台股股票型與海外股票型、上市滿一年、近 60 個交易日日均成交金額前 30」。頂層 `generated_at_taipei`、`ranked_on`（排名日＝成交金額資料的最後交易日）、`window_days`（實際拿幾個交易日算日均，最多 60；累積不到 60 天就用現有天數，至少 5 天）、`rule`、`source`；`items[]`：`rank`（1～30）、`code`、`name`（基金簡稱）、`category`（`tw`＝基金類型含「國內成分」、`overseas`＝含「國外成分」，且是指數股票型基金或主動式（股票））、`listed`（上市日 YYYY-MM-DD）、`avg_value`（日均成交金額，元）；`excluded[]`：`code`、`name`、`reason`（多個原因用「、」連接）——代號尾碼 B、L、R、U、K、C、T、D（`尾碼 B`），基金類型含 槓桿、反向、期貨、平衡、債券、連結、境外、外幣，名稱含 黃金、白銀、原油、石油、不動產、REIT、債，另外上市未滿一年、窗口內成交資料不到 5 天的也列在這裡。只有上市，上櫃 ETF 不列入。每月第一個交易日重排（實作是「這個月還沒排過就排」，漏跑時下一次補排），其他日子不動這個檔；重排失敗保留舊名單、meta 標 stale。新進的補日線歷史，退出的檔案保留、不再更新 | 證交所 OpenAPI `opendata/t187ap47_L`（基金基本資料彙總表，上市日期是民國 YYYMMDD）＋ `exchangeReport/STOCK_DAY_ALL` 的成交金額 / 單一來源 |
| `data/candidates/turnover.csv` | 候選 ETF 的成交金額：`date,code,value`（無表頭，元）。通過類別與排除規則的上市 ETF（不論上市多久，未滿一年的也記，之後才有歷史可排）每天一列，保留最近 90 個交易日。每天加 STOCK_DAY_ALL 的 `TradeValue`（和 `twwatch.py` 同一次執行共用同一份回應，不多打一次）；第一次、或某檔不到半個窗口的天數，向 FinMind 補近 60 個交易日（`Trading_money`，單位元，2026-11-12 實測 0050 在 2026-11-11 是 12,595,528,482，和 OpenAPI 完全一致），補完才排名 | 證交所 OpenAPI STOCK_DAY_ALL（每天）/ FinMind TaiwanStockPrice（補歷史） |
| `data/candidates/<代號>_norm.csv` | 名單內每檔 ETF 的日線，格式同 `data/tw/<代號>_norm.csv`（`date,volume,open,high,low,close`，無表頭），約 15 個月。已在 `config.json` 的 `tw` 或 `tw_watch` 的代號（0050、0056、00878、00919 …）不重抓，直接用 `data/tw/` 的檔，這裡不會有。價格沒有還原配息與分割 | FinMind（歷史）＋證交所 OpenAPI STOCK_DAY_ALL（最新一天），做法同 `twwatch.official_daily`；每檔每天最多向 FinMind 抓一次歷史，同一天後面幾次執行只用 OpenAPI 補最新一天 |
| `data/candidates/closes.csv` | 名單內 30 檔的收盤合併檔：第一列表頭 `date,<代號1>,<代號2>…`（照 `universe.json` 的名次排），每列一個交易日，那天沒有資料的格子留空，最近 300 個交易日。meta：`candidates/universe`（`status`、`last`＝`ranked_on`、`items`、`window_days`）、`candidates/closes`（`status`、`rows`、`first`、`last`、`history_fetched`＝各檔最近一次向 FinMind 抓歷史的台北日期、`warnings`）。key 不是 `tw/` 開頭、也沒有單一來源標記，所以不影響「日線已完整」判斷 | 上面各檔日線 |
| `data/longterm/tw_business_cycle.csv` | 國發會景氣對策信號（月，1984-01 起）：month,score,light,release_est,release_actual,initial_score,initial_light,first_seen_taipei，說明見下方「長週期資料」 | data.gov.tw 資料集 6099（國發會 zip）/ 國發會景氣指標查詢系統 JSON |
| `data/longterm/tw_business_cycle_revisions.csv` | 景氣燈號修正紀錄（逐次累加）：seen_taipei,month,old_score,new_score,old_light,new_light,release | 同上 |
| `data/longterm/buffett_indicator.csv` | 巴菲特指標（季，1951Q4 起）：quarter,equities_bn,gdp_bn,ratio_pct,trend_pct,dev_sigma,dev_sigma_expanding,release,release_basis,initial_equities_bn,initial_gdp_bn,initial_ratio_pct,initial_dev_sigma_expanding,first_seen_taipei，說明見下方「長週期資料」 | FRED NCBEILQ027S ÷ GDP；發布日取 Fed Z.1 Release Dates |
| `data/futures/tx_night.csv` | 台指期（TX）夜盤收盤（2026-12-11 加，晨報用），有表頭，每場夜盤一列：`date`（FinMind 的交易日，夜盤算在下一個交易日，週五晚上的是下週一）、`session_date`（夜盤開始的那天晚上，＝`date` 之前最近一個日盤交易日）、`contract`（近月合約 YYYYMM，當天掛牌的最小月份；結算日後自然換月）、`open`／`high`／`low`／`close`（點）、`change`／`change_pct`（對前一個日盤結算價的漲跌，點與 %，FinMind 的 spread、spread_per 原樣）。FinMind 的合約欄夾雜價差單（202612/202701），只收單一月份。夜盤收盤減漲跌要等於前一個日盤同合約的結算價，核對結果在 meta 的 `cross_check_ok`、`warnings`（不一致只警示、不擋寫入）。夜盤台北隔天 05:00 收盤，只收已結束的場次；檔案不存在時補約 75 天，之後每次從最後一列往前重抓 14 天。`fetch.py --skip-if-fresh` 會多檢查這份有沒有收到最近一場夜盤（夏令時間 05:13 那次可能比 FinMind 更新得早，沒收到就讓後面的排程再抓）。meta 是 `futures/tx_night`（`status`、`rows`、`first`、`last`、`last_session_date`、`contract`、`last_close`、`last_change`、`last_change_pct`），抓失敗保留舊檔、標 stale；最後一列的 `date` 比「現在應該有的最近一場夜盤」（`fetch.expected_night`，夜盤隔天 05:05 起算）舊時也標 stale（檔案照寫，meta 的 `error` 寫應有哪一天；休市日也會這樣，直到下一場夜盤）。例：`session_date` 2026-12-10 那場收 37695、跌 1273。`tx_night.py` | FinMind TaiwanFuturesDaily（data_id=TX，`trading_session=after_market` 夜盤、`position` 日盤只拿來認交易日與核對）/ 單一來源 |
| `data/meta.json` | 每個資料集的狀態、列數、最後日期、雙來源核對結果、錯誤 | — |

CSV 欄位：`date,volume,open,high,low,close`（無表頭），與排程任務的 `monitor.py`、`monitor_us.py` 相同。
`macro/`、`sentiment/`、`fx/usdtwd_bot_sell.csv`、`valuation/`、`calendar/`、`chips/`、`holdings/`、`candidates/` 等 Phase 1 新資料由 `macro.py` 等模組產生，只在完整抓取時更新（只更新淨值的那幾次不動）；某一項失敗時保留舊檔、meta 標 stale，不影響日線。

`meta.json` 的 `status`：`ok` 本次成功；`stale` 本次失敗，檔案是上一次的；`fail` 從未成功。
`cross_check_ok=false` 代表主來源與核對來源的收盤差超過 0.5%。美股（us/、macro/TSM）另有 `last_bar_source`（最後一根 K 棒採用的來源）、`last_bar_referee`（是否動用 Nasdaq 官方裁判）、`last_bar_votes`（各來源的值）、`history_mismatch`（保留期間兩家收盤差超過 0.5% 的根數）；只有 MoneyDJ 一票、Yahoo 與 Nasdaq 都還沒有那一天時，先收 MoneyDJ 的值並標 `last_bar_single_source=true`、`cross_check_ok=null`（尚未核對，不是核對失敗），日期記在 `single_source_days`；之後的抓取等 Yahoo 有了再核對（一致就清除標記，不一致照常請 Nasdaq 裁判、必要時改正，結果記在 `rechecked`；超過 10 天仍無法核對就停止追蹤）。有待核對的日子時不算「日線已完整」，後面的排程會再做一次完整抓取。裁判也無法判定時，那一根先不收，`last_bar_unresolved` 記日期、`cross_check_ok=false`。

鉅亨網的美股最後一根 K 棒常停在盤中價（2026-10-16 檢查：ARKX、TSM 到台北中午仍未更新；過去一年 VOO、IAUM、ARK 系列、TSM 各有 5～9 根收盤錯 0.5% 以上，成交量也偏少），所以美股與 00411A 不再以鉅亨網為主。

### 新聞標題格式（data/news/headlines.json）

依 stock-dashboard `docs/NEWS_ROUTINE.md` 第 3.1 節的約定：

- 頂層：`generated_at_taipei`、`window_hours`（72）、`feeds[]`（`name`、`ok`、`count`，失敗時多一個 `error`）、`errors[]`、`items[]`。
- `items[]`：`id`（新抓到的標題：Google News 連結 SHA-1 的前 16 碼，沒有連結用標題；之後一律沿用上一份檔案裡存的值，所以 `link` 變成 `null` 後 `id` 不變）、`published_utc`、`published_taipei`、`source`、`tier`、`lang`、`title`、`link`（Google News 轉址連結；**已經解出 `url` 的 Google News 項目從 2026-11-24 起是 `null`**，鍵還在，讀取請用 `url || link`）、`symbols`、`topics`。
- `url`：原文網址（出版商網址）。Tier 1～2、最近 36 小時（`config.json` 的 `news.url_hours`）的項目，把 Google News 轉址解開取得：先讀文章頁拿簽章，再呼叫 Google 的 batchexecute（一次 10 則）；解過的依 `id` 沿用到下一次；每次最多 600 則、240 秒，整批都解不開（多半是被限速）就停、剩下的留到下次。解不開或不在範圍內是 `null`（不會放 Google 網址）；Fed 與中央社的 `link` 本來就是原文，`url` 同 `link`，不動。已經解出 `url` 的 Google News 項目 `link` 寫成 `null`；解不開 `url` 的（`url` 是 `null`）保留 `link`。要判斷是不是 Google News 轉址：`link` 是 Google News 網址，或 `link` 是 `null` 而 `url` 有值。解碼狀況在 `stats.url`（`target` 範圍內則數、`ok` 有網址、`cached` 沿用、`new` 本次解開、`failed`、`left` 留到下次、`stopped`、`notes`），meta 的 `news/headlines` 有 `url_ok`／`url_total`。解不開不算進 `errors`，不影響 `status`。
- **中央社官方 RSS**（2026-10-27 加入）：Google News 收中央社收得很少（72 小時內只有 2 則），所以另外讀中央社的分類 RSS （`config.json` 的 `news.cna_feeds`，目前是財經 `https://feeds.feedburner.com/rsscna/finance` 與科技 `…/rsscna/technology`；國際 `intworld`、兩岸 `mainland` 2026-11-03 起也開啟）。每個 feed 固定約 20 則、`pubDate` 帶 +0800 時區，連結就是 cna.com.tw 原文，所以 `url` 直接等於 `link`。`source` 是「中央社」、tier 2 rank A、`queries` 是 `cna_finance`／`cna_technology`；symbols 照標題規則對應（台股三檔 ETF、台積電與兩檔主動 ETF 前十大的台股名稱）。和 Google News 收到的同一篇（來源「中央社 CNA」）合併時以官方 RSS 為準（Google 那則的來源列在 `also`）。分類新聞不受「標題無關每個查詢最多 10 則」的上限影響。`feeds[]` 多 `中央社 RSS：finance` 等項，meta 多 `news/cna`（`status` ok／stale（這次失敗、沿用上一次的標題）／fail、`last` 最新一則的時間、`items`、`feeds_ok`）。依中央社 RSS 使用規範（同意個人、非營利組織之非商業用途；需標示出處「中央通訊社」；RSS 只提供標題、前言與連結，不得擅自引用全文；中央社保留隨時要求停止的權利），這裡只存標題與連結，頂層 `attribution` 標示出處。
- **發布時間可疑**：Google News 重新索引時，會把同一來源的一批舊文標成同一個發布時間（2026-10-26：經濟日報 52 則都是 10/24 17:00，實際是 10/13～10/22）。同一次抓取中（加上上一次輸出留下、還沒改正過的項目，因為同一批舊文下一次可能被標成另一個時間），同一來源有 5 則以上（`news.time_suspect_min`）不同標題的發布時間完全相同，就當成可疑（tier 1 官方不檢查）：沒有原文網址的先解開，再讀原文頁找發布時間（依序 JSON-LD `datePublished`、`article:published_time`、`itemprop=datePublished`、`meta name=date`，最後是網址裡的日期）。找得回來就改正 `published_utc`／`published_taipei`，原本的時間記在 `time_fixed_from`（`published_utc`、`published_taipei`、`by`＝用哪個欄位找回的；其他項目是 `null`），改正後超出 72 小時窗的直接拿掉；找不回來的移出 `items`、放到頂層 `suspect_items`（多 `time_suspect: true`、`suspect_reason`），所以讀 `items` 的程式不會讀到。每次最多 200 則、120 秒（`time_check_max`、`time_check_seconds`），結果依 `id` 存在頂層 `time_check_cache`（保留 14 天，失敗的最多重試 3 次）。統計在 `stats.time_check`（`groups` 哪幾批、`detected`、`fixed`、`changed` 時間真的被改、`fixed_out_of_window`、`removed`、`cached`），meta 的 `news/headlines` 有 `time_suspect_detected`、`time_fixed`、`time_removed`。報紙版只有日期的文章（例如 Taipei Times、聯合的民意論壇標 00:00）也會被偵測，但原文頁確認日期沒錯，時間不變、只多 `time_fixed_from`。
- `tier`：1 官方（Fed、政府與監管機關、交易所、公司 IR 與新聞稿、PR Newswire 等新聞稿通路）、2 主要媒體、3 第一手發言（公司部落格等）、4 其他。依 RSS 的來源網址對照 `config.json` 的 `news.tiers` 判斷。2026-11-06 起財政部（mof.gov.tw）、行政院（ey.gov.tw）列為 tier 1；2026-11-05 起鉅亨網、MoneyDJ、Yahoo股市（tw.stock.yahoo.com）列為 tier 2（rank B），也加進中文的白名單查詢；00981A 的查詢加暱稱「瑤池金母」（標題比對另含「統一台股增長」）。
- `symbols`：只看標題——提到查詢的關鍵字（Nvidia → NVDA、台積電 → 2330 與 TSM 等），或兩檔主動 ETF 前十大的台股名稱（台光電 → 2383）。沒有 symbols 的也保留。
- `topics`：依 `news.topic_rules` 的標題關鍵字（中英文），目前有 fed、tariff、export_controls、china、taiwan、oil、war、cpi、jobs、earnings、antitrust、merger。
- 同標題或字詞重疊 ≥ 80% 的合併成一則，保留等級最高、最早的那則，其他來源列在 `also`。

和約定不同或多出來的地方：

- `window_hours` 是 72（約定範例寫 36）：第二層自己依時間窗篩選。Fed 的 tier 1 項目一律保留 7 天，不受 72 小時限制。
- 多出的欄位：頂層 `generated_at_utc`、`status`（ok／partial）、`tiers`（等級說明）、`stats`（依等級、標的、主題的則數）、`sec_8k`（目前「未啟用」）；`items[]` 的 `source_url`、`rank`（tier 2 再分 A 通訊社與一線財經媒體、B 其他主要財經媒體）、`queries`（找到它的查詢）、`title_queries`（標題提到的查詢）、`title_match`（標題有沒有提到查詢關鍵字或成分股；false 是 Google 依內文找到的，每個查詢最多留 10 則）、`also`。
- tier 3（第一手發言）只能從來源網址判斷（目前是 NVIDIA Blog、NVIDIA Developer 這類），川普 Truth Social、X 不在 RSS 裡，仍要第二層自己查。
- `meta.json` 的 `news/headlines`：`status`、`last`（＝`generated_at_taipei`）、`items`、`by_tier`、`feeds_ok`、`errors`、`url_ok`、`url_total`；`news/fed`：`status`、`last`（最新一則的日期）、`checked_at_taipei`、`items`。meta 只由 news.yml 更新這兩項；fetch.yml 推送時保留它們（`publish.py`）。

### 長週期資料（data/longterm/，回測用）

`longterm.py` 產生，由 `longterm.yml` 排程或手動觸發（排程用 `--only cycle|buffett --skip-if-current`：CSV 已經有今天該有的月份／季度就不抓、不寫；景氣燈號 27 日起應有上個月、之前應有上上個月，巴菲特指標應有季末後滿 64 天的最近一季）。都是無表頭 CSV。**主欄位是最新修正值，不是當時公布的初值**；新月份（新季度）第一次出現時另存初值欄，之後修正不覆蓋。回測用主欄位會有些微前視偏誤；交易訊號請從「發布日的下一個交易日」起才使用。meta：`longterm/tw_business_cycle`、`longterm/buffett_indicator`（`status`、`rows`、`first`、`last`、最新一期數值、`last_release`、`checked_at_taipei` 等）。

**國發會景氣對策信號** `tw_business_cycle.csv`

| 欄 | 說明 |
|---|---|
| month | 資料月份 YYYY-MM（1984-01 起；1982～1983 有指標但沒有燈號分數） |
| score | 綜合判斷分數 9～45（最新修正值） |
| light | 燈號：紅 45～38、黃紅 37～32、綠 31～23、黃藍 22～17、藍 16～9（由分數換算；與來源的燈號文字、代碼逐月核對，不一致記在 meta 的 `light_mismatch`） |
| release_est | 估計發布日：次月 30 日（2 月用月底），遇週末順延，國定假日沒考慮。2025-10～2026-09 實際發布都在次月 27～30 日（例：2026-02 資料 3/30、2026-04 資料 5/28、2026-07 資料 8/27、2026-08 資料 9/29），所以這是偏保守、幾乎不會早於實際的估計。歷史實際發布日在資料裡查不到 |
| release_actual | 實際發布日（只有記錄到初值的月份；2026-08 起）：取查詢系統 JSON 的 `latest_date`（JSON 失敗時用 zip 內檔案日期，可能比實際晚一兩天） |
| initial_score、initial_light | 初值：某個月第一次以「最新一期」出現時的分數與燈號，之後被回溯修正也不動（2026-08 起）。若中間漏了一期、第一次看到時已被修正過，初值留空（meta 的 `missed_initial`） |
| first_seen_taipei | 第一次看到這個月份的台北時間（第一次建檔的歷史月份留空） |

修正紀錄 `tw_business_cycle_revisions.csv`：已有的月份分數改變時加一列 seen_taipei,month,old_score,new_score,old_light,new_light,release（release＝帶來修正的那次發布日），主檔的 score／light 改成新值。meta 有 `revisions_this_run`（例 `2026-08 41→40`）、`revisions_total`、`last_initial_score`、`last_first_seen_taipei`。

- 來源：主要用 data.gov.tw「景氣指標及燈號」（資料集 6099，`https://data.gov.tw/api/v2/rest/dataset/6099` 查下載網址，目前是 ws.ndc.gov.tw 的 zip，約 70 KB，UTF-8 CSV；zip 內檔名是亂碼，用表頭「景氣對策信號綜合分數」找檔）。另外讀國發會景氣指標查詢系統 `https://index.ndc.gov.tw/n/json/data/eco/indicators`（先 GET `/n/zh_tw/data/eco` 拿 cookie 與 csrf-token，再帶 `X-CSRF-TOKEN` POST；SR0005＝分數、SR0030＝燈號代碼 1 藍～5 紅），逐月核對分數，並補 zip 還沒更新的月份（`added_from_api`）。2026-10-28 探測：兩者都到 2026-08（9/29 發布），重疊 512 個月分數完全一致。但查詢系統對 GitHub 機房回 HTTP 403（本機可連，不嘗試繞過），所以在 Actions 上只用 zip（meta 的 `cross_check` 是「只有一個來源」、`warnings` 記 403），`release_actual` 用 zip 內檔案日期（2026-08 那期是 2026-09-29，與實際發布日相同）。
- 更新：月資料，國發會約次月 27～30 日下午發布；每次發布都**回溯修正**歷史資料（2026-09 那期 10/29 發布，同時把 2026-08 從 41 改成 40）。新聞報導的初值與現值對照：2025-09 初值 35 → 現值 34、2026-02 初值 40 → 現值 41、2026-04 初值 39 → 現值 40，常見 ±1 分，有時跨過燈號門檻。
- 使用限制：政府資料開放授權條款第 1 版（可免費利用、可商用，需標示出處「國家發展委員會」）。

**巴菲特指標** `buffett_indicator.csv`

| 欄 | 說明 |
|---|---|
| quarter | 季別 YYYYQn（1951Q4 起；更早的股權市值只有年資料，不收） |
| equities_bn | 美國非金融企業股權市值（十億美元，季末；FRED `NCBEILQ027S` 百萬美元 ÷ 1000，來源 Fed Z.1 L.103） |
| gdp_bn | 名目 GDP（十億美元，季調年率；FRED `GDP`，來源 BEA） |
| ratio_pct | equities_bn ÷ gdp_bn × 100 |
| trend_pct | ln(ratio) 對時間的全期間對數線性趨勢值（用到未來資料，只適合看歷史位置） |
| dev_sigma | (ln(ratio) − 趨勢) ÷ 全期間殘差標準差 |
| dev_sigma_expanding | 只用到該季為止的資料估趨勢與標準差（回測用；前 40 季留空） |
| release | 這一季資料的發布日：1996Q2 起是 Fed Z.1 實際首次發布日，更早的用季末＋90 天估計 |
| release_basis | `z1`（實際）或 `est`（估計） |
| initial_equities_bn、initial_gdp_bn、initial_ratio_pct、initial_dev_sigma_expanding | 這一季第一次出現時的值（2026Q3 起；之前的季度留空，2026Q2 第一次抓到時 GDP 已修正過，不算初值）。GDP 在 Z.1 發布後還會有第三次估計，所以這是「第一次看到」的值，不一定是 BEA 的初估 |
| first_seen_taipei | 第一次看到這一季的台北時間 |

- 來源：FRED `https://fred.stlouisfed.org/graph/fredgraph.csv?id=NCBEILQ027S` 與 `?id=GDP`（免金鑰的 CSV 下載；FRED 會擋瀏覽器 User-Agent，程式用 `market-data/1.0` 的 UA）。發布日：`https://www.federalreserve.gov/releases/z1/release-dates.htm`（每一列有「2026:Q2」與該次發布資料夾日期，目前這期的連結是 current，用頁尾 Last Update）。Wilshire 5000 已從 FRED 下架，不用。
- 更新與落後：季資料，受 Z.1 限制，約季末後 10 週發布（1996Q2 起 121 季：64～107 天，中位數 71 天；2025Q3 延到 2026-01-09 才發布）。GDP 初估約季末後 30 天就有，所以有時 GDP 會比股權市值多一季（meta 的 `gdp_last`、`equity_last`），比率只算兩者都有的季。2026-10-28 探測：最新 2026Q2（2026-09-11 Z.1），下一次約 2026 年 12 月。
- 修正：Z.1 與 GDP 每次發布都會修正過去數季，主欄位是最新值；2026Q3 起有 initial_* 欄。更早季度當時的值要用 ALFRED（需要 API 金鑰，未做）。
- 使用限制：兩個序列在 FRED 標示為 public domain（citation requested）：需註明「Board of Governors of the Federal Reserve System (US)／U.S. Bureau of Economic Analysis, retrieved from FRED, Federal Reserve Bank of St. Louis」，不得暗示 FRED 或 Fed 背書。

## 測試

```bash
python -m unittest discover -s tests
```

用假資料測多數決、單一來源補核對、24 小時品項的收盤截止與週末列、略過判斷、新聞整理、盤中快照、長週期資料的解析與計算（初值寫入、修正不覆蓋初值、重跑不重複寫入、排程略過）、候選 ETF 的類別與排除規則、民國日期與上市滿一年、排名與 window_days、名單變動、成交金額只留 90 天、合併檔表頭與留空、沿用 tw 的日線、抓失敗保留舊檔與 FinMind 節流，不連網；`test_publish.py` 用暫存的 git repo 模擬三個 workflow 同時推送。

## 讀取方式

```bash
curl -sSf https://raw.githubusercontent.com/<帳號>/market-data/main/data/meta.json
```

## 注意

**資料出處與授權（2026-11-03 查）**：證交所 OpenAPI、櫃買中心 OpenAPI 的資料依「政府資料開放授權條款－第 1 版」（https://data.gov.tw/license）使用，出處：臺灣證券交易所、證券櫃檯買賣中心。國發會景氣指標同一授權，出處：國家發展委員會。FinMind 只寫明「教育、非商業用途」，沒有說明能否把取得的資料公開再散布：用到 FinMind 的檔案（data/tw/*_norm.csv 的歷史、data/index/、data/dividends/、data/chips/、data/fx/usdtwd_bot_sell.csv、data/candidates/）使用者 2026-11-12 決定照現有做法放公開 repo。

**證交所資料的使用條款（2026-10-30 查）**：證交所網站使用條款第 6 條禁止「非依臺灣證券交易所同意之方式」以自動程式、爬蟲下載資料，第 8 條未經書面同意不得重製，但證交所已授權政府資料開放平臺的資料除外；證交所 OpenAPI（openapi.twse.com.tw）標示的授權是政府資料開放授權條款（需標示出處）。所以 2026-10-30 起新加的證交所資料（加權指數、報酬指數、除權息預告、上市個股日成交）都走 OpenAPI，歷史部分用 FinMind（教育、非商業用途，未註冊每小時約 300 次）。櫃買中心網站條款相同（第五、七條），也改用櫃買 OpenAPI。2026-11-03 起日線也改走 FinMind＋OpenAPI（見下方各列）。2026-11-12 起的候選 ETF（`candidates.py`）同樣只用 OpenAPI（基金基本資料彙總表 t187ap47_L、STOCK_DAY_ALL）與 FinMind；FinMind 每小時約 300 次，所以候選 ETF 自己節流：兩次請求至少隔 1.5 秒、一次執行最多 250 次，額度用完（402）就整個停、不重試，已補到的成交金額先寫檔，下次只補缺的。第一次要補上市滿一年的每一檔（2026-11-12 本機實測 153 檔、153 次請求，名單內各檔的日線歷史用同一次回應，不再多抓），一次執行就補得完；萬一額度不夠會分到下一次（補完才排名）。補完之後平常只有新進名單的檔需要 FinMind（各一次）；名單內各檔的日線歷史每檔每天抓一次，約 25 次。

**已知限制**：日線的價格都沒有還原配息與分割（`data/us/`、`data/tw/`、`data/candidates/`，以及 `closes.csv`）。0050 在 2025-06-18 一拆四（188.65 → 47.57），跨過分割日的報酬、相關性、跌幅都會失真；用 `closes.csv` 算之前請先檢查單日漲跌是否超過 ±30%。

**ETF 持股（2026-11-06 起不放這裡）**：統一投信網站寫明「任何人未經同意，不得將網站全部或部分內容轉載」，凱基投信網站寫明「未經授權不得複製、修改或散發引用」。所以 `fetch.py` 不再抓持股，改由私人 repo 的 workflow 每天執行 `python holdings.py --out <資料夾>`（00981A 統一投信、009816 凱基投信，程式仍在這個 repo；00411A 已不是關注標的，不再收）。這裡的 `data/holdings/` 保留到新聞晨報改讀私人 repo 為止，之後刪除；git 歷史裡已公開的部分不改寫。

TradingView scanner 不是官方公開 API，改版時可能失效；失效時雷達只少了綜合評分。TradingView 偶爾有錯誤的 K 棒（00411A 的高低點曾出錯，ADX、ATR、Pivot 全部失真），所以雷達的指標一律用 repo 的官方日線計算。
技術面雷達只描述結構，不是投資建議，也不改變排程任務的買區判定。
