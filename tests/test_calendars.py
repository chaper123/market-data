"""calendars.tw_market（證交所 OpenAPI 開休市日）測試，全部用假資料、不連網。

執行：python -m unittest discover -s tests（在 repo 根目錄）
"""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import calendars  # noqa: E402

API = [{"Date": "1151225", "Name": "行憲紀念日", "Description": "依規定放假1日"},
       {"Date": "1150102", "Name": "開始交易日", "Description": "國曆新年開始交易"}]
NEXT = {"date": "2027-01-01", "name": "中華民國開國紀念日", "description": "", "trading": False}


class CalendarTest(unittest.TestCase):
    def test_keeps_next_year_from_previous_file(self):
        with mock.patch.object(calendars, "get_json", lambda url, **kw: API):
            cal, m = calendars.tw_market(dt.date(2026, 12, 20), {"entries": [NEXT]})
        self.assertEqual([e["date"] for e in cal["entries"]], ["2026-01-02", "2026-12-25", "2027-01-01"])
        self.assertEqual(cal["closed"], ["2026-12-25", "2027-01-01"])  # 開始交易日不算休市
        self.assertEqual(m["next_year"], "2027 年沿用上一次的 1 筆")

    def test_openapi_next_year_wins_and_wrong_year_fails(self):
        api = API + [{"Date": "1160101", "Name": "開國紀念日", "Description": ""}]
        with mock.patch.object(calendars, "get_json", lambda url, **kw: api):
            cal, m = calendars.tw_market(dt.date(2026, 12, 20), {"entries": [NEXT]})
        self.assertEqual([e["name"] for e in cal["entries"] if e["date"] == "2027-01-01"], ["開國紀念日"])
        self.assertNotIn("next_year", m)
        with mock.patch.object(calendars, "get_json", lambda url, **kw: API), self.assertRaises(RuntimeError):
            calendars.tw_market(dt.date(2027, 1, 2), None)


def roc(date, name, desc=""):
    return {"Date": date, "Name": name, "Description": desc}


SETTLE = "市場無交易，僅辦理結算交割作業。"
SPRING = "農曆除夕及春節"
QINGMING = "兒童節及民族掃墓節"
# 2026-12-16 證交所 OpenAPI 實際回傳的 116 年 29 筆（日期與名稱照原文，說明欄省略）
API_2027 = [roc(d, n) for d, n in (
    ("1160101", "中華民國開國紀念日"), ("1160104", "國曆新年開始交易日"), ("1160201", "農曆春節前最後交易日"),
    ("1160202", SETTLE), ("1160203", SETTLE),
    ("1160204", SPRING), ("1160205", SPRING), ("1160206", SPRING), ("1160207", SPRING), ("1160208", SPRING),
    ("1160209", SPRING), ("1160210", SPRING), ("1160211", "農曆春節後開始交易日"),
    ("1160228", "和平紀念日"), ("1160301", "和平紀念日"),
    ("1160404", QINGMING), ("1160405", QINGMING), ("1160406", QINGMING),
    ("1160430", "勞動節"), ("1160501", "勞動節"), ("1160609", "端午節"), ("1160915", "中秋節"),
    ("1160928", "孔子誕辰紀念日/ 教師節"), ("1161010", "國慶日"), ("1161011", "國慶日"),
    ("1161025", "臺灣光復暨金門古寧頭大捷紀念日"), ("1161224", "行憲紀念日"), ("1161225", "行憲紀念日"),
    ("1161231", "117年中華民國開國紀念日"))]
CLOSED_2027 = ["2027-" + d for d in (
    "01-01", "02-02", "02-03", "02-04", "02-05", "02-08", "02-09", "02-10", "03-01", "04-05", "04-06", "04-30",
    "06-09", "09-15", "09-28", "10-11", "10-25", "12-24", "12-31")]
