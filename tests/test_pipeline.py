"""Run with: python -m unittest discover -s tests   (needs no internet: AMFI and MFapi are replaced by fakes)"""
import datetime as dt
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import backfill  # noqa: E402
import common  # noqa: E402
import daily  # noqa: E402

NAVALL = """Scheme Code;ISIN Div Payout/ISIN Growth;ISIN Div Reinvestment;Scheme Name;Net Asset Value;Date

Open Ended Schemes(Equity Scheme - Large Cap Fund)

Alpha Mutual Fund

100001;INF000A01AA1;-;Alpha Large Cap Fund - Direct Plan - Growth;50.1234;26-Nov-2026
100002;INF000A01AA2;INF000A01AB2;Alpha Large Cap Fund - Direct Plan - IDCW;12.5;26-Nov-2026
100003;INF000A01AA3;-;Alpha Large Cap Fund - Regular Plan - Growth;N.A.;26-Nov-2026

Open Ended Schemes(Other Scheme - Index Funds)

Beta Mutual Fund

100004;INF000B01BB1;-;Beta Nifty 50 Index Fund - Direct Plan - Growth;23.5;26-Nov-2026
100005;-;-;Beta Dividend Yield Fund - Direct Plan - Growth;30.0;26-Nov-2026
"""


def mfapi(code, rows):
    class R:
        status_code = 200

        def json(self):
            return {"meta": {}, "data": rows}
    return R()


class Pipeline(unittest.TestCase):
    def test_parse(self):
        rows = common.parse_navall(NAVALL)
        self.assertEqual(len(rows), 5)
        r = rows[0]
        self.assertEqual((r["code"], r["isin"], r["category"], r["house"]),
                         (100001, "INF000A01AA1", "Equity Scheme - Large Cap Fund", "Alpha Mutual Fund"))
        self.assertIsNone(rows[2]["nav"])
        self.assertEqual(rows[3]["house"], "Beta Mutual Fund")
        names = [r["name"] for r in rows if common.in_scope(r["name"])]
        self.assertNotIn("Alpha Large Cap Fund - Direct Plan - IDCW", names)
        self.assertIn("Beta Dividend Yield Fund - Direct Plan - Growth", names)   # a Dividend Yield FUND stays

    def test_compact(self):
        d = dt.date(2026, 1, 1)
        pts = [(d, 10), (d + dt.timedelta(days=2), 11), (d + dt.timedelta(days=2), 12), (d + dt.timedelta(days=5), -1), (d + dt.timedelta(days=6), None)]
        c = common.compact(pts)
        self.assertEqual(c, {"f": "2026-01-01", "t": [0, 2], "v": [10.0, 12.0]})
        self.assertEqual(common.expand(c)[1], (d + dt.timedelta(days=2), 12.0))
        self.assertIsNone(common.compact([(d, 0)]))

    def test_backfill_then_daily(self):
        with tempfile.TemporaryDirectory() as root:
            hist = [{"date": f"{day:02d}-11-2026", "nav": str(50 + day / 10)} for day in range(2, 26)] + [{"date": "30-11-2026", "nav": "N.A."}]
            calls = []

            def fake_get(url, **kw):
                calls.append(url)
                if url == common.AMFI_NAV:
                    class T:
                        text = NAVALL
                    return T()
                if url.endswith("/100001"):
                    return mfapi(100001, hist)
                if url.endswith("/100004"):
                    return mfapi(100004, hist[:5])
                raise RuntimeError("boom")

            with mock.patch.object(backfill, "http_get", fake_get), mock.patch.object(backfill, "time") as tm:
                tm.time.return_value = 0
                with mock.patch("sys.argv", ["x", "--root", root, "--min-rows", "2", "--rate", "1000"]):
                    backfill.main()
            idx = common.load_json(os.path.join(root, "index.json"))
            self.assertEqual([r[0] for r in idx["rows"]], [100001, 100004])
            st = common.load_json(os.path.join(root, "_state", "backfill.json"))
            self.assertIn("100003", st["failed"])        # the Regular plan had no usable history in the fake
            first_run_calls = len([c for c in calls if c != common.AMFI_NAV])
            # failures are retried twice more, then given up on, so the chained rounds always finish
            for rnd in range(2):
                calls.clear()
                with mock.patch.object(backfill, "http_get", fake_get), mock.patch("sys.argv", ["x", "--root", root, "--min-rows", "2", "--rate", "1000"]):
                    backfill.main()
                self.assertEqual(len([c for c in calls if c != common.AMFI_NAV]), 2)   # only the two failing schemes
            calls.clear()
            with mock.patch.object(backfill, "http_get", fake_get), mock.patch("sys.argv", ["x", "--root", root, "--min-rows", "2"]):
                backfill.main()
            self.assertEqual(len([c for c in calls if c != common.AMFI_NAV]), 0)   # nothing left: resumes cleanly
            self.assertGreaterEqual(first_run_calls, 3)
            # daily: append a new day, then run again (idempotent), then a late revision
            new_text = NAVALL.replace("50.1234;26-Nov-2026", "51.0;27-Nov-2026").replace("23.5;26-Nov-2026", "23.5;26-Nov-2026")
            for text, expect_added in ((new_text, 2), (new_text, 0)):  # the second scheme was last seen on 6 Nov, so it is topped up too
                def fake_daily(url, **kw):
                    class T:
                        pass
                    t = T()
                    t.text = text
                    return t
                with mock.patch.object(daily, "http_get", fake_daily), mock.patch("sys.argv", ["x", "--root", root, "--min-rows", "2"]):
                    daily.main()
                d = common.load_json(os.path.join(root, "_state", "daily.json"))
                self.assertEqual(d["added"], expect_added)
            obj = common.load_json(os.path.join(root, "nav", "100001.json"))
            self.assertEqual(common.last_date(obj), dt.date(2026, 11, 27))
            self.assertEqual(obj["v"][-1], 51.0)
            idx = common.load_json(os.path.join(root, "index.json"))
            self.assertEqual(idx["rows"][0][6], "2026-11-27")
            self.assertEqual(idx["meta"]["nav_to"], "2026-11-27")

    def test_guard(self):
        with tempfile.TemporaryDirectory() as root:
            def fake(url, **kw):
                class T:
                    text = NAVALL
                return T()
            with mock.patch.object(daily, "http_get", fake), mock.patch("sys.argv", ["x", "--root", root]):
                with self.assertRaises(SystemExit):
                    daily.main()
            self.assertFalse(os.path.exists(os.path.join(root, "index.json")))


if __name__ == "__main__":
    unittest.main()
