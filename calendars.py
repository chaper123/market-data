"""Phase 1 ④：行事曆（由 fetch.py 在完整抓取時呼叫；檔名避開標準庫 calendar）。

輸出 data/calendar/calendar.json：
  tw_market  證交所開休市日期：entries（date、name、description、trading＝當天其實有交易，例如「開始交易日」），
             closed（週一～五休市的日期）。證交所 OpenAPI 一次只給一年，年底前就會換成明年的；
             OpenAPI 沒有的年度沿用上一次的檔案（去年起）
  fomc       FOMC 會議（今年與已公布的未來年度）：start、end、sep（Fed 標 *，會公布經濟預測）、note
  earnings   可買個股下次財報日（取自 data/valuation/us.json，來源 Yahoo，is_estimate＝尚未正式公告）
  cpi        未取得：BLS 對 GitHub 機房回 403，尚未找到替代來源
  cbc        台灣央行理監事聯席會議（2026-12-11 加，晨報用）。2027-01-01 起**自動取得**：央行官網的新聞稿 RSS
             （CBC_RSS，網站宣告採政府資料開放授權條款第 1 版、註明出處即可）每年 12 月中旬會有「N年中央銀行理監事聯席會議
             預定日期」一則，說明欄寫了當年全部日期，這裡每次抓、解析出來併進去。各年度日期的來源優先順序：
             RSS 這次抓到的 ＞ 上一次 calendar.json 裡留下的 ＞ config.json 的 cbc.year_dates（手動寫的起點與備援）。
             輸出 dates（今天以後的預定日期，升冪，跨年度）、next（下一次）、sources（各年度的來源新聞稿）。
             RSS 抓不到或解析不出來：沿用上一次的結果（meta 的 auto_check 寫原因）；已經沒有今天以後的日期時 meta 標 stale
某一段失敗時保留上一次的內容，meta 標 stale。
"""
import datetime as dt
import email.utils
import html
import json
import os
import re

from common import DATA, NOW, TPE, get_json, http, mark_failed, write_json

PATH = os.path.join(DATA, "calendar", "calendar.json")
CBC_RSS = "https://www.cbc.gov.tw/tw/rss-302-1.xml"
CBC_TITLE = re.compile(r"(\d{2,3})年中央銀行理監事聯席會議預定日期")
TWSE_OPENAPI = "https://openapi.twse.com.tw/v1/holidaySchedule/holidaySchedule"
FED_URL = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
                                      "nov", "dec"), 1)}