PREV_2026 = {"entries": [
    {"date": "2025-12-25", "name": "行憲紀念日", "description": "", "trading": False},
    {"date": "2026-01-02", "name": "國曆新年開始交易日", "description": "", "trading": True},
    {"date": "2026-02-12", "name": "市場無交易，僅辦理結算交割作業", "description": "", "trading": False},
    {"date": "2026-12-25", "name": "行憲紀念日", "description": "依規定放假1日。", "trading": False}]}


class NextYearOnlyTest(unittest.TestCase):
    """12 月 OpenAPI 換成明年之後：收明年、今年沿用上一次的檔案。"""

    def run_tw(self, today, previous, api=API_2027):
        with mock.patch.object(calendars, "get_json", lambda url, **kw: api):
            return calendars.tw_market(today, previous)

    def test_2027_closed_days_exactly(self):
        cal, m = self.run_tw(dt.date(2026, 12, 16), PREV_2026)
        self.assertEqual([d for d in cal["closed"] if d.startswith("2027")], CLOSED_2027)
        self.assertEqual((m["status"], m["last"], m["next_closed"]), ("ok", "2027-12-31", "2026-12-25"))
        self.assertIn("2026 年沿用上一次的 3 筆", m["this_year"])
        self.assertNotIn("next_year", m)

    def test_2027_spring_festival_and_qingming_are_closed(self):
        closed = set(self.run_tw(dt.date(2026, 12, 16), PREV_2026)[0]["closed"])
        for d in ("2027-02-04", "2027-02-05", "2027-02-08", "2027-02-09", "2027-02-10", "2027-04-05", "2027-04-06"):
            self.assertIn(d, closed)
        for d in ("2027-02-01", "2027-02-11", "2027-04-07"):
            self.assertNotIn(d, closed)

    def test_settlement_only_days_keep_official_name(self):
        cal = self.run_tw(dt.date(2026, 12, 16), PREV_2026)[0]
        names = {e["date"]: e["name"] for e in cal["entries"]}
        self.assertEqual((names["2027-02-02"], names["2027-02-03"]), (SETTLE, SETTLE))
        self.assertEqual([d for d in CLOSED_2027 if "結算交割" in names[d]], ["2027-02-02", "2027-02-03"])

    def test_current_year_kept_and_older_than_last_year_dropped(self):
        cal = self.run_tw(dt.date(2026, 12, 16), PREV_2026)[0]
        self.assertIn("2026-02-12", cal["closed"])
        self.assertIn("2025-12-25", cal["closed"])
        cal2 = self.run_tw(dt.date(2027, 1, 2), cal)[0]
        self.assertIn("2026-12-25", cal2["closed"])
        self.assertNotIn("2025-12-25", cal2["closed"])

    def test_next_year_only_without_current_year_anywhere_fails(self):
        for prev in (None, {"entries": []}):
            with self.assertRaises(RuntimeError):
                self.run_tw(dt.date(2026, 12, 16), prev)

    def test_empty_response_fails(self):
        with self.assertRaises(RuntimeError):
            self.run_tw(dt.date(2026, 12, 16), PREV_2026, api=[])


CBC = {"url": "https://www.cbc.gov.tw/tw/cp-302-189514-82841-1.html", "source_title": "115年中央銀行理監事聯席會議預定日期",
       "checked": "2026-12-11",
       "year_dates": {"2026": ["2026-03-19", "2026-06-18", "2026-09-17", "2026-12-17"]}}


def rss_item(title, body_lines, pub="Thu, 17 Dec 2026 08:56:00 GMT", link="https://www.cbc.gov.tw/tw/cp-302-197354-6795d-1.html"):
    """央行新聞稿 RSS 的一個 item：說明欄是 CDATA 包的 HTML（標題、發布日期、日期每行一段）。"""
    paras = "".join(f"<p>{x}</p>\n\n" for x in body_lines)
    return (f"<item><title><![CDATA[{title}]]></title><link>{link}</link><description><![CDATA[<div>\n"
            f"<p><strong>中央銀行新聞稿&nbsp;</strong>&nbsp; &nbsp; 115年12月17日發布</p>\n\n"
            f"<p>&lt;網址：https://www.cbc.gov.tw&gt;&nbsp;&nbsp;（115）新聞發布第203號</p>\n</div>\n\n{paras}]]></description>"
            f"<pubDate>{pub}</pubDate><source url=\"text\">{link}</source></item>")


