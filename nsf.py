"""國安基金新聞稿（財政部「國家金融安定基金訊息」列表）。

2027-01-01 起由 fetch.yml 每天抓（原本是 news.yml 的 news.py）；輸出路徑、格式與 meta 的 news/nsf 都沒變：
  data/news/nsf.json   generated_at_taipei、source、attribution、items[]（date、title、link，新的在前，最新 nsf_max 則）
  meta datasets news/nsf  status、source、last（最新一則的日期）、checked_at_taipei、items

設定在 config.json 的 news.nsf_url、news.nsf_max。讀不到就保留上一次的檔案，meta 標 stale（沒有舊檔則 fail）。
資料出處：財政部；政府資料開放授權條款第 1 版，使用時註明出處。

fetch.yml 與 news.yml 都會推送 data/news：nsf.json 與 news/nsf 只歸 fetch.yml（news.yml 的 publish 排除它們），
對應 publish.py 的 --paths 明列檔案、--take 指定 meta 資料集。
"""
import html
import os
import re
import urllib.parse

from common import DATA, NOW, TPE, http, mark_failed, write_json

PATH = os.path.join(DATA, "news", "nsf.json")
KEY = "news/nsf"
SOURCE = "財政部 國家金融安定基金訊息"
ATTRIBUTION = "資料出處：財政部（國家金融安定基金訊息）；政府資料開放授權條款－第 1 版"


def parse_nsf(raw, base):
    """財政部新聞稿列表頁（表格：序號、標題、發布日期）→ [{date, title, link}]，照頁面順序（新的在前）。"""
    text = html.unescape(raw.decode("utf-8", "replace"))
    out = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.S):
        a = re.search(r'<a[^>]*href="([^"]*cntId=[^"]+)"[^>]*>(.*?)</a>', row, re.S)
        d = re.search(r"<span>\s*(\d{4}-\d{2}-\d{2})\s*</span>", row)
        if a and d:
            out.append({"date": d.group(1), "title": re.sub(r"<[^>]+>|\s+", " ", a.group(2)).strip(),
                        "link": urllib.parse.urljoin(base, a.group(1))})
    return out


def fetch_nsf(cfg, meta):
    """fetch.py 的步驟：(整份 config, META)。沒設定 news.nsf_url 就什麼都不做。"""
    conf = cfg.get("news") or {}
    url = conf.get("nsf_url")
    if not url:
        return
    now = NOW.astimezone(TPE).strftime("%Y-%m-%d %H:%M")
    try:
        code, raw = http(url)
        if code != 200:
            raise RuntimeError(f"HTTP {code}")
        items = parse_nsf(raw, url)
        if not items:
            raise RuntimeError("列表裡沒有新聞稿")
    except Exception as ex:  # noqa: BLE001 — 失敗保留舊檔，不影響其他資料
        mark_failed(meta, KEY, PATH, "國安基金新聞稿", ex)
        meta["datasets"][KEY]["checked_at_taipei"] = now
        return
    doc = {"generated_at_taipei": now, "source": url, "attribution": ATTRIBUTION, "items": items[:conf.get("nsf_max", 10)]}
    write_json(PATH, doc)
    meta["datasets"][KEY] = {"status": "ok", "source": SOURCE, "last": doc["items"][0]["date"],
                             "checked_at_taipei": now, "items": len(doc["items"])}
