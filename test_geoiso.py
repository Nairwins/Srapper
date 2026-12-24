"""Run offline: python -m unittest -v test_geoiso."""
import unittest

from scrappy.codes.geoiso import iso_locations, locate


class IsoTests(unittest.TestCase):
    def test_places(self):
        cases = {"London": "GB", "Mclean, VA": "US", "Rabat, MA": "MA", "Somerville, MA": "US", "Toronto, CA": "CA",
                 "Casablanca": "MA", "Florida": "US", "All of New York State": "US", "Baldwin NY": "US",
                 "San Mateo, CA United States": "US", "Remote US": "US", "Atlanta, Georgia": "US",
                 "Tbilisi, Georgia": "GE", "Alabama, Arkansas, Georgia, Ohio, and Tennessee": "US"}
        for text, code in cases.items():
            with self.subTest(text=text):
                self.assertEqual(locate({"city": text}).get("country"), code)

    def test_no_guessing(self):
        for text in ["Europe", "EMEA", "Hybrid", "Worldwide", "Georgia"]:
            with self.subTest(text=text):
                self.assertEqual(locate({"city": text}), {"city": text})

    def test_shape(self):
        self.assertEqual(locate({"country": "Morocco", "city": "Rabat"}), {"country": "MA", "city": "Rabat"})
        self.assertEqual(locate({"country": "California"}), {"country": "US"})
        self.assertEqual(locate({"state": "CA", "city": "Irvine"}), {"country": "US", "city": "Irvine"})
        self.assertEqual(locate({"state": "Texas"}), {"country": "US"})
        job = {"locations": [{"city": "Remote US"}, {"country": "United States"}]}
        self.assertEqual(iso_locations(job)["locations"], [{"country": "US"}])


if __name__ == "__main__":
    unittest.main()
