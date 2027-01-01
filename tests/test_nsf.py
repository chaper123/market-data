"""nsf.py（國安基金新聞稿，2027-01-01 起由 fetch.yml 抓）測試，全部用假資料、不連網。

執行：python -m unittest discover -s tests（在 repo 根目錄）
"""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import fetch  # noqa: E402
import nsf  # noqa: E402

URL = "https://www.mof.gov.tw/multiplehtml/383"
PAGE = ('<table class="table-list"><thead><tr><th>序號</th><th>標題</th><th>發布日期</th></tr></thead><tbody>'
        '<tr><td><span>1</span></td><td><span><a href="/singlehtml/383?cntId=abc" title=\'x\'> 國安基金決定啟動安定市場任務，'
        '維護臺股穩定 </a></span></td><td><span>2026-11-06</span></td></tr>'
        '<tr><td><span>2</span></td><td><span><a href="/singlehtml/383?cntId=def">國家金融安定基金停止執行安定市場任務</a>'
        '</span></td><td><span>2026-01-12</span></td></tr></tbody></table>').encode("utf-8")
CFG = {"news": {"nsf_url": URL, "nsf_max": 10}}
NOW = dt.datetime(2027, 1, 2, 5, 20, tzinfo=dt.timezone.utc)  # 台北 13:20


class NsfTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "news", "nsf.json")
        for target, val in (("PATH", self.path), ("NOW", NOW)):
            p = mock.patch.object(nsf, target, val)
            p.start()
            self.addCleanup(p.stop)
        self.meta = {"datasets": {}, "errors": []}

    def run_nsf(self, cfg=CFG, **http_kw):
        with mock.patch.object(nsf, "http", **http_kw):
            nsf.fetch_nsf(cfg, self.meta)

    def doc(self):
        with open(self.path, encoding="utf-8") as fh:
            return json.load(fh)

    def test_parse_list(self):
        got = nsf.parse_nsf(PAGE, URL)
        self.assertEqual(got[0], {"date": "2026-11-06", "title": "國安基金決定啟動安定市場任務，維護臺股穩定",
                                  "link": "https://www.mof.gov.tw/singlehtml/383?cntId=abc"})
        self.assertEqual([x["date"] for x in got], ["2026-11-06", "2026-01-12"])

    def test_writes_same_format_and_meta(self):
        self.run_nsf(return_value=(200, PAGE))
        d = self.doc()
        self.assertEqual(list(d), ["generated_at_taipei", "source", "attribution", "items"])  # 路徑與格式和 news.py 時一樣
        self.assertEqual((d["generated_at_taipei"], d["source"]), ("2027-01-02 13:20", URL))
        self.assertIn("財政部", d["attribution"])
        self.assertEqual([x["date"] for x in d["items"]], ["2026-11-06", "2026-01-12"])
        self.assertEqual(self.meta["datasets"]["news/nsf"],
                         {"status": "ok", "source": "財政部 國家金融安定基金訊息", "last": "2026-11-06",
                          "checked_at_taipei": "2027-01-02 13:20", "items": 2})
        self.assertEqual(self.meta["errors"], [])

    def test_nsf_max(self):
        self.run_nsf({"news": {"nsf_url": URL, "nsf_max": 1}}, return_value=(200, PAGE))
        self.assertEqual(len(self.doc()["items"]), 1)
        self.assertEqual(self.meta["datasets"]["news/nsf"]["items"], 1)

    def test_failure_keeps_old_file_and_marks_stale(self):
        self.run_nsf(return_value=(200, PAGE))
        before = self.doc()
        for bad in ({"return_value": (500, b"")}, {"side_effect": RuntimeError("timeout")},
                    {"return_value": (200, b"<html>maintenance</html>")}):
            self.meta = {"datasets": {}, "errors": []}
            self.run_nsf(**bad)
            self.assertEqual(self.doc(), before, bad)
            m = self.meta["datasets"]["news/nsf"]
            self.assertEqual((m["status"], m["checked_at_taipei"]), ("stale", "2027-01-02 13:20"), bad)
            self.assertEqual(len(self.meta["errors"]), 1, bad)

    def test_failure_without_old_file_is_fail(self):
        self.run_nsf(return_value=(500, b""))
        self.assertEqual(self.meta["datasets"]["news/nsf"]["status"], "fail")
        self.assertFalse(os.path.exists(self.path))

    def test_not_configured_does_nothing(self):
        for cfg in ({}, {"news": {}}):
            self.run_nsf(cfg, side_effect=AssertionError("不該連網"))
        self.assertEqual(self.meta, {"datasets": {}, "errors": []})
        self.assertFalse(os.path.exists(self.path))


class NewsRetiredTest(unittest.TestCase):
    """2027-01-01 起新聞標題停抓：data/news/ 只剩 nsf.json，由 fetch.yml 的 nsf 步驟產生。"""

    def test_step_registered_in_full_fetch(self):
        self.assertIn(nsf.fetch_nsf, fetch.PHASE1_STEPS)

    def test_news_code_and_workflow_removed(self):
        for name in ("news.py", "topics.py", os.path.join(".github", "workflows", "news.yml")):
            self.assertFalse(os.path.exists(os.path.join(ROOT, name)), name)

    def test_only_nsf_left_in_data_news_and_meta(self):
        self.assertEqual(os.listdir(os.path.join(ROOT, "data", "news")), ["nsf.json"])
        with open(os.path.join(ROOT, "data", "meta.json"), encoding="utf-8") as fh:
            ds = json.load(fh)["datasets"]
        self.assertEqual([k for k in ds if k.startswith("news/")], ["news/nsf"])

    def test_config_news_only_has_nsf_settings(self):
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as fh:
            self.assertEqual(sorted(json.load(fh)["news"]), ["nsf_max", "nsf_url"])


class WorkflowWiringTest(unittest.TestCase):
    """fetch.yml 的 publish 參數：data 整個推（含 data/news/nsf.json），meta 用這次的整份，只保留 longterm/。"""

    def test_fetch_publish_command(self):
        with open(os.path.join(ROOT, ".github", "workflows", "fetch.yml"), encoding="utf-8") as fh:
            cmds = [ln.strip() for ln in fh if "publish.py" in ln and not ln.strip().startswith("#")]
        (cmd,) = cmds
        self.assertIn("--paths data --exclude data/tw/intraday.json data/longterm --meta-all --keep longterm/", cmd)
        self.assertNotIn("data/news", cmd)  # nsf.json 跟著 data 一起推、meta 的 news/nsf 用這次的
        self.assertNotIn("news/", cmd)


if __name__ == "__main__":
    unittest.main()
