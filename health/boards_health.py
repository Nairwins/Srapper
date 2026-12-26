"""Removes dead boards from the SmartRecruiters, Teamtailor, Rippling, Breezy,
Pinpoint, Jobvite, JazzHR, JOIN, Polymer, HRMOS and Y Combinator lists. Their IDs were guessed from company names, so many are dead.

Usage: python health/boards_health.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scrappy import smartscrap, teamscrap, ripplingscrap, breezyscrap, pinpointscrap
from scrappy import jobvitescrap, jazzhrscrap, joinscrap, polymerscrap, hrmosscrap, ycombinatorscrap
from health._common import run_health_check

if __name__ == "__main__":
    for module in (smartscrap, teamscrap, ripplingscrap, breezyscrap, pinpointscrap,
                   jobvitescrap, jazzhrscrap, joinscrap, polymerscrap, hrmosscrap, ycombinatorscrap):
        with open(module.TENANTS_FILE, encoding="utf-8") as f:
            before = f.read()
        kept, _ = run_health_check(module, workers=10)
        if not kept:  # nothing alive means the site changed or blocked us
            print(f"[{module.NAME}] no board answered, keeping the old list")
            with open(module.TENANTS_FILE, "w", encoding="utf-8") as f:
                f.write(before)
