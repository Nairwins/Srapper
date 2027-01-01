import json
import os
import re

from . import boards, net
from .codes.date import days_since
from .codes.exp import extract_experience_level
from .codes.remoty import is_remote, set_remote_type
from .codes.keywords import extract as extract_keywords
from .codes.geoloc import canonicalize_country, canonicalize_city


# ============================================================
# CONFIG
# ============================================================

NAME = "WORKABLE"
TENANTS_FILE = "data/workable.json"
FIRST_FILE = "data/workable_first.json"

BASE_URL = "https://apply.workable.com/api/v1/widget/accounts/{token}?details=true"


def load_tenants(tenants_file=None):
    """Workable answers about 500 requests a run: the boards with the most jobs go first."""
    path = tenants_file or TENANTS_FILE
    tenants = boards.load_slugs(path)
    if path == TENANTS_FILE and os.path.exists(FIRST_FILE):
        with open(FIRST_FILE, "r", encoding="utf-8") as f:
            order = {slug: i for i, slug in enumerate(json.load(f))}
        tenants.sort(key=lambda t: order.get(t["key"], len(order)))
    return tenants


def _first_present(d, keys):
    if not d:
        return None
    for key in keys:
        value = d.get(key)
        if value not in (None, ""):
            return value
    return None


_ID_KEYS = ["shortcode", "id", "key"]
_URL_KEYS = ["url", "shortlink", "application_url"]
_POSTED_KEYS = ["created_at", "published_on"]

_COUNTRY_KEYS = ["country", "country_name", "country_code"]
_CITY_KEYS = ["city"]


# ============================================================
# PARSE - locations
# ============================================================
#
# Workable's job objects carry a structured "location" dict (country,
# city, telecommuting flag) and, for multi-location postings, a
# parallel "locations" array with one entry per posted location. Both
# are definitive, ATS-provided geography - same as Ashby's
# postalAddress or BambooHR's location object - so we never re-guess
# these through geoloc's popular-list matcher. We DO still run
# country/city through canonicalize_country()/canonicalize_city() (an
# exact-match lookup, not a search) so the spelling matches every
# other scraper's output for the same place.

def _location_entry_from_dict(loc):
    if not loc or not isinstance(loc, dict):
        return None

    country = _first_present(loc, _COUNTRY_KEYS)
    city = _first_present(loc, _CITY_KEYS)

    if not country and not city:
        return None

    entry = {}
    if country:
        entry["country"] = canonicalize_country(country)
    if city:
        entry["city"] = canonicalize_city(city)

    return entry or None


def _extract_locations(job):
    # Multi-location postings: prefer the "locations" array so we
    # don't collapse a job posted in several countries down to just
    # the primary one.
    multi = job.get("locations")
    if isinstance(multi, list) and multi:
        entries = []
        for loc in multi:
            entry = _location_entry_from_dict(loc)
            if entry and entry not in entries:
                entries.append(entry)
        if entries:
            return entries

    single = job.get("location")
    entry = _location_entry_from_dict(single)
    if entry:
        return [entry]

    # Last resort: neither structured field gave us anything, but
    # there's a free-text "location_str" display value - run that
    # through geoloc's main detection path same as the other scrapers.
    location_str = single.get("location_str") if isinstance(single, dict) else None
    if location_str:
        from .codes.geoloc import extract_locations as _geoloc_extract_locations
        return _geoloc_extract_locations([location_str])

    return []


# ============================================================
# PARSE - remote status
# ============================================================
#
# Workable models this explicitly via location.telecommuting (a real
# bool) and/or location.workplace_type ("remote"/"hybrid"/"on_site").
# Same pattern as every other scraper: a real bool goes straight to
# is_remote()'s explicit flag; text gets folded into the keyword
# signal alongside the location string and title.

def _extract_remote(job, location):
    location_str = (location or {}).get("location_str") if isinstance(location, dict) else None
    title = job.get("title")

    telecommuting = (location or {}).get("telecommuting") if isinstance(location, dict) else None
    workplace_type = (location or {}).get("workplace_type") if isinstance(location, dict) else None

    if isinstance(telecommuting, bool):
        return is_remote(location_str, title, ats_remote_flag=telecommuting)

    remote_text = workplace_type if isinstance(workplace_type, str) else None
    remote_signal = " ".join(filter(None, [location_str, remote_text]))
    return is_remote(remote_signal, title)


# ============================================================
# PARSE - full job
# ============================================================

def _parse_job(job, token):
    """Turn a raw Workable job into our clean job shape."""
    title = job.get("title")
    location = job.get("location") if isinstance(job.get("location"), dict) else None

    job_id = _first_present(job, _ID_KEYS)
    job_url = _first_present(job, _URL_KEYS)

    # the widget gives apply.workable.com/j/CODE; keep the company name in the link
    short = re.match(r"https://apply\.workable\.com/j/(\w+)", job_url or "")
    if short:
        job_url = f"https://apply.workable.com/{token}/j/{short.group(1)}/"

    parsed = {
        "company": token,
        "title": title,
        "url": job_url,
        "date": days_since(_first_present(job, _POSTED_KEYS)),
        "seniority": extract_experience_level(title),
        "remote": _extract_remote(job, location),
    }

    place = location or {}
    if job.get("telecommuting") is True:
        parsed["remote"] = True
    set_remote_type(parsed, place.get("workplace_type"), place.get("location_str"), title)

    locations = _extract_locations(job)
    if locations:
        parsed["locations"] = locations


    keywords = extract_keywords(" ".join([title or ""] + [job.get(k) or "" for k in ("description", "requirements", "benefits")]))  # the text itself is not saved
    if keywords:
        parsed["keywords"] = keywords

    return parsed


# ============================================================
# FETCH JOBS (one call returns the whole board)
# ============================================================

def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    try:
        data = net.get(BASE_URL.format(token=token), headers={"Accept": "application/json"}).json()["jobs"]
    except Exception as e:
        return boards.failed(e)
    jobs = [_parse_job(j, token) for j in data]
    return boards.result(jobs, len(jobs))
