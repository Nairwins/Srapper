"""Run offline: python -m unittest -v test_languages."""
import re
import unittest

from dedupe import _has_keywords
from scrappy.codes.keywords import LANGUAGES, extract, listed


class LanguageTests(unittest.TestCase):
    def test_saved_in_english(self):
        for title, word in (("Verkäufer (m/w/d)", "sales"), ("销售工程师", "sales"), ("施工管理", "construction management"),
                            ("Técnico de Enfermagem", "nursing assistant"), ("Infirmière de nuit", "nursing"),
                            ("프로젝트 매니저", "project management"), ("Водитель", "driving"), ("House Cleaner", "cleaning"),
                            ("Magazijnmedewerker", "warehousing"), ("Magazzinieri e mulettista", "forklift")):
            self.assertIn(word, extract(title), title)

    def test_english_with_keywords_stays_the_same(self):
        text = ("We are looking for a developer who will work with the team on Python, Docker and AWS. You will "
                "talk to the customers of our stores and you will drive the plans of our German office.")
        self.assertEqual(extract(text), listed(text))

    def test_perks_are_not_skills(self):
        self.assertNotIn("dentistry", extract("Vendedor. Plano odontológico e vale alimentação"))
        self.assertNotIn("elderly care", extract("営業 介護休暇あり 社会保険完備"))

    def test_last_resort(self):
        self.assertEqual(extract("Techniker"), ["engineering"])
        self.assertNotIn("engineering", extract("Servicetechniker Kältetechnik"))

    def test_jobs_without_any_keyword(self):
        self.assertFalse(_has_keywords({"title": "Zzyzx"}))
        job = {"title": "Koch"}
        self.assertTrue(_has_keywords(job) and job["keywords"] == ["cooking"])

    def test_file(self):
        for line in LANGUAGES.read_text(encoding="utf-8").splitlines():
            if line.strip() and line[0] not in "#[":
                self.assertRegex(line, r"^[^=]+ = [^=]+$")
                for term in line.split(" = ")[1].split(", "):
                    self.assertIsNone(re.search(r".\*.", term.strip("*") and term[1:-1]), term)


if __name__ == "__main__":
    unittest.main()
