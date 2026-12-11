"""dividends.py（ETF 配息）的解析、合併與核對測試，全部用假資料、不連網。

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

import dividends  # noqa: E402
from common import UTC  # noqa: E402


def fm(ex, cash, pay="", year="115"):
    return {"CashExDividendTradingDate": ex, "CashDividendPaymentDate": pay, "CashEarningsDistribution": cash,
            "CashStatutorySurplus": 0.0, "year": year}


class DividendTest(unittest.TestCase):
    def test_from_finmind_skips_empty(self):
        got = dividends.from_finmind([fm("2026-10-22", 1.72, "2026-11-11"), fm("", 1.0), fm("2026-07-21", 0)])
        self.assertEqual(list(got), ["2026-10-22"])
        self.assertEqual((got["2026-10-22"]["cash"], got["2026-10-22"]["pay_date"]), (1.72, "2026-11-11"))

    def test_from_twse_only_cash_events_of_listed_codes(self):
        rows = [{"Date": "1151106", "Code": "00919", "Exdividend": "息", "CashDividend": "1.200000"},
                {"Date": "1151106", "Code": "2330", "Exdividend": "息", "CashDividend": "5.0"},
                {"Date": "1151110", "Code": "0056", "Exdividend": "權", "CashDividend": ""}]
        self.assertEqual(dividends.from_twse(rows, {"00919", "0056"}), {"00919": {"2026-11-06": 1.2}})

    def test_build_ttm_next_and_official(self):
        events = dividends.from_finmind([fm("2025-10-23", 0.866), fm("2026-01-22", 0.866), fm("2026-10-22", 1.72)])
        official = {"2026-10-22": 1.72, "2026-11-20": None}  # 第二筆是 FinMind 還沒有、金額未公布的預告
        out, bad = dividends.build("0056", events, official, [], "2022-11-01", "2026-11-03")
        self.assertEqual(bad, [])
        self.assertEqual((out["ttm_cash"], out["ttm_count"]), (2.586, 2))  # 2025-10-23 已超過 365 天
        self.assertEqual(out["last"]["ex_date"], "2026-10-22")
        self.assertTrue(out["last"]["official_checked"])
        self.assertEqual(out["next"], {"ex_date": "2026-11-20", "pay_date": None, "cash": None, "year": None,
                                       "source": "證交所除權除息預告表", "official_checked": True})

    def test_build_flags_mismatch_and_keeps_old_events(self):
        old = [{"ex_date": "2021-07-19", "pay_date": "2021-08-11", "cash": 1.8, "year": "110", "source": "FinMind",
                "official_checked": False}]
        events = dividends.from_finmind([fm("2026-10-22", 1.72)])
        out, bad = dividends.build("0056", events, {"2026-10-22": 1.7}, old, "2022-11-01", "2026-11-03")
        self.assertEqual(bad, ["0056 2026-10-22 預告表 1.7 vs FinMind 1.72"])
        self.assertEqual([e["ex_date"] for e in out["events"]], ["2021-07-19", "2026-10-22"])  # 視窗以前的沿用

    def test_no_dividends(self):
        out, bad = dividends.build("009816", {}, None, [], "2022-11-01", "2026-11-03")
        self.assertEqual((out["events"], out["ttm_cash"], out["last"], out["next"]), ([], 0, None, None))


def res(date, ref):
    """TaiwanStockDividendResult 的一列（只留用到的欄位）。"""
    return {"date": date, "stock_id": "x", "reference_price": ref, "before_price": (ref or 0) + 7, "stock_and_cache_dividend": 7.000001}


class ReferencePriceTest(unittest.TestCase):
    def test_reference_prices_by_ex_date_and_skip_nonpositive(self):
        rows = [res("2026-12-10", 2112.99), res("2026-09-16", 2377.99), res("2026-03-17", 0), res("2026-01-01", None)]
        self.assertEqual(dividends.reference_prices(rows), {"2026-12-10": 2112.99, "2026-09-16": 2377.99})

    def test_attach_prefers_new_then_previous_then_null(self):
        result = {"events": [{"ex_date": "2026-06-16"}, {"ex_date": "2026-09-16"}, {"ex_date": "2026-12-16"}]}
        result["last"], result["next"] = result["events"][1], result["events"][2]
        prev = [{"ex_date": "2026-06-16", "reference_price": 30.84}, {"ex_date": "2026-09-16", "reference_price": 1.0}]
        miss = dividends.attach_reference(result, {"2026-09-16": 28.23}, prev, "2026-12-11")
        self.assertEqual([e["reference_price"] for e in result["events"]], [30.84, 28.23, None])
        self.assertEqual(miss, [])  # 12/16 還沒除息，不算缺
        self.assertIs(result["last"]["reference_price"], 28.23)
        self.assertIsNone(result["next"]["reference_price"])

    def test_attach_reports_past_events_without_price(self):
        result = {"events": [{"ex_date": "2026-06-16"}]}
        self.assertEqual(dividends.attach_reference(result, {}, [], "2026-12-11"), ["2026-06-16"])

    def test_from_finmind_rounds_noise_with_nd(self):
        rows = [fm("2026-12-10", 7.00000137, "2027-01-07")]
        self.assertEqual(dividends.from_finmind(rows, 4)["2026-12-10"]["cash"], 7.0)
        self.assertEqual(dividends.from_finmind(rows)["2026-12-10"]["cash"], 7.000001)  # ETF 維持 6 位

    def test_from_twse_rounding_only_when_asked(self):
        api = [{"Date": "1151210", "Code": "2330", "Exdividend": "息", "CashDividend": "7.000001"}]
        self.assertEqual(dividends.from_twse(api, {"2330"})["2330"]["2026-12-10"], 7.000001)
        self.assertEqual(dividends.from_twse(api, {"2330"}, 4)["2330"]["2026-12-10"], 7.0)


class RunTest(unittest.TestCase):
    """fetch_dividends（ETF）與 fetch_stock_dividends（2330）整段流程：假 FinMind、假證交所，寫到暫存目錄。"""
    NOW = dt.datetime(2026, 12, 11, 8, 0, tzinfo=UTC)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.etf = os.path.join(self.tmp.name, "tw_etf.json")
        self.stock = os.path.join(self.tmp.name, "tw_stock.json")
        self.cfg = {"dividend_etfs": ["009816", "00981A", "0050"], "ex_reference_etfs": ["009816", "00981A"],
                    "dividend_stocks": ["2330"]}
        self.fm_calls = []
        for target, val in (("OUT", self.etf), ("OUT_STOCK", self.stock), ("NOW", self.NOW)):
            p = mock.patch.object(dividends, target, val)
            p.start()
            self.addCleanup(p.stop)

    def finmind(self, fail=()):
        def f(dataset, code, start):
            self.fm_calls.append((dataset, code))
            if (dataset, code) in fail:
                raise RuntimeError("FinMind 掛了")
            if dataset == "TaiwanStockDividend":
                return {"00981A": [fm("2026-09-16", 0.63, "2026-10-20")], "0050": [fm("2026-07-21", 1.0, "2026-08-20")],
                        "2330": [fm("2026-12-10", 7.00000137, "2027-01-07"), fm("2026-09-16", 7.00000137, "2026-10-08")]}.get(code, [])
            return {"00981A": [res("2026-09-16", 28.23)], "0050": [res("2026-07-21", 98.6)],
                    "2330": [res("2026-12-10", 2112.99), res("2026-09-16", 2377.99)]}.get(code, [])
        return f

    def run_both(self, fail=(), api=None):
        meta = {"datasets": {}, "errors": []}
        api = [{"Date": "1151210", "Code": "2330", "Exdividend": "息", "CashDividend": "7.000001"}] if api is None else api
        with mock.patch.object(dividends, "finmind", self.finmind(fail)), \
                mock.patch.object(dividends, "twse_openapi", lambda p: api):
            dividends.fetch_dividends(self.cfg, meta)
            dividends.fetch_stock_dividends(self.cfg, meta)
        return meta

    def text(self, path):
        with open(path, encoding="utf-8") as fh:
            return fh.read()

    def load(self, path):
        return json.loads(self.text(path))

    def test_etf_reference_price_only_on_configured_codes(self):
        self.run_both()
        etfs = self.load(self.etf)["etfs"]
        self.assertEqual(etfs["00981A"]["events"][0]["reference_price"], 28.23)
        self.assertEqual(etfs["00981A"]["last"]["reference_price"], 28.23)
        self.assertEqual(etfs["009816"]["events"], [])  # FinMind 沒有這檔：沒有事件、也不出錯
        self.assertNotIn("reference_price", etfs["0050"]["events"][0])  # 沒設定的 ETF 輸出不變
        self.assertNotIn(("TaiwanStockDividendResult", "0050"), self.fm_calls)

    def test_stock_file_has_2330_check_values(self):
        meta = self.run_both()
        d = self.load(self.stock)
        self.assertEqual(d["kind"], "stock")
        v = d["etfs"]["2330"]
        self.assertEqual({k: v["last"][k] for k in ("ex_date", "cash", "reference_price", "pay_date")},
                         {"ex_date": "2026-12-10", "cash": 7.0, "reference_price": 2112.99, "pay_date": "2027-01-07"})
        self.assertEqual((v["ttm_cash"], v["ttm_count"]), (14.0, 2))
        m = meta["datasets"]["dividends/tw_stock"]
        self.assertEqual((m["status"], m["last"], m["cross_check_ok"], m["reference_price_missing"]), ("ok", "2026-12-10", True, {}))
        self.assertEqual(meta["datasets"]["dividends/tw_etf"]["status"], "ok")

    def test_reference_failure_keeps_previous_prices_and_marks_stale(self):
        self.run_both()
        meta = self.run_both(fail={("TaiwanStockDividendResult", "2330")})
        v = self.load(self.stock)["etfs"]["2330"]
        self.assertEqual(v["last"]["reference_price"], 2112.99)  # 沿用上一次
        m = meta["datasets"]["dividends/tw_stock"]
        self.assertEqual((m["status"], m["reference_failed_codes"]), ("stale", ["2330"]))
        self.assertEqual(meta["datasets"]["dividends/tw_etf"]["status"], "ok")

    def test_stock_all_fail_keeps_old_file(self):
        self.run_both()
        before = self.text(self.stock)
        meta = self.run_both(fail={("TaiwanStockDividend", "2330")})
        self.assertEqual(self.text(self.stock), before)
        self.assertEqual(meta["datasets"]["dividends/tw_stock"]["status"], "stale")

    def test_stock_without_file_and_failing_is_fail(self):
        meta = self.run_both(fail={("TaiwanStockDividend", "2330")})
        self.assertEqual(meta["datasets"]["dividends/tw_stock"]["status"], "fail")
        self.assertFalse(os.path.exists(self.stock))

    def test_missing_price_for_past_event_is_listed_in_meta(self):
        meta = self.run_both(api=[])
        self.assertEqual(meta["datasets"]["dividends/tw_etf"]["reference_price_missing"], {})
        self.cfg["ex_reference_etfs"] = ["00981A", "0050"]

        def f(dataset, code, start):
            return [] if dataset == "TaiwanStockDividendResult" else {"0050": [fm("2026-07-21", 1.0)]}.get(code, [])
        meta = {"datasets": {}, "errors": []}
        with mock.patch.object(dividends, "finmind", f), mock.patch.object(dividends, "twse_openapi", lambda p: []):
            dividends.fetch_dividends(self.cfg, meta)
        self.assertEqual(meta["datasets"]["dividends/tw_etf"]["reference_price_missing"], {"0050": ["2026-07-21"]})


if __name__ == "__main__":
    unittest.main()
