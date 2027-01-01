"""Keywords are taken from the last update instead of reading a description again."""
import gzip
import json
import os
import tempfile
import time
import unittest

from scrappy import boards, reuse


def job(n, title="Data Engineer", company="acme", **more):
    return {"company": company, "title": title, "url": f"https://x.test/{n}", "date": 3,
            "locations": [{"country": "US"}], **more}


class ReuseTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        reuse.PREVIOUS, self.was = self.folder.name, (reuse.PREVIOUS, reuse.REREAD_DAYS)
        reuse.REREAD_DAYS = 10 ** 12  # nobody's turn to be read again
        self.addCleanup(lambda: (setattr(reuse, "PREVIOUS", self.was[0]), setattr(reuse, "REREAD_DAYS", self.was[1])))
        self.read = []

    def last_update(self, *jobs, days=1):
        with gzip.open(os.path.join(self.folder.name, "chunk_0001.json.gz"), "wt") as f:
            json.dump(jobs, f)
        with open(os.path.join(self.folder.name, "updated.txt"), "w") as f:
            f.write(str(int(time.time() // 86400) - days))

    def run_on(self, *jobs, text="python and docker"):
        def fetch(j):
            self.read.append(j["url"])
            return text
        boards.add_descriptions(list(jobs), time.monotonic() + 60, fetch, "TEST")
        return jobs

    def test_same_link_and_same_title_are_not_read(self):
        self.last_update(job(1, keywords=["SQL", "AWS"]))
        a, b, c = self.run_on(job(1), job(2, title="data  ENGINEER"), job(3, company="other"))
        self.assertEqual([a["keywords"], b["keywords"]], [["SQL", "AWS"]] * 2)
        self.assertEqual(self.read, [c["url"]])

    def test_same_title_posted_at_another_time_is_another_role(self):
        self.last_update(job(1, keywords=["SQL", "AWS"], date=2))  # posted 3 days ago, seen from today
        near, far = self.run_on(job(2, date=5), job(3, date=6))
        self.assertEqual(near["keywords"], ["SQL", "AWS"])
        self.assertNotIn("AWS", far["keywords"])
        self.assertEqual(self.read, [far["url"]])

    def test_30_plus_only_matches_30_plus(self):
        self.last_update(job(1, keywords=["SQL", "AWS"], date="30+"))
        old, new = self.run_on(job(2, date="30+"), job(3, date=1))
        self.assertEqual(old["keywords"], ["SQL", "AWS"])
        self.assertEqual(self.read, [new["url"]])

    def test_equal_jobs_of_different_weeks_are_read_apart(self):
        self.run_on(job(1, date=0), job(2, date=2), job(3, date=20), job(4, date="30+"), job(5, date="30+"))
        self.assertEqual(len(self.read), 3)

    def test_equal_jobs_share_one_request(self):
        jobs = self.run_on(*[job(n) for n in range(5)])
        self.assertEqual(len(self.read), 1)
        self.assertTrue(all(j["keywords"] == jobs[0]["keywords"] and j["keywords"] for j in jobs))

    def test_keywords_of_the_title_only_do_not_count_as_read(self):
        self.last_update(job(1, title="Python Developer", keywords=boards.extract_keywords("Python Developer")))
        self.run_on(job(1, title="Python Developer"))
        self.assertEqual(len(self.read), 1)

    def test_missing_date_comes_from_the_last_update_and_grows(self):
        self.last_update(job(1, keywords=["SQL", "AWS"]), days=2)
        same, other = self.run_on(job(1, date=None), job(2, date=None))
        self.assertEqual(same["date"], 5)
        self.assertEqual(self.read, [other["url"]])  # a new link needs its own date

    def test_every_job_is_read_again_in_turn(self):
        self.last_update(job(1, keywords=["SQL", "AWS"]))
        reuse.REREAD_DAYS = 1
        (a,) = self.run_on(job(1))
        self.assertEqual(len(self.read), 1)
        self.assertNotIn("AWS", a["keywords"])


if __name__ == "__main__":
    unittest.main()
