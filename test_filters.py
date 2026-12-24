"""Run offline: python -m unittest -v test_filters."""
import unittest
from unittest.mock import patch

import main
from scrappy.codes.remoty import remote_type, set_remote_type


class RemoteTypeTests(unittest.TestCase):
    def test_stated_type_wins(self):
        self.assertEqual(remote_type("Hybrid", remote=True), "hybrid")  # Ashby: isRemote is true for hybrid
        self.assertIsNone(remote_type("OnSite", "Remote", remote=True))
        self.assertEqual(set_remote_type({"remote": True}, "Hybrid"), {"remote": False, "remote_type": "hybrid"})

    def test_from_text(self):
        self.assertEqual(remote_type(location="Hybrid - Berlin"), "hybrid")
        self.assertEqual(remote_type(title="Engineer (Hybrid)"), "hybrid")
        self.assertIsNone(remote_type(title="Hybrid Cloud Engineer"))
        self.assertEqual(remote_type(remote=True), "remote")


class FilterTests(unittest.TestCase):
    rows = [{"company": "harmattan-ai", "title": "a", "seniority": "junior", "remote": True, "remote_type": "remote",
             "locations": [{"country": "MA"}]},
            {"company": "Other", "title": "b", "experience_level": "junior", "remote_type": "hybrid",
             "locations": [{"country": "CA"}]},
            {"company": "Other", "title": "c", "seniority": "senior", "locations": [{"country": "FR"}]}]

    def titles(self, **params):
        with patch.object(main, "load_jobs", return_value=self.rows):
            return sorted(j["title"] for j in main.get_jobs({"q": "x", **params})["jobs"])

    def test_filters(self):
        self.assertEqual(self.titles(seniority="junior"), ["a", "b"])
        self.assertEqual(self.titles(remote_type="hybrid"), ["b"])
        self.assertEqual(self.titles(remote_type="remote,hybrid"), ["a", "b"])
        self.assertEqual(self.titles(country="ca,fr"), ["b", "c"])
        self.assertEqual(self.titles(company="Harmattan AI"), ["a"])

    def test_days(self):
        rows = [{"title": t, "date": d} for t, d in (("new", 3), ("edge", 20), ("old", 21), ("plus", "30+"), ("none", None))]
        with patch.object(main, "load_jobs", return_value=rows):
            titles = lambda days: [j["title"] for j in main.get_jobs({"q": "x", "days": days})["jobs"]]
            self.assertEqual(sorted(titles("20")), ["edge", "new"])
            self.assertNotIn("plus", titles("30"))


if __name__ == "__main__":
    unittest.main()
