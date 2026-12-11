"""台股 ETF 配息（由 fetch.py 在完整抓取時呼叫）。

來源：
  FinMind TaiwanStockDividend（除息交易日、現金股利發放日、每單位現金），近 4 年
  證交所 OpenAPI TWT48U_ALL（上市股票除權除息預告表，政府資料開放授權）：核對即將除息的日期與金額，
      FinMind 還沒有的預告事件也補進來（發放日留空）
代號清單在 config.json 的 dividend_etfs。
除息參考價（2026-12-11 加，晨報算扣息後漲跌用）：FinMind TaiwanStockDividendResult 的 reference_price（除息交易日開盤的參考價），
  config.json 的 ex_reference_etfs 裡的 ETF（009816、00981A）每個事件多一個 reference_price，查不到（還沒除息、
  FinMind 沒有這檔）就是 null；其他 ETF 的事件不加這個欄位。

另一份 data/dividends/tw_stock.json（config.json 的 dividend_stocks，目前只有 2330）用同一套流程與同一個格式
（頂層鍵仍叫 etfs，方便讀 tw_etf.json 的程式直接換檔名；note 與 kind 標明是個股），每個事件都有 reference_price，
現金股利四捨五入到小數 4 位（FinMind 的 7.00000137 是股本變動造成的雜訊，公告金額是 7 元）。

輸出 data/dividends/tw_etf.json：
  etfs[代號].events  每次配息 {ex_date, pay_date, cash, year（民國年度）, source, official_checked}，依除息日排序
  etfs[代號].ttm_cash、ttm_count  除息日在最近 365 天（含今天）的現金合計與次數（算殖利率用）
  etfs[代號].last、next  最近一次已除息、下一次還沒除息的事件
FinMind 視窗以前的事件沿用上一次的檔案，不會因為視窗往後移而消失。
"""
import datetime as dt
import json
import os

from common import DATA, NOW, TPE, finmind, mark_failed, num, roc_ymd, twse_openapi, write_json

OUT = os.path.join(DATA, "dividends", "tw_etf.json")
OUT_STOCK = os.path.join(DATA, "dividends", "tw_stock.json")
YEARS = 4


def load_previous(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh).get("etfs", {})
    except (OSError, ValueError):
        return {}


def from_finmind(rows, nd=6):
    """FinMind 的列 → {除息日: 事件}；只收有現金股利與除息日的。"""
    out = {}
    for x in rows:
        ex = (x.get("CashExDividendTradingDate") or "").strip()
        cash = (num(x.get("CashEarningsDistribution")) or 0) + (num(x.get("CashStatutorySurplus")) or 0)
        if ex and cash > 0:
            out[ex] = {"ex_date": ex, "pay_date": (x.get("CashDividendPaymentDate") or "").strip() or None,
                       "cash": round(cash, nd), "year": x.get("year"), "source": "FinMind", "official_checked": False}
    return out


def from_twse(rows, codes, nd=None):
    """預告表 → {代號: {除息日: (現金或 None)}}；只收「息」或「權息」。"""
    out = {}
    for r in rows:
        code = (r.get("Code") or "").strip()
        if code in codes and "息" in (r.get("Exdividend") or ""):
            cash = num(r.get("CashDividend"))
            out.setdefault(code, {})[roc_ymd(r["Date"])] = cash if cash is None or nd is None else round(cash, nd)
    return out


def reference_prices(rows):
    """FinMind TaiwanStockDividendResult 的列 → {除息日: 參考價}；沒有正的參考價的不收。"""
    out = {}
    for x in rows:
        ref = num(x.get("reference_price"))
        if x.get("date") and ref and ref > 0:
            out[x["date"]] = round(ref, 4)
    return out


def attach_reference(result, refs, prev_events, today):
    """每個事件加 reference_price：這次查到的優先，查不到沿用上一次檔案裡同一天的，都沒有就是 null。
    last、next 與 events 是同一個物件，一起有。回傳還沒有參考價的「已除息」事件日期。"""
    old = {e["ex_date"]: e.get("reference_price") for e in prev_events}
    for e in result["events"]:
        e["reference_price"] = refs.get(e["ex_date"]) if refs.get(e["ex_date"]) is not None else old.get(e["ex_date"])
    return [e["ex_date"] for e in result["events"] if e["reference_price"] is None and e["ex_date"] <= today]


def build(code, fm_events, official, previous, start, today):
    """合併一檔：上一次（視窗以前）← FinMind ← 預告表核對與補充。回傳 (結果, 不一致清單)。"""
    events = {e["ex_date"]: e for e in previous if e["ex_date"] < start}
    events.update(fm_events)
    mismatch = []
    for ex, cash in (official or {}).items():
        if ex in events:
            e = events[ex]
            if cash is not None and abs(cash - e["cash"]) > 1e-6:
                mismatch.append(f"{code} {ex} 預告表 {cash} vs FinMind {e['cash']}")
            else:
                e["official_checked"] = True
        else:
            events[ex] = {"ex_date": ex, "pay_date": None, "cash": cash, "year": None,
                          "source": "證交所除權除息預告表", "official_checked": True}
    evs = [events[k] for k in sorted(events)]
    past = [e for e in evs if e["ex_date"] <= today]
    year_ago = (dt.date.fromisoformat(today) - dt.timedelta(days=365)).isoformat()
    ttm = [e for e in past if e["ex_date"] > year_ago and e["cash"] is not None]
    nxt = [e for e in evs if e["ex_date"] > today]
    return {"events": evs, "ttm_cash": round(sum(e["cash"] for e in ttm), 6), "ttm_count": len(ttm),
            "last": past[-1] if past else None, "next": nxt[0] if nxt else None}, mismatch