def rss(*items):
    return ('<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel><title><![CDATA[新聞稿]]></title>'
            + "".join(items) + "</channel></rss>").encode("utf-8")


T2027 = "116年中央銀行理監事聯席會議預定日期"
ITEM_2027 = rss_item(T2027, ["116年中央銀行理監事聯席會議預定日期", "茲預定本行116年理監事聯席會議日期如下：", "116年3月18日",
                             "116年6月17日", "116年9月23日", "116年12月16日", "並將於會後舉行新聞記者會。", "備註：",
                             "業務聯繫單位：秘書處機要科　電話：（02）2357-1502"])
ITEM_2026 = rss_item("115年中央銀行理監事聯席會議預定日期",
                     ["茲預定本行115年理監事聯席會議日期如下：", "115年3月19日", "115年6月18日", "115年9月17日",
                      "115年12月17日", "並將於會後舉行新聞記者會。"], pub="Thu, 18 Dec 2025 08:33:00 GMT",
                     link="https://www.cbc.gov.tw/tw/cp-302-189514-82841-1.html")
OTHER = rss_item("115年11月準備貨幣", ["115年11月底 2,000 億元", "115年12月1日"], pub="Thu, 31 Dec 2026 08:20:00 GMT",
                 link="https://www.cbc.gov.tw/tw/cp-302-197316-64749-1.html")


class CbcAnnouncedTest(unittest.TestCase):
    def test_parses_official_item(self):
        found, problems = calendars.cbc_announced(rss(OTHER, ITEM_2027, ITEM_2026))
        self.assertEqual(problems, [])
        self.assertEqual(found["2027"], {"dates": ["2027-03-18", "2027-06-17", "2027-09-23", "2027-12-16"],
                                         "url": "https://www.cbc.gov.tw/tw/cp-302-197354-6795d-1.html",
                                         "title": T2027, "published": "2026-12-17"})
        self.assertEqual(found["2026"]["dates"], ["2026-03-19", "2026-06-18", "2026-09-17", "2026-12-17"])
        self.assertEqual(found["2026"]["published"], "2025-12-18")
        self.assertEqual(sorted(found), ["2026", "2027"])  # 沒有把發布日期（115年12月17日發布）當成開會日

    def test_unrelated_items_only(self):
        self.assertEqual(calendars.cbc_announced(rss(OTHER)), ({}, []))

    def test_later_announcement_for_same_year_wins(self):
        revised = rss_item(T2027, ["如下：", "116年3月18日", "116年6月17日", "116年9月24日", "116年12月16日", "並將於會後"],
                           pub="Mon, 05 Jul 2027 01:00:00 GMT", link="https://www.cbc.gov.tw/tw/cp-302-999999-x-1.html")
        for order in ((ITEM_2027, revised), (revised, ITEM_2027)):
            found, _ = calendars.cbc_announced(rss(*order))
            self.assertEqual(found["2027"]["dates"][2], "2027-09-24")
            self.assertTrue(found["2027"]["url"].endswith("999999-x-1.html"))

    def test_bad_items_are_reported_not_used(self):
        bad = {
            "year mismatch": rss_item(T2027, ["如下：", "115年3月19日", "115年6月18日", "並將於會後"]),
            "not ascending": rss_item(T2027, ["如下：", "116年6月17日", "116年3月18日", "並將於會後"]),
            "no dates": rss_item(T2027, ["如下：", "另行公告", "並將於會後"]),
            "impossible day": rss_item(T2027, ["如下：", "116年2月30日", "並將於會後"]),
        }
        for label, item in bad.items():
            found, problems = calendars.cbc_announced(rss(item, ITEM_2026))
            self.assertEqual(sorted(found), ["2026"], label)  # 好的那則照樣收
            self.assertEqual(len(problems), 1, label)
            self.assertIn(T2027, problems[0])

    def test_empty_feed_raises(self):
        for raw in (b"", b"<html>maintenance</html>", rss()):
            with self.assertRaises(RuntimeError):
                calendars.cbc_announced(raw)