def clean(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


def tw_entry(day, name, desc):
    return {"date": day, "name": clean(name), "description": clean(desc),
            "trading": "開始交易" in name or "最後交易" in name}


def tw_market(today, previous=None):
    """證交所 OpenAPI 開休市日期。證交所網站的使用條款禁止程式下載，2026-11 起不再讀 rwd 版（原本拿來核對今年、
    補明年）。OpenAPI 一次只給一年，12 月就會換成明年的：OpenAPI 有的年度用 OpenAPI，沒有的年度沿用上一次檔案
    裡從去年起的資料（去年的留著，過了元旦，歷史日期才還認得出休市）。今年的兩邊都沒有就算失敗。"""
    year = today.year
    api = get_json(TWSE_OPENAPI)
    entries = [tw_entry(f"{int(x['Date'][:-4]) + 1911}-{x['Date'][-4:-2]}-{x['Date'][-2:]}", x["Name"],
                        x.get("Description")) for x in api]
    api_years = {e["date"][:4] for e in entries}
    if not api_years & {str(year), str(year + 1)}:
        raise RuntimeError(f"OpenAPI 沒有 {year} 或 {year + 1} 年的資料")
    kept = [e for e in (previous or {}).get("entries", [])
            if e["date"][:4] >= str(year - 1) and e["date"][:4] not in api_years]
    entries += kept
    if str(year) not in {e["date"][:4] for e in entries}:
        raise RuntimeError(f"OpenAPI 沒有 {year} 年的資料，上一次的檔案裡也沒有")
    entries.sort(key=lambda e: e["date"])
    closed = sorted({e["date"] for e in entries if not e["trading"]
                     and dt.date.fromisoformat(e["date"]).weekday() < 5})
    m = {"status": "ok", "source": "證交所 OpenAPI holidaySchedule", "rows": len(entries),
         "years": sorted({e["date"][:4] for e in entries}), "last": entries[-1]["date"],
         "next_closed": next((d for d in closed if d >= today.isoformat()), None),
         "cross_check": "單一來源（2026-11 起不再讀證交所網站 rwd 版核對）", "cross_check_ok": None}
    kept_years = [e["date"][:4] for e in kept]
    if str(year) in kept_years:
        m["this_year"] = f"{year} 年沿用上一次的 {kept_years.count(str(year))} 筆（OpenAPI 現在給的是 {'、'.join(sorted(api_years))} 年）"
    if str(year + 1) not in m["years"]:
        m["next_year"] = f"{year + 1} 年還沒有（OpenAPI 公布後自動收錄）"
    elif str(year + 1) in kept_years:
        m["next_year"] = f"{year + 1} 年沿用上一次的 {kept_years.count(str(year + 1))} 筆"
    return {"source": TWSE_OPENAPI, "entries": entries, "closed": closed}, m


def fomc(today):
    status, raw = http(FED_URL)
    if status != 200:
        raise RuntimeError(f"HTTP {status}")
    h = raw.decode("utf-8", "replace")
    out = []
    for panel in h.split('<div class="panel panel-default">')[1:]:
        y = re.search(r"(\d{4}) FOMC Meetings", panel)
        if not y or int(y.group(1)) < today.year:
            continue
        year = int(y.group(1))
        for mon, day in re.findall(r'fomc-meeting__month[^>]*>\s*<strong>([^<]+)</strong>.*?'
                                   r'fomc-meeting__date[^>]*>([^<]+)<', panel, re.S):
            ms = [MONTHS.get(x.strip()[:3].lower()) for x in mon.split("/")]
            ds = [int(x) for x in re.findall(r"\d+", day)]
            if not ds or None in ms:
                continue
            out.append({"start": f"{year}-{ms[0]:02d}-{ds[0]:02d}", "end": f"{year}-{ms[-1]:02d}-{ds[-1]:02d}",
                        "sep": "*" in day, "note": clean(re.sub(r"[\d\-*]", "", day)) or None})
    if not any(x["start"][:4] == str(today.year) for x in out):
        raise RuntimeError(f"找不到 {today.year} 年的會議")
    out.sort(key=lambda x: x["start"])
    nxt = next((x for x in out if x["end"] >= today.isoformat()), None)
    m = {"status": "ok", "source": "federalreserve.gov FOMC calendars", "rows": len(out),
         "years": sorted({x["start"][:4] for x in out}), "last": out[-1]["end"],
         "next": f"{nxt['start']}～{nxt['end']}{'（SEP）' if nxt['sep'] else ''}" if nxt else None,
         "cross_check": "官方單一來源，未核對"}
    return out, m


def earnings():
    snap = json.load(open(os.path.join(DATA, "valuation", "us.json"), encoding="utf-8"))
    out = {s: {"dates": v.get("earnings_dates"), "is_estimate": v.get("is_estimate"),
               "stale": bool(v.get("stale") or v.get("earnings_stale"))}
           for s, v in snap.get("symbols", {}).items() if v.get("earnings_dates")}
    if not out:
        raise RuntimeError("valuation/us.json 沒有財報日")
    return {"source": "Yahoo quoteSummary（經 data/valuation/us.json）", "fetched_at_taipei": snap.get("fetched_at_taipei"),
            "symbols": out}


def _tag(item, name):
    m = re.search(rf"<{name}>(.*?)</{name}>", item, re.S)
    return re.sub(r"<!\[CDATA\[|\]\]>", "", m.group(1)).strip() if m else ""


def _year_days(y, ds):
    """某一年度的預定日期：日期格式對、升冪、不重複、都在 y 年，否則丟 RuntimeError。"""
    try:
        days = [dt.date.fromisoformat(d) for d in ds]
    except (TypeError, ValueError) as ex:
        raise RuntimeError(f"cbc.year_dates[{y}] 日期格式錯：{ex}") from ex
    if not days or days != sorted(set(days)) or any(str(d.year) != str(y) for d in days):
        raise RuntimeError(f"cbc.year_dates[{y}] 要有日期、升冪、不重複，且都在 {y} 年")
    return [d.isoformat() for d in days]


def cbc_announced(raw):
    """央行新聞稿 RSS（bytes）→ ({西元年: {dates, url, title, published}}, [解析不了的說明])。
    只看標題是「N年中央銀行理監事聯席會議預定日期」的項目；日期取說明欄「如下」之後、「並將」之前的「N年M月D日」
    （民國年），要求都在 N 年、升冪不重複。同一年有好幾則時用發布較晚的。整份 RSS 沒有任何項目就丟例外。"""
    text = raw.decode("utf-8", "replace")
    items = re.findall(r"<item>(.*?)</item>", text, re.S)
    if not items:
        raise RuntimeError("RSS 沒有任何項目")
    found, problems = {}, []
    for it in items:
        title = clean(html.unescape(_tag(it, "title")))
        m = CBC_TITLE.fullmatch(title)
        if not m:
            continue
        roc = int(m.group(1))
        body = re.sub(r"\s+", " ", html.unescape(clean(_tag(it, "description"))))
        body = re.split(r"並將|備註", body.split("如下", 1)[-1])[0]
        days = []
        for y, mo, d in re.findall(r"(\d{2,3})年\s*(\d{1,2})月\s*(\d{1,2})日", body):
            try:
                days.append(dt.date(int(y) + 1911, int(mo), int(d)))
            except ValueError:
                days.append(None)
        if not days or None in days or days != sorted(set(days)) or any(d.year != roc + 1911 for d in days):
            problems.append(f"「{title}」的日期解析不出來：{body[:80]}")
            continue
        try:
            published = email.utils.parsedate_to_datetime(_tag(it, "pubDate")).astimezone(TPE).date().isoformat()
        except (TypeError, ValueError):
            published = None
        year = str(roc + 1911)
        if year not in found or (published or "") >= (found[year]["published"] or ""):
            found[year] = {"dates": [d.isoformat() for d in days], "url": _tag(it, "link") or None, "title": title,
                           "published": published}
    return found, problems


def cbc(conf, today, announced=None, previous=None):
    """各年度預定日期 → calendar.json 的 cbc 與 meta。來源優先順序：announced（這次從央行 RSS 抓到的）＞
    previous（上一次 calendar.json 的 cbc，裡面自動抓過的會留著）＞ conf（config.json 的 cbc，手動寫的起點與備援）。
    conf 的日期格式錯、沒有 url 或年度對不上就丟例外；previous 裡壞掉的年度直接略過。announced 是 None 表示這次沒抓成功。"""
    if not isinstance(conf, dict) or not conf.get("url") or not isinstance(conf.get("year_dates"), dict):
        raise RuntimeError("config.json 沒有 cbc（url、year_dates）")
    years = {str(y): _year_days(y, ds) for y, ds in conf["year_dates"].items()}
    sources = {str(y): dict(v) for y, v in (conf.get("year_sources") or {}).items() if isinstance(v, dict)}
    prev = previous if isinstance(previous, dict) else {}
    for y, ds in (prev.get("year_dates") or {}).items():
        try:
            years[str(y)] = _year_days(y, ds)
        except RuntimeError:
            continue
        if isinstance((prev.get("sources") or {}).get(y), dict):
            sources[str(y)] = dict(prev["sources"][y])
    for y, v in (announced or {}).items():
        years[y] = _year_days(y, v["dates"])
        sources[y] = {k: v[k] for k in ("url", "title", "published") if v.get(k)}
    years = dict(sorted(years.items()))
    sources = {y: sources[y] for y in years if y in sources}
    allp = sorted(d for ds in years.values() for d in ds)
    upcoming = [d for d in allp if d >= today.isoformat()]
    latest = sources[max(sources)] if sources else {}
    checked = today.isoformat() if announced is not None else conf.get("checked")
    out = {"name": "中央銀行理監事聯席會議", "url": latest.get("url") or conf["url"],
           "source_title": latest.get("title") or conf.get("source_title"), "checked": checked,
           "dates": upcoming, "next": upcoming[0] if upcoming else None, "year_dates": years, "sources": sources,
           "attribution": "資料出處：中央銀行（新聞稿）；政府資料開放授權條款－第 1 版",
           "note": "自動取得（央行新聞稿 RSS）；dates 是今天以後的預定日期；會後舉行記者會；央行每年 12 月中旬公布隔年日期；"
                   "config.json 的 cbc 是手動寫的備援"}
    m = {"status": "ok" if upcoming else "stale", "source": CBC_RSS, "rows": len(allp), "years": sorted(years),
         "last": allp[-1], "next": out["next"], "checked": checked,
         "cross_check": "官方單一來源（央行新聞稿 RSS）；config.json 的 cbc 為備援"}
    if not upcoming:
        m["error"] = "已經沒有今天以後的預定日期，央行還沒公布下一年度，或這次沒有抓到；config.json 的 cbc.year_dates 可手動補進"
    return out, m


def fetch_calendar(cfg, meta):
    today = NOW.astimezone(TPE).date()
    try:
        old = json.load(open(PATH, encoding="utf-8"))
    except Exception:  # noqa: BLE001
        old = {}
    cal = {"generated_at_taipei": NOW.astimezone(TPE).strftime("%Y-%m-%d %H:%M")}
    for name, key, fn in (("tw_market", "calendar/tw_holidays", tw_market), ("fomc", "calendar/fomc", fomc)):
        try:
            cal[name], meta["datasets"][key] = fn(today, old.get(name)) if name == "tw_market" else fn(today)
        except Exception as ex:  # noqa: BLE001
            if name in old:
                cal[name] = old[name]
            mark_failed(meta, key, PATH, f"calendar {name}", ex)
    try:
        cal["earnings"] = earnings()
    except Exception as ex:  # noqa: BLE001
        meta["errors"].append(f"calendar earnings: {ex}")
        if "earnings" in old:
            cal["earnings"] = dict(old["earnings"], stale=True)
    cal["cpi"] = {"status": "未取得", "reason": "BLS 時程頁對 GitHub 機房回 403，尚未找到替代來源"}
    announced, auto_note = None, None
    try:
        status, raw = http(CBC_RSS)
        if status != 200:
            raise RuntimeError(f"HTTP {status}")
        announced, problems = cbc_announced(raw)
        auto_note = "；".join(problems) or None
    except Exception as ex:  # noqa: BLE001 — 抓不到就沿用上一次的結果
        announced, auto_note = None, f"失敗：{ex}"
    try:
        cal["cbc"], meta["datasets"]["calendar/cbc"] = cbc(cfg.get("cbc"), today, announced, old.get("cbc"))
        m = meta["datasets"]["calendar/cbc"]
        m["auto_check_ok"] = auto_note is None
        m["auto_check"] = auto_note or (f"RSS 裡有 {len(announced)} 個年度的預定日期公告：{'、'.join(sorted(announced))}"
                                        if announced else "RSS 裡沒有預定日期公告（沿用上一次與 config.json）")
    except Exception as ex:  # noqa: BLE001
        if "cbc" in old:
            cal["cbc"] = old["cbc"]
        mark_failed(meta, "calendar/cbc", PATH, "calendar cbc", ex)
    write_json(PATH, cal)
