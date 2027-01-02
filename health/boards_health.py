"""Removes dead boards from the lists of the newer platforms. Only a clear "no such board"
(error_type "not_found") removes one; a block or an error keeps it.

Usage: python health/boards_health.py [breezy,jazzhr,...]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scrap import SCRAPERS
from health._common import run_health_check

# Single companies, and platforms with their own health script. An unknown adpmyjobs site answers 400;
# the big career sites are few and too valuable to drop for one bad day.
SKIP = {"avature", "amazon", "google", "apple", "meta", "workwithindies", "adpmyjobs", "giants", "sites", "eightfold", "phenom", "talentbrew", "paylocity", "workday",
        "ashby", "greenhouse", "lever", "bamboohr", "workable", "recruitee", "personio"}

if __name__ == "__main__":
    chosen = sys.argv[1].split(",") if len(sys.argv) > 1 else [n for n in SCRAPERS if n not in SKIP]
    for module in (SCRAPERS[name] for name in chosen):
        with open(module.TENANTS_FILE, encoding="utf-8") as f:
            before = f.read()
        kept, _ = run_health_check(module, workers=10)
        if not kept:  # nothing alive means the site changed or blocked us
            print(f"[{module.NAME}] no board answered, keeping the old list")
            with open(module.TENANTS_FILE, "w", encoding="utf-8") as f:
                f.write(before)