class CbcTest(unittest.TestCase):
    def test_upcoming_dates_and_meta(self):
        out, m = calendars.cbc(CBC, dt.date(2026, 12, 11))
        self.assertEqual((out["dates"], out["next"]), (["2026-12-17"], "2026-12-17"))
        self.assertEqual(out["url"], CBC["url"])
        self.assertEqual(out["year_dates"]["2026"][0], "2026-03-19")
        self.assertEqual((m["status"], m["rows"], m["last"], m["next"], m["years"]), ("ok", 4, "2026-12-17", "2026-12-17", ["2026"]))

    def test_meeting_day_itself_still_counts(self):
        out, m = calendars.cbc(CBC, dt.date(2026, 12, 17))
        self.assertEqual(out["dates"], ["2026-12-17"])

    def test_after_last_date_marks_stale_to_remind(self):
        out, m = calendars.cbc(CBC, dt.date(2026, 12, 18))
        self.assertEqual((out["dates"], out["next"], m["status"]), ([], None, "stale"))
        self.assertIn("補進", m["error"])

    def test_next_year_is_merged_when_added(self):
        conf = {**CBC, "year_dates": {**CBC["year_dates"], "2027": ["2027-03-18", "2027-06-17"]}}
        out, m = calendars.cbc(conf, dt.date(2026, 12, 18))
        self.assertEqual((out["dates"], m["status"], m["years"]), (["2027-03-18", "2027-06-17"], "ok", ["2026", "2027"]))

    def test_announced_beats_previous_beats_config(self):
        prev = {"year_dates": {"2026": ["2026-03-19", "2026-06-18", "2026-09-17", "2026-12-18"],
                               "2027": ["2027-03-18", "2027-06-17", "2027-09-22", "2027-12-16"]},
                "sources": {"2027": {"url": "https://old", "title": "舊的"}}}
        ann = {"2027": {"dates": ["2027-03-18", "2027-06-17", "2027-09-23", "2027-12-16"], "url": "https://new",
                        "title": T2027, "published": "2026-12-17"}}
        out, m = calendars.cbc(CBC, dt.date(2027, 1, 1), ann, prev)
        self.assertEqual(out["year_dates"]["2026"][3], "2026-12-18")  # previous 蓋過 config
        self.assertEqual(out["year_dates"]["2027"][2], "2027-09-23")  # announced 蓋過 previous
        self.assertEqual((out["url"], out["sources"]["2027"]["title"], out["checked"]), ("https://new", T2027, "2027-01-01"))
        self.assertEqual((out["next"], m["status"], m["years"], m["source"]), ("2027-03-18", "ok", ["2026", "2027"], calendars.CBC_RSS))

    def test_previous_auto_years_survive_when_fetch_failed(self):
        prev = {"year_dates": {"2027": ["2027-03-18", "2027-06-17"]}, "sources": {"2027": {"url": "https://old", "title": "舊的"}}}
        out, m = calendars.cbc(CBC, dt.date(2027, 1, 1), None, prev)
        self.assertEqual((out["dates"], out["url"], m["status"]), (["2027-03-18", "2027-06-17"], "https://old", "ok"))
        self.assertEqual(out["checked"], CBC["checked"])  # 沒抓成功就不更新「上次對照日」

    def test_broken_previous_year_is_skipped(self):
        prev = {"year_dates": {"2027": ["2027-13-01"], "2028": ["2028-03-16"]}}
        out, _ = calendars.cbc(CBC, dt.date(2027, 1, 1), None, prev)
        self.assertEqual(sorted(out["year_dates"]), ["2026", "2028"])

    def test_announced_with_bad_dates_raises(self):
        with self.assertRaises(RuntimeError):
            calendars.cbc(CBC, dt.date(2027, 1, 1), {"2027": {"dates": ["2027-06-17", "2027-03-18"]}}, None)

    def test_bad_config_raises(self):
        for bad in (None, {}, {"url": "x"}, {**CBC, "year_dates": {"2026": ["2026-13-01"]}},
                    {**CBC, "year_dates": {"2026": ["2026-06-18", "2026-03-19"]}},
                    {**CBC, "year_dates": {"2026": ["2027-03-18"]}}, {**CBC, "year_dates": {"2026": []}}):
            with self.assertRaises(RuntimeError, msg=str(bad)):
                calendars.cbc(bad, dt.date(2026, 12, 11))

    def test_real_config_has_official_dates(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "config.json"), encoding="utf-8") as fh:
            conf = json.load(fh)["cbc"]
        self.assertEqual(conf["year_dates"]["2026"], ["2026-03-19", "2026-06-18", "2026-09-17", "2026-12-17"])
        self.assertEqual(conf["year_dates"]["2027"], ["2027-03-18", "2027-06-17", "2027-09-23", "2027-12-16"])
        self.assertTrue(conf["url"].startswith("https://www.cbc.gov.tw/"))
        for y, src in conf["year_sources"].items():
            self.assertTrue(src["url"].startswith("https://www.cbc.gov.tw/tw/cp-302-") and str(int(y) - 1911) in src["title"])
        out, m = calendars.cbc(conf, dt.date(2027, 1, 1))  # 設定檔本身要能通過驗證
        self.assertEqual((out["next"], m["status"]), ("2027-03-18", "ok"))

    def test_config_agrees_with_official_rss_format(self):
        """設定檔手寫的兩年，跟官網 RSS 公布的內容（上面的 fixture）一致。"""
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "config.json"), encoding="utf-8") as fh:
            conf = json.load(fh)["cbc"]
        found, _ = calendars.cbc_announced(rss(ITEM_2027, ITEM_2026))
        self.assertEqual({y: v["dates"] for y, v in found.items()}, conf["year_dates"])
        self.assertEqual({y: v["url"] for y, v in found.items()}, {y: v["url"] for y, v in conf["year_sources"].items()})


