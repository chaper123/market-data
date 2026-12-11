"""tx_night.py（台指期夜盤）的轉換、合併與失敗沿用測試，全部用假的 FinMind 回應、不連網。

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

import fetch  # noqa: E402
import tx_night  # noqa: E402
from common import TPE, read_rows  # noqa: E402


def day(d, contract="202612", settle=39000.0):
    return {"date": d, "contract_date": contract, "trading_session": "position", "settlement_price": settle,
            "open": 1, "max": 1, "min": 1, "close": 1, "spread": 0, "spread_per": 0}


def night(d, close, spread, contract="202612", pct=0.0, o=1.0, h=2.0, lo=0.5):
    return {"date": d, "contract_date": contract, "trading_session": "after_market", "open": o, "max": h, "min": lo,
            "close": close, "spread": spread, "spread_per": pct, "settlement_price": 0}


def at(y, m, d, hh=8, mm=0):
    return dt.datetime(y, m, d, hh, mm, tzinfo=TPE)


class BuildTest(unittest.TestCase):
    def test_check_value_session_1210(self):
        # 2026-12-10 日盤結算 38968；夜盤（date 12/11）收 37695、跌 1273
        fm = [day("2026-12-09", settle=38624), day("2026-12-10", settle=38968),
              night("2026-12-10", 39695, 1071, pct=2.77), night("2026-12-11", 37695, -1273, pct=-3.27, o=39017, h=39433, lo=37650)]
        rows, warns = tx_night.build(fm, at(2026, 12, 11, 8, 20))
        self.assertEqual(warns, [])
        self.assertEqual(rows[-1], ["2026-12-11", "2026-12-10", "202612", 39017, 39433, 37650, 37695, -1273, -3.27])
        self.assertEqual(rows[0][:2], ["2026-12-10", "2026-12-09"])  # 12/10 的夜盤是 12/09 晚上開始

    def test_friday_night_is_dated_monday(self):
        fm = [day("2026-12-04"), day("2026-12-07"), night("2026-12-07", 39000, 0)]
        rows, _ = tx_night.build(fm, at(2026, 12, 8))
        self.assertEqual((rows[0][0], rows[0][1]), ("2026-12-07", "2026-12-04"))

    def test_first_day_without_previous_session_is_dropped(self):
        rows, _ = tx_night.build([night("2026-12-07", 1, 0), day("2026-12-07")], at(2026, 12, 8))
        self.assertEqual(rows, [])

    def test_calendar_spread_rows_ignored_and_nearest_month(self):
        fm = [day("2026-12-09"), day("2026-12-10"),
              night("2026-12-10", 39695, 1071, "202701"), night("2026-12-10", 100, 1, "202612/202701"),
              night("2026-12-10", 39690, 1070, "202612")]
        rows, _ = tx_night.build(fm, at(2026, 12, 11))
        self.assertEqual((rows[0][2], rows[0][6]), ("202612", 39690))

    def test_roll_after_settlement_uses_next_month(self):
        # 12 月合約 12/16 結算；12/17 的夜盤只剩 202701 以後
        fm = [day("2026-12-16", "202612"), day("2026-12-16", "202701", 40000.0),
              night("2026-12-17", 40100, 100, "202701"), night("2026-12-17", 40300, 300, "202702")]
        rows, warns = tx_night.build(fm, at(2026, 12, 17, 8))
        self.assertEqual((rows[0][2], rows[0][6]), ("202701", 40100))
        self.assertEqual(warns, [])

    def test_expired_contract_listed_without_trades_is_not_picked(self):
        # 12/16 結算後，12/17 的夜盤 FinMind 還列著已到期的 202612（沒成交、close=0），要選 202701
        fm = [day("2026-12-16", "202612"), day("2026-12-16", "202701", 40000.0),
              night("2026-12-17", 0, 0, "202612", o=0.0, h=0.0, lo=0.0),
              night("2026-12-17", 40100, 100, "202701"), night("2026-12-17", 40300, 300, "202702")]
        rows, warns = tx_night.build(fm, at(2026, 12, 17, 8))
        self.assertEqual([(r[0], r[2], r[6]) for r in rows], [("2026-12-17", "202701", 40100)])
        self.assertEqual(warns, [])

    def test_expired_contract_with_missing_fields_is_not_picked(self):
        bad = night("2026-12-17", 40000, 0, "202612")
        bad["max"] = None
        fm = [day("2026-12-16", "202701", 40000.0), bad, night("2026-12-17", 40100, 100, "202701")]
        self.assertEqual(tx_night.build(fm, at(2026, 12, 17, 8))[0][0][2], "202701")

    def test_session_not_finished_is_skipped(self):
        fm = [day("2026-12-10"), night("2026-12-11", 37695, -1273)]
        self.assertEqual(tx_night.build(fm, at(2026, 12, 11, 4, 0))[0], [])
        self.assertEqual(len(tx_night.build(fm, at(2026, 12, 11, 5, 6))[0]), 1)

    def test_friday_night_finishes_saturday_morning(self):
        fm = [day("2026-12-04"), night("2026-12-07", 1, 0)]
        self.assertEqual(tx_night.build(fm, at(2026, 12, 5, 4, 0))[0], [])
        self.assertEqual(len(tx_night.build(fm, at(2026, 12, 5, 6, 0))[0]), 1)

    def test_no_trade_row_skipped(self):
        fm = [day("2026-12-10"), night("2026-12-11", 0, 0)]
        self.assertEqual(tx_night.build(fm, at(2026, 12, 12))[0], [])

    def test_mismatch_with_settlement_is_warned_not_dropped(self):
        fm = [day("2026-12-10", settle=38000), night("2026-12-11", 37695, -1273)]
        rows, warns = tx_night.build(fm, at(2026, 12, 12))
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(warns), 1)
        self.assertIn("對不上", warns[0])

    def test_missing_previous_settlement_is_warned(self):
        fm = [day("2026-12-10", contract="202701"), night("2026-12-11", 37695, -1273)]
        rows, warns = tx_night.build(fm, at(2026, 12, 12))
        self.assertEqual(len(rows), 1)
        self.assertIn("找不到", warns[0])


class MergeAndFetchTest(unittest.TestCase):
    def test_merge_new_wins_old_kept(self):
        old = [["2026-12-09", "a"], ["2026-12-10", "old"]]
        new = [["2026-12-10", "new"], ["2026-12-11", "n"]]
        self.assertEqual(tx_night.merge(old, new), [["2026-12-09", "a"], ["2026-12-10", "new"], ["2026-12-11", "n"]])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "futures", "tx_night.csv")
        p = mock.patch.object(tx_night, "PATH", self.path)
        p.start()
        self.addCleanup(p.stop)
        self.fm = [day("2026-12-09", settle=38624), day("2026-12-10", settle=38968),
                   night("2026-12-11", 37695, -1273, pct=-3.27)]
        n = mock.patch.object(tx_night, "NOW", at(2026, 12, 11, 8, 0))
        n.start()
        self.addCleanup(n.stop)

    def meta(self):
        return {"datasets": {}, "errors": []}

    def test_fetch_writes_header_and_meta(self):
        m = self.meta()
        with mock.patch.object(tx_night, "finmind", lambda *a: self.fm):
            tx_night.fetch_tx_night({}, m)
        rows = read_rows(self.path)
        self.assertEqual(rows[0], tx_night.HEADER)
        self.assertEqual(rows[-1], ["2026-12-11", "2026-12-10", "202612", "1", "2", "0.5", "37695", "-1273", "-3.27"])
        d = m["datasets"]["futures/tx_night"]
        self.assertEqual((d["status"], d["last"], d["last_session_date"], d["last_close"], d["last_change"]),
                         ("ok", "2026-12-11", "2026-12-10", 37695, -1273))
        self.assertTrue(d["cross_check_ok"])
        self.assertEqual(m["errors"], [])

    def test_meta_stale_when_last_row_is_older_than_expected(self):
        # 12/11 08:00 應該有 12/11 的夜盤；FinMind 只有到 12/10 → 檔案照寫，但 meta 標 stale 讓人看得出來
        fm = [day("2026-12-08", settle=38900), day("2026-12-09", settle=38624), day("2026-12-10", settle=38968),
              night("2026-12-10", 39695, 1071, pct=2.77)]
        m = self.meta()
        with mock.patch.object(tx_night, "finmind", lambda *a: fm):
            tx_night.fetch_tx_night({}, m)
        d = m["datasets"]["futures/tx_night"]
        self.assertEqual((d["status"], d["last"]), ("stale", "2026-12-10"))
        self.assertIn("2026-12-11", d["error"])
        self.assertEqual(read_rows(self.path)[-1][0], "2026-12-10")  # 資料本身有寫入

    def test_meta_ok_again_once_latest_session_arrives(self):
        old_fm = [day("2026-12-09", settle=38624), day("2026-12-10", settle=38968), night("2026-12-10", 39695, 1071, pct=2.77)]
        with mock.patch.object(tx_night, "finmind", lambda *a: old_fm):
            tx_night.fetch_tx_night({}, self.meta())
        m = self.meta()
        with mock.patch.object(tx_night, "finmind", lambda *a: self.fm):
            tx_night.fetch_tx_night({}, m)
        d = m["datasets"]["futures/tx_night"]
        self.assertEqual((d["status"], d["last"]), ("ok", "2026-12-11"))
        self.assertNotIn("error", d)

    def test_meta_ok_before_the_night_session_ends(self):
        # 04:00 時 12/11 的夜盤還沒收盤，應有的是 12/10 → 最後一列 12/10 算 ok
        fm = [day("2026-12-09", settle=38624), day("2026-12-10", settle=38968), night("2026-12-10", 39695, 1071, pct=2.77)]
        m = self.meta()
        with mock.patch.object(tx_night, "NOW", at(2026, 12, 11, 4, 0)), mock.patch.object(tx_night, "finmind", lambda *a: fm):
            tx_night.fetch_tx_night({}, m)
        self.assertEqual(m["datasets"]["futures/tx_night"]["status"], "ok")

    def test_fetch_failure_keeps_old_file_and_marks_stale(self):
        with mock.patch.object(tx_night, "finmind", lambda *a: self.fm):
            tx_night.fetch_tx_night({}, self.meta())
        before = open(self.path, encoding="utf-8").read()
        m = self.meta()
        with mock.patch.object(tx_night, "finmind", mock.Mock(side_effect=RuntimeError("HTTP 500"))):
            tx_night.fetch_tx_night({}, m)
        self.assertEqual(open(self.path, encoding="utf-8").read(), before)
        self.assertEqual(m["datasets"]["futures/tx_night"]["status"], "stale")
        self.assertTrue(m["errors"])

    def test_fetch_failure_without_file_is_fail(self):
        m = self.meta()
        with mock.patch.object(tx_night, "finmind", mock.Mock(side_effect=RuntimeError("boom"))):
            tx_night.fetch_tx_night({}, m)
        self.assertEqual(m["datasets"]["futures/tx_night"]["status"], "fail")
        self.assertFalse(os.path.exists(self.path))

    def test_empty_response_keeps_old(self):
        with mock.patch.object(tx_night, "finmind", lambda *a: self.fm):
            tx_night.fetch_tx_night({}, self.meta())
        m = self.meta()
        with mock.patch.object(tx_night, "finmind", lambda *a: []):
            tx_night.fetch_tx_night({}, m)
        self.assertEqual(len(read_rows(self.path)), 2)
        self.assertEqual(m["datasets"]["futures/tx_night"]["status"], "ok")  # 沒有新列但舊的還在，仍算 ok


class FreshnessTest(unittest.TestCase):
    """fetch.expected_night 與 fresh_today 的夜盤檢查：夜盤沒收到就不算完整，讓後面的排程再抓。"""

    def test_expected_night(self):
        e = fetch.expected_night
        self.assertEqual(e(at(2026, 12, 11, 6, 37)), "2026-12-11")   # 週四晚上的夜盤，週五 05:00 收
        self.assertEqual(e(at(2026, 12, 11, 4, 0)), "2026-12-10")    # 還沒收盤，最近一場是週三晚上開的
        self.assertEqual(e(at(2026, 12, 12, 6, 0)), "2026-12-14")    # 週五晚上的夜盤（週六 05:00 收）算週一
        self.assertEqual(e(at(2026, 12, 14, 8, 20)), "2026-12-14")   # 週日沒有夜盤，週一早上仍是那一場
        self.assertEqual(e(at(2026, 12, 14, 6, 0)), "2026-12-14")

    def run_fresh(self, datasets, now):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "meta.json"), "w") as f:
                json.dump({"datasets": datasets}, f)
            with mock.patch.object(fetch, "DATA", tmp), mock.patch.object(fetch, "expected_last", return_value="2026-12-10"), \
                    mock.patch.object(fetch, "NOW", now):
                return fetch.fresh_today()

    def test_fresh_today_waits_for_night_session(self):
        base = {"us/VOO": {"status": "ok", "last": "2026-12-10"}}
        now = at(2026, 12, 11, 5, 13)
        self.assertTrue(self.run_fresh(base, now))  # 還沒有夜盤資料集：維持原判斷
        self.assertFalse(self.run_fresh({**base, "futures/tx_night": {"status": "ok", "last": "2026-12-10"}}, now))
        self.assertFalse(self.run_fresh({**base, "futures/tx_night": {"status": "stale", "last": "2026-12-11"}}, now))
        self.assertTrue(self.run_fresh({**base, "futures/tx_night": {"status": "ok", "last": "2026-12-11"}}, now))

    def test_night_step_is_registered(self):
        self.assertIn(tx_night.fetch_tx_night, fetch.PHASE1_STEPS)


if __name__ == "__main__":
    unittest.main()
