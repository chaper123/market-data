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
