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
import news  # noqa: E402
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


class OwnershipTest(unittest.TestCase):
    """fetch.yml 抓、news.yml 不碰：兩邊不會互相蓋掉 nsf.json 與 news/nsf。"""

    def test_step_registered_in_full_fetch(self):
        self.assertIn(nsf.fetch_nsf, fetch.PHASE1_STEPS)

    def test_news_py_no_longer_touches_nsf(self):
        self.assertFalse(hasattr(news, "nsf") or hasattr(news, "parse_nsf") or hasattr(news, "OUT_NSF"))

    def test_news_update_meta_leaves_nsf_entry_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            meta_path = os.path.join(tmp, "meta.json")
            old = {"status": "ok", "source": "財政部 國家金融安定基金訊息", "last": "2026-12-23"}
            with open(meta_path, "w", encoding="utf-8") as fh:
                json.dump({"datasets": {"news/nsf": old}, "errors": []}, fh)
            doc = {"status": "ok", "generated_at_taipei": "2027-01-02 13:20",
                   "stats": {"total": 0, "by_tier": {}, "url": {"ok": 0, "target": 0},
                             "time_check": {"detected": 0, "fixed": 0, "removed": 0}},
                   "feeds": [], "items": [], "errors": []}
            fed = {"generated_at_taipei": "2027-01-02 13:20", "feeds": [], "items": []}
            with mock.patch.object(news, "META", meta_path):
                news.update_meta(doc, fed)
            with open(meta_path, encoding="utf-8") as fh:
                ds = json.load(fh)["datasets"]
            self.assertEqual(ds["news/nsf"], old)
            self.assertIn("news/headlines", ds)


class WorkflowWiringTest(unittest.TestCase):
    """workflow 檔的 publish 參數：nsf.json 與 news/nsf 只歸 fetch.yml。"""

    def read(self, name):
        with open(os.path.join(ROOT, ".github", "workflows", name), encoding="utf-8") as fh:
            return [ln.strip() for ln in fh if "publish.py" in ln and not ln.strip().startswith("#")]

    def test_fetch_publishes_nsf_file_and_meta(self):
        (cmd,) = self.read("fetch.yml")
        self.assertIn("--paths data data/news/nsf.json", cmd)
        self.assertIn("--exclude data/news ", cmd)
        self.assertIn("--meta-all --keep news/ longterm/ --take news/nsf", cmd)

    def test_news_excludes_nsf_file_and_meta(self):
        (cmd,) = self.read("news.yml")
        self.assertIn("--exclude data/news/nsf.json", cmd)
        self.assertNotIn("--meta-own news/ ", cmd + " ")  # 不能再用整個 news/ 前綴
        for prefix in ("news/headlines", "news/cna", "news/topics", "news/fed"):
            self.assertIn(prefix, cmd)
        self.assertNotIn("news/nsf", cmd.split("--meta-own")[1])  # 只看 meta 那段；上面的 --exclude 本來就有 nsf.json


if __name__ == "__main__":
    unittest.main()
