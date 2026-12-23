"""Run offline: python -m unittest -v test_keywords."""
import unittest
from unittest.mock import patch

import main
from scrappy.codes.keywords import canonical, extract


def job(title, keywords=None, level="junior", date=1):
    return {"company": "x", "title": title, "experience_level": level, "date": date,
            **({"keywords": keywords} if keywords else {})}


class ExtractTests(unittest.TestCase):
    def test_spellings_and_html(self):
        found = extract("<p>K8s &amp; Amazon Web Services, CI/CD, C/C++, Go and Node.js</p>")
        for word in ("kubernetes", "aws", "ci/cd", "c", "c++", "go", "node.js"):
            self.assertIn(word, found)

    def test_everyday_words(self):
        self.assertEqual(extract("Series C startup, go-to-market, R&D, we react. Excel in a team (m/w/d)."), [])

    def test_canonical(self):
        self.assertEqual(canonical(" K8s "), "kubernetes")


class SearchTests(unittest.TestCase):
    def search(self, rows, **params):
        with patch.object(main, "load_jobs", return_value=rows):
            return main.get_jobs(params)

    def test_most_matches_first_and_no_match_left_out(self):
        rows = [job("One", ["docker"]), job("Three", ["aws", "docker", "kubernetes"]), job("Driller"),
                job("Docker AWS intern", level="intern"), job("K8s Engineer")]
        result = self.search(rows, keywords="docker, aws, k8s", exp="junior", amount="2")
        self.assertEqual(result["total_matched"], 3)
        self.assertEqual([j["title"] for j in result["jobs"]][0], "Three")
        self.assertEqual(result["jobs"][0]["matched"], ["docker", "aws", "kubernetes"])
        self.assertNotIn("matched", rows[1])

    def test_q_or_keywords_needed(self):
        with self.assertRaises(ValueError):
            self.search([], exp="junior")


if __name__ == "__main__":
    unittest.main()
