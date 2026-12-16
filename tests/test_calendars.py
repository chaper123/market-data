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
        self.assertTrue(conf["url"].startswith("https://www.cbc.gov.tw/"))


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

    def run_cal(self, cfg):
        meta = {"datasets": {}, "errors": []}
        calendars.fetch_calendar(cfg, meta)
        with open(self.path, encoding="utf-8") as fh:
            return json.load(fh), meta

    def test_cbc_written_after_cpi_and_other_keys_kept(self):
        cal, meta = self.run_cal({"cbc": CBC})
        self.assertEqual(list(cal), ["generated_at_taipei", "tw_market", "fomc", "earnings", "cpi", "cbc"])
        self.assertEqual(cal["cbc"]["dates"], ["2026-12-17"])
        self.assertEqual(meta["datasets"]["calendar/cbc"]["status"], "ok")

    def test_bad_config_keeps_previous_cbc_and_marks_stale(self):
        self.run_cal({"cbc": CBC})
        cal, meta = self.run_cal({})
        self.assertEqual(cal["cbc"]["dates"], ["2026-12-17"])
        self.assertEqual(meta["datasets"]["calendar/cbc"]["status"], "stale")
        self.assertTrue(meta["errors"])

    def test_bad_config_without_previous_is_fail_and_no_cbc(self):
        cal, meta = self.run_cal({})
        self.assertNotIn("cbc", cal)
        self.assertEqual(meta["datasets"]["calendar/cbc"]["status"], "fail")


if __name__ == "__main__":
    unittest.main()