class FetchCalendarCbcTest(unittest.TestCase):
    """fetch_calendar 把 cbc 寫進 calendar.json、不影響其他段，設定壞掉時沿用上一次並標 stale。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "calendar.json")
        for target, val in (("PATH", self.path), ("NOW", dt.datetime(2026, 12, 11, 8, 0, tzinfo=dt.timezone.utc))):
            p = mock.patch.object(calendars, target, val)
            p.start()
            self.addCleanup(p.stop)
        for name, ret in (("tw_market", ({"entries": [], "closed": []}, {"status": "ok"})),
                          ("fomc", ([], {"status": "ok"}))):
            p = mock.patch.object(calendars, name, lambda *a, _r=ret: _r)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(calendars, "earnings", lambda: {"symbols": {}})
        p.start()
        self.addCleanup(p.stop)
        self.rss = (200, rss(OTHER, ITEM_2027, ITEM_2026))  # 測試改這個：(狀態碼, bytes) 或例外
        p = mock.patch.object(calendars, "http", self.fake_http)
        p.start()
        self.addCleanup(p.stop)

    def fake_http(self, url, *a, **kw):
        self.assertEqual(url, calendars.CBC_RSS)
        if isinstance(self.rss, Exception):
            raise self.rss
        return self.rss

    def run_cal(self, cfg):
        meta = {"datasets": {}, "errors": []}
        calendars.fetch_calendar(cfg, meta)
        with open(self.path, encoding="utf-8") as fh:
            return json.load(fh), meta

    def test_cbc_written_after_cpi_and_other_keys_kept(self):
        cal, meta = self.run_cal({"cbc": CBC})
        self.assertEqual(list(cal), ["generated_at_taipei", "tw_market", "fomc", "earnings", "cpi", "cbc"])
        self.assertEqual(cal["cbc"]["dates"], ["2026-12-17", "2027-03-18", "2027-06-17", "2027-09-23", "2027-12-16"])
        self.assertEqual(meta["datasets"]["calendar/cbc"]["status"], "ok")

    def test_rss_adds_next_year_and_records_check(self):
        cal, meta = self.run_cal({"cbc": CBC})
        self.assertEqual(cal["cbc"]["dates"], ["2026-12-17", "2027-03-18", "2027-06-17", "2027-09-23", "2027-12-16"])
        self.assertEqual(cal["cbc"]["sources"]["2027"]["url"], "https://www.cbc.gov.tw/tw/cp-302-197354-6795d-1.html")
        m = meta["datasets"]["calendar/cbc"]
        self.assertEqual((m["status"], m["auto_check_ok"], m["checked"]), ("ok", True, "2026-12-11"))
        self.assertIn("2026、2027", m["auto_check"])

    def test_rss_failure_keeps_previous_auto_dates_and_stays_ok(self):
        self.run_cal({"cbc": CBC})
        for bad in ((500, b"oops"), RuntimeError("timeout"), (200, b"<html>maintenance</html>")):
            self.rss = bad
            cal, meta = self.run_cal({"cbc": CBC})
            self.assertEqual(cal["cbc"]["year_dates"]["2027"][2], "2027-09-23", bad)  # 上次自動抓到的還在
            m = meta["datasets"]["calendar/cbc"]
            self.assertEqual((m["status"], m["auto_check_ok"]), ("ok", False), bad)
            self.assertIn("失敗", m["auto_check"])
            self.assertEqual(meta["errors"], [], bad)  # 不算錯誤：不會讓 meta 摘要變黃

    def test_rss_without_announcement_is_not_a_failure(self):
        self.rss = (200, rss(OTHER))
        cal, meta = self.run_cal({"cbc": CBC})
        m = meta["datasets"]["calendar/cbc"]
        self.assertEqual((m["status"], m["auto_check_ok"], cal["cbc"]["dates"]), ("ok", True, ["2026-12-17"]))
        self.assertIn("沒有預定日期公告", m["auto_check"])

    def test_dates_used_up_and_nothing_new_marks_stale(self):
        self.rss = RuntimeError("timeout")
        with mock.patch.object(calendars, "NOW", dt.datetime(2026, 12, 20, 8, 0, tzinfo=dt.timezone.utc)):
            cal, meta = self.run_cal({"cbc": CBC})
        m = meta["datasets"]["calendar/cbc"]
        self.assertEqual((m["status"], cal["cbc"]["dates"], m["auto_check_ok"]), ("stale", [], False))

    def test_bad_config_keeps_previous_cbc_and_marks_stale(self):
        self.run_cal({"cbc": CBC})
        cal, meta = self.run_cal({})
        self.assertEqual(cal["cbc"]["dates"], ["2026-12-17", "2027-03-18", "2027-06-17", "2027-09-23", "2027-12-16"])
        self.assertEqual(meta["datasets"]["calendar/cbc"]["status"], "stale")
        self.assertTrue(meta["errors"])

    def test_bad_config_without_previous_is_fail_and_no_cbc(self):
        cal, meta = self.run_cal({})
        self.assertNotIn("cbc", cal)
        self.assertEqual(meta["datasets"]["calendar/cbc"]["status"], "fail")


if __name__ == "__main__":
    unittest.main()
