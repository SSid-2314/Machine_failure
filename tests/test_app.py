"""Regression tests. Generated fixtures exercise code, never reported as measurements."""

import unittest, tempfile
from pathlib import Path
import app
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient
from engine import targets, features, parse, Study


def fixture(events=True):
    i = np.arange(600)
    d = pd.DataFrame(
        dict(
            timestamp=pd.date_range("2024-01-01", periods=len(i), freq="h"),
            temp=np.sin(i / 10) + 20,
            current=(i % 60) / 20,
        )
    )
    if events:
        d["failure"] = (i % 115 == 0).astype(int)
    return d.to_csv(index=False)


class Unit(unittest.TestCase):
    def test_future_only(self):
        np.testing.assert_array_equal(targets([0, 0, 1, 0, 0], 2), [1, 1, 0, 0, 0])

    def test_future_signals_do_not_change_past(self):
        d, c = parse(fixture())
        f = features(d, c)
        d.iloc[340:, 0] = 900
        pd.testing.assert_frame_equal(f.iloc[:340], features(d, c).iloc[:340])

    def test_skip_bad_rows(self):
        d, c = parse(fixture())
        d.iloc[10, 0] = np.nan
        f = features(d, c)
        self.assertTrue(f.iloc[10:16].isna().any(axis=1).all())
        self.assertTrue(f.iloc[16].notna().all())

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            parse("timestamp,motor\nwrong,3")
        with self.assertRaises(ValueError):
            parse(fixture().replace("2024-01-01 01:00:00", "2024-01-01 00:00:00"))

    def test_unlabelled(self):
        s = Study(fixture(False))
        self.assertFalse(s.models)
        self.assertIsNotNone(s.output()["anomaly"])


class API(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.original = (app.DB, app.PASS)
        app.DB = Path(cls.temp.name) / "test.db"
        app.CACHE.clear()
        app.PASS = ""
        cls.client = TestClient(app.app)
        cls.client.__enter__()
        cls.client.headers.update({"X-Machina": "1"})

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        app.DB, app.PASS = cls.original
        app.CACHE.clear()
        cls.temp.cleanup()

    def test_auth(self):
        try:
            app.PASS = "local-test"
            self.assertEqual(self.client.get("/").status_code, 401)
            self.assertEqual(
                self.client.get("/", auth=("operator", app.PASS)).status_code, 200
            )
        finally:
            app.PASS = ""

    def test_metro(self):
        d = self.client.get("/api/assets/1?replay=true&h=48").json()
        self.assertEqual(d["events"], 4)
        self.assertEqual(d["when"], "2020-07-14 04:00")
        self.assertEqual(len(d["risk"]), 6)
        self.assertEqual(d["metrics"]["48"][0]["lead"], 35)
        self.assertEqual(d["metrics"]["24"][0]["caught"], 0)
        self.assertEqual(self.client.get("/api/assets/1?at=1").status_code, 422)

    def test_upload_and_append(self):
        c = self.client
        r = c.post(
            "/api/assets",
            data={"name": "Bench"},
            files={"file": ("bench.csv", fixture(), "text/csv")},
        )
        self.assertEqual(r.status_code, 201, r.text)
        key = r.json()["id"]
        base = f"/api/assets/{key}"
        old = c.get(base).json()
        payload = dict(
            timestamp="2024-01-26T00:00:00Z", sensors={"temp": 22.3, "current": 2.4}
        )
        self.assertEqual(c.post("/api/assets/1/reading", json=payload).status_code, 403)
        r = c.post(base + "/reading", json=payload)
        self.assertEqual(r.status_code, 200, r.text[:200])
        self.assertEqual(r.json()["rows"], 601)
        self.assertEqual(r.json()["test"], old["test"])
        self.assertEqual(c.post(base + "/reading", json=payload).status_code, 422)
        app.CACHE.pop(key)
        again = c.get(base).json()
        self.assertEqual(again["risk"].keys(), r.json()["risk"].keys())
        for h, value in again["risk"].items():
            self.assertAlmostEqual(value, r.json()["risk"][h], places=10)
        self.assertIn("score_24h", c.get(base + "/predictions.csv").text)
        self.assertIn("2024-01-26", c.get(base + "/readings.csv").text)

    def test_ticket(self):
        c = self.client
        base = "/api/assets/1/tickets"
        ticket = c.post(base, json={"at": 4500, "note": "Inspect"}).json()
        self.assertEqual(c.get(base).json()[0]["status"], "Open")
        c.post("/api/tickets/%d/close" % ticket["id"])
        self.assertEqual(c.get(base).json()[0]["status"], "Closed")


if __name__ == "__main__":
    unittest.main()
