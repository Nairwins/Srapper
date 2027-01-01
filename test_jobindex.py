"""Run offline: python -m unittest -v test_jobindex. The index must answer exactly like the plain chunks."""
import contextlib
import gzip
import io
import json
import os
import random
import tempfile
import unittest
from unittest.mock import patch

import dedupe
import main
from jobindex import Index

TITLES = ["Backend Engineer", "Senior Docker Engineer", "K8s / AWS Intern", "Night-shift nurse", "R&amp;D Engineer",
          "İş Analisti Python", "Go Developer <remote>", "Développeur C++", "", "Engineer"]
DATES = [0, 3, 3, 30, "30+", None, 400]


def make_jobs(count):
    pick = random.Random(3).choice
    jobs = []
    for i in range(count):
        job = {"company": pick(["Meta", "meta", "Metaforms", "harmattan-ai"]), "title": pick(TITLES), "url": f"u/{i}",
               "seniority": pick(["junior", "mid", "senior"]), "date": pick(DATES), "remote": pick([True, False]),
               "locations": pick([[], [{"country": "MA", "city": "Rabat"}], [{"country": "FR"}, {"country": "US"}]])}
        if i % 3:
            job["keywords"] = pick([["docker", "aws"], ["python"], ["kubernetes", "python", "go"]])
        if i % 5 == 0:
            job["remote_type"] = "hybrid"
        jobs.append(job)
    return jobs


class IndexTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        for name, value in ((main, {"DATA_DIR": self.folder}), (dedupe, {"CHUNK_JOB_CAP": 300})):
            patcher = patch.multiple(name, **value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(main._cache.update, jobs=None, signature=None)
        with gzip.open(os.path.join(self.folder, "chunk_0001.json.gz"), "wt", encoding="utf-8") as f:
            json.dump(make_jobs(700), f)
        with contextlib.redirect_stdout(io.StringIO()):
            dedupe.main(self.folder)
        self.index = main.load_jobs(force=True)
        self.plain = [job for path in self.index.chunks for job in main._load_one_file(path)]

    def test_same_answers(self):
        self.assertIsInstance(self.index, Index)
        searches = [{"keywords": k} for k in ("docker, k8s, python", "go", "night shift, r&d", "engineer", "i", "zzz")]
        searches += [{"q": q} for q in ("engineer", "backend engineer at meta", "développeur", "???", "is analisti")]
        filters = [{}, {"company": "META"}, {"seniority": "junior,mid"}, {"country": "ma,usa"}, {"days": "30"},
                   {"remote_type": "hybrid"}, {"remote": "false", "days": "3"}, {"offset": "15", "amount": "7"},
                   {"offset": "9999"}, {"days": "-1"}]
        for search in searches:
            for extra in filters:
                params = {"amount": "100", **search, **extra}
                with self.subTest(params), patch.object(main, "load_jobs", return_value=self.plain):
                    expected = main.get_jobs(params)
                with self.subTest(params), patch.object(main, "load_jobs", return_value=self.index):
                    self.assertEqual(main.get_jobs(params), expected)

    def test_other_chunks_ignore_the_index(self):
        with gzip.open(self.index.chunks[0], "wt", encoding="utf-8") as f:
            json.dump(self.plain[:5], f)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertIsInstance(main.load_jobs(force=True), list)


if __name__ == "__main__":
    unittest.main()
