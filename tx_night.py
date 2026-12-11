"""Phase 1：台指期（TX）夜盤收盤（由 fetch.py 在完整抓取時呼叫）。2026-12-11 加，晨報 v4.2b 要用。

輸出 data/futures/tx_night.csv（有表頭，逐場累積，每場夜盤一列）：
  date          FinMind 的交易日（夜盤算在「下一個交易日」：週一～四晚上的夜盤是隔天，週五晚上的是下週一）
  session_date  夜盤開始的那天晚上（＝date 之前最近一個日盤交易日）。例：session_date 2026-12-10 的夜盤，date 是 2026-12-11
  contract      近月合約（YYYYMM），夜盤當天掛牌的最小月份；結算日（每月第三個週三）之後下一場夜盤自然換到下個月
  open, high, low, close   夜盤開高低收（點）
  change, change_pct       對前一個日盤結算價的漲跌（點、%），FinMind 的 spread、spread_per 原樣

來源：FinMind TaiwanFuturesDaily（data_id=TX，trading_session=after_market）。FinMind 的 contract_date 還夾雜
價差單（例 202612/202701），只收剛好 6 位數字的單一月份合約。日盤（trading_session=position）的列只用來認交易日
與核對：夜盤收盤減漲跌，要等於前一個日盤同合約的結算價（核對不過記在 meta 的 warnings，不擋寫入）。

夜盤台北隔天 05:00 收盤，所以只收「夜盤已經結束」的場次（session_date 的下一個日曆日 05:05 之後）。
抓不到：保留舊檔、meta 標 stale。
"""
import datetime as dt
import os
import re

from common import DATA, NOW, TPE, finmind, mark_failed, num, read_rows, write_rows

PATH = os.path.join(DATA, "futures", "tx_night.csv")
KEY = "futures/tx_night"
SOURCE = "FinMind TaiwanFuturesDaily（TX，after_market，近月）"
HEADER = ["date", "session_date", "contract", "open", "high", "low", "close", "change", "change_pct"]
BACKFILL_DAYS = 75   # 檔案不存在時往前補幾天
REFETCH_DAYS = 14    # 檔案已有時，從最後一列往前重抓幾天（要靠日盤列認前一個交易日，也順便吃到來源的修正）
SESSION_END = dt.time(5, 5)  # 夜盤台北 05:00 收盤，多留 5 分鐘


def fmt(x):
    """整數值寫成整數（37695.0 → 37695），其餘原樣。"""
    return int(x) if x == int(x) else x


def expected_night(now):
    """台指期夜盤：now（時區化的時間）當下最近一場已收盤的夜盤，是哪個交易日（date 欄）。
    夜盤台北隔天 05:00 收盤（週五晚上的是週六 05:00），算在下一個平日；不考慮假日，遇假日永遠比這天舊。"""
    now = now.astimezone(TPE)
    for k in range(8):
        p = now.date() - dt.timedelta(days=k)
        if p.weekday() >= 5:
            continue
        end = dt.datetime.combine(p + dt.timedelta(days=1), SESSION_END, tzinfo=TPE)
        if end <= now:
            d = p + dt.timedelta(days=1)
            while d.weekday() >= 5:
                d += dt.timedelta(days=1)
            return d.strftime("%Y-%m-%d")
    return ""


def build(fm_rows, now=None):
    """把 FinMind 的 TX 列轉成夜盤列。回傳 (rows, warnings)，rows 依 date 排序、每列是 HEADER 順序的串列。
    沒有前一個日盤交易日可認的（視窗最前面的一天）、夜盤還沒結束的、沒有成交（close 為 0）的都不產生。"""
    now = (now or NOW).astimezone(TPE)
    days = sorted({r["date"] for r in fm_rows if r.get("trading_session") == "position"})
    settle = {(r["date"], r["contract_date"]): num(r.get("settlement_price"))
              for r in fm_rows if r.get("trading_session") == "position"}
    night = {}
    for r in fm_rows:
        c = str(r.get("contract_date") or "")
        if r.get("trading_session") == "after_market" and re.fullmatch(r"\d{6}", c):
            night.setdefault(r["date"], []).append(r)
    rows, warns = [], []
    for d in sorted(night):
        prev = [x for x in days if x < d]
        if not prev:
            continue
        p = prev[-1]
        end = dt.datetime.combine(dt.date.fromisoformat(p) + dt.timedelta(days=1), SESSION_END, tzinfo=TPE)
        if now < end:
            continue
        # 先篩有成交的列再取最小月份：到期後那天 FinMind 可能還列著已到期的合約（沒成交、close=0），
        # 先取最小月份會選到它、整場被跳過，換月那一場（結算日隔天）的夜盤就漏了
        cands = []
        for x in night[d]:
            v = tuple(num(x.get(k)) for k in ("open", "max", "min", "close", "spread", "spread_per"))
            if v[3] and None not in v:
                cands.append((x, v))
        if not cands:
            continue
        r, (o, h, lo, c, chg, pct) = min(cands, key=lambda t: t[0]["contract_date"])
        base = settle.get((p, r["contract_date"]))
        if base is None:
            warns.append(f"{d} 找不到前一個日盤（{p}）{r['contract_date']} 的結算價，無法核對漲跌")
        elif abs((c - chg) - base) > 0.5:
            warns.append(f"{d} 收 {fmt(c)}、漲跌 {fmt(chg)}，與前日盤結算價 {fmt(base)} 對不上")
        rows.append([d, p, r["contract_date"], fmt(o), fmt(h), fmt(lo), fmt(c), fmt(chg), pct])
    return rows, warns


def merge(old, new):
    """依 date 合併：新抓到的日期以新的為準，其他舊列保留。old、new 都是不含表頭的串列。"""
    by = {r[0]: r for r in old}
    by.update({r[0]: r for r in new})
    return [by[d] for d in sorted(by)]


def fetch_tx_night(cfg, meta):
    try:
        today = NOW.astimezone(TPE).date()
        old = [r for r in read_rows(PATH) if r[0] != HEADER[0]]
        start = (dt.date.fromisoformat(old[-1][0]) - dt.timedelta(days=REFETCH_DAYS)) if old \
            else today - dt.timedelta(days=BACKFILL_DAYS)
        fm = finmind("TaiwanFuturesDaily", "TX", start.isoformat())
        new, warns = build(fm)
        if not new and not old:
            raise RuntimeError("沒有任何夜盤資料")
        rows = merge(old, new)
        write_rows(PATH, [HEADER] + rows)
        last = rows[-1]
        want = expected_night(NOW)
        meta["datasets"][KEY] = {
            "status": "ok" if last[0] >= want else "stale", "source": SOURCE, "rows": len(rows), "first": rows[0][0], "last": last[0],
            "last_session_date": last[1], "contract": last[2], "last_close": last[6], "last_change": last[7],
            "last_change_pct": last[8], "checked_at_taipei": NOW.astimezone(TPE).strftime("%Y-%m-%d %H:%M"),
            "cross_check": "夜盤收盤減漲跌＝前一個日盤同合約結算價" + ("，有 %d 筆對不上" % len(warns) if warns else "，全部一致"),
            "cross_check_ok": not warns, "warnings": warns[-10:]}
        if last[0] < want:
            meta["datasets"][KEY]["error"] = f"最後一列是 {last[0]}，現在應該有 {want} 的夜盤（FinMind 還沒更新，或休市日）"
    except Exception as ex:  # noqa: BLE001
        mark_failed(meta, KEY, PATH, "futures tx_night", ex)
