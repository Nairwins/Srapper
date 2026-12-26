import unittest

from dedupe import dedupe


def job(url, title="Dev", date=1, city="Paris", company="Acme"):
    places = [{"country": "FR", "city": city}] if city else []
    return {"company": company, "title": title, "url": url, "date": date, "locations": places}


class DedupeTest(unittest.TestCase):
    def urls(self, jobs):
        return [j["url"] for j in dedupe(jobs)]

    def test_same_link_once(self):
        self.assertEqual(self.urls([job("a"), job("a", title="Other")]), ["a"])

    def test_same_name_and_place_keeps_newest(self):
        self.assertEqual(self.urls([job("old", date="30+"), job("new", title=" dev ", date=2)]), ["new"])

    def test_different_city_or_company_stays(self):
        self.assertEqual(len(dedupe([job("a"), job("b", city="Lyon"), job("c", company="Other")])), 3)

    def test_no_location_is_not_matched_by_name(self):
        self.assertEqual(len(dedupe([job("a", city=None), job("b", city=None)])), 2)


if __name__ == "__main__":
    unittest.main()