def run(cfg, meta, *, key, out, codes, ref_codes, nd, source, note, label, kind=None):
    """抓一組代號的配息，寫 out、填 meta['datasets'][key]。fetch_dividends（ETF）與 fetch_stock_dividends（個股）共用。
    ref_codes：要加 reference_price 的代號（其餘代號的事件不加這個欄位）。nd：現金股利四捨五入的小數位數。"""
    try:
        today = NOW.astimezone(TPE).date()
        start = (today - dt.timedelta(days=round(365.25 * YEARS))).isoformat()
        previous, warn = load_previous(out), []
        try:
            official = from_twse(twse_openapi("exchangeReport/TWT48U_ALL"), set(codes), None if nd == 6 else nd)
        except Exception as ex:  # noqa: BLE001 — 預告表失敗就只用 FinMind
            official = {}
            warn.append(f"證交所 OpenAPI TWT48U_ALL：{ex}")
        etfs, failed, mismatch, ref_failed, ref_missing = {}, [], [], [], {}
        for code in codes:
            prev = (previous.get(code) or {}).get("events") or []
            try:
                fm = from_finmind(finmind("TaiwanStockDividend", code, start), nd)
            except Exception as ex:  # noqa: BLE001 — 這一檔沿用上一次
                failed.append(code)
                warn.append(f"FinMind {code}：{ex}")
                fm = {e["ex_date"]: e for e in prev if e["ex_date"] >= start}
            etfs[code], bad = build(code, fm, official.get(code), prev, start, today.isoformat())
            mismatch += bad
            if code in ref_codes:
                try:
                    refs = reference_prices(finmind("TaiwanStockDividendResult", code, start))
                except Exception as ex:  # noqa: BLE001 — 參考價沿用上一次，這一檔標成沒更新完
                    ref_failed.append(code)
                    warn.append(f"FinMind TaiwanStockDividendResult {code}：{ex}")
                    refs = {}
                miss = attach_reference(etfs[code], refs, prev, today.isoformat())
                if miss:
                    ref_missing[code] = miss
        if len(failed) == len(codes) and codes:
            raise RuntimeError("；".join(warn))
        doc = {"generated_at_taipei": NOW.astimezone(TPE).strftime("%Y-%m-%d %H:%M"), "source": source,
               "since": start, "etfs": etfs, "note": note}
        if kind:
            doc["kind"] = kind
        write_json(out, doc)
        past = [e for v in etfs.values() for e in v["events"] if e["ex_date"] <= today.isoformat()]
        upcoming = sorted((v["next"]["ex_date"], c, v["next"]["cash"]) for c, v in etfs.items() if v["next"])
        checked = sum(1 for c in official.values() for _ in c)
        m = {"status": "stale" if failed or ref_failed else "ok", "source": doc["source"], "codes": len(codes),
             "events": sum(len(v["events"]) for v in etfs.values()),
             "last": max((e["ex_date"] for e in past), default=None),
             "next": [f"{c} {d} {cash if cash is not None else '金額未公布'}" for d, c, cash in upcoming],
             "cross_check": (f"預告表 {checked} 筆，與 FinMind 不一致 {len(mismatch)} 筆" if checked
                             else "預告表目前沒有這幾檔，未核對"),
             "cross_check_ok": (not mismatch) if checked else None}
        if ref_codes:
            m["reference_price_codes"] = [c for c in codes if c in ref_codes]
            m["reference_price_missing"] = {c: v for c, v in ref_missing.items()}
        if mismatch:
            m["mismatch"] = mismatch
        if failed:
            m["failed_codes"] = failed
        if ref_failed:
            m["reference_failed_codes"] = ref_failed
        if warn:
            m["warnings"] = warn
        meta["datasets"][key] = m
    except Exception as ex:  # noqa: BLE001
        mark_failed(meta, key, out, label, ex)


def fetch_dividends(cfg, meta):
    run(cfg, meta, key="dividends/tw_etf", out=OUT, codes=cfg.get("dividend_etfs") or [],
        ref_codes=set(cfg.get("ex_reference_etfs") or []), nd=6, label="ETF 配息",
        source="FinMind TaiwanStockDividend（歷史、發放日）＋證交所 OpenAPI TWT48U_ALL（除權除息預告）",
        note="cash 是每單位現金（元）；ttm_cash 是除息日在最近 365 天的合計。沒有配息紀錄的代號 events 是空的")


def fetch_stock_dividends(cfg, meta):
    codes = cfg.get("dividend_stocks") or []
    run(cfg, meta, key="dividends/tw_stock", out=OUT_STOCK, codes=codes, ref_codes=set(codes), nd=4, kind="stock",
        label="個股配息",
        source="FinMind TaiwanStockDividend（歷史、發放日）＋證交所 OpenAPI TWT48U_ALL（除權除息預告）"
               "＋FinMind TaiwanStockDividendResult（除息參考價）",
        note="格式同 tw_etf.json（頂層鍵仍叫 etfs，內容是個股）。cash 是每股現金（元），四捨五入到小數 4 位；"
             "reference_price 是除息參考價（元），還沒除息或查不到是 null；ttm_cash 是除息日在最近 365 天的合計")
