import re
import xml.etree.ElementTree as ET

from . import boards, net
from .codes.date import days_since
from .codes.exp import extract_experience_level
from .codes.remoty import is_remote, set_remote_type
from .codes.keywords import extract as extract_keywords
from .codes.geoloc import extract_locations as _geoloc_extract_locations


# ============================================================
# CONFIG
# ============================================================

NAME = "PERSONIO"
TENANTS_FILE = "data/personio.json"
load_tenants = boards.load_slugs

BASE_URL = "https://{token}.jobs.personio.de/xml?language=en"
JOB_URL = "https://{token}.jobs.personio.de/job/{job_id}"


# ============================================================
# PARSE - experience level
# ============================================================
#
# Priority (explicit signal first, keyword fallback second - same
# pattern as leverscrap.py's commitment/title handling):
#   1. employmentType == "intern"/"trainee"  -> intern, decisive
#   2. seniority mapped through the table below, when it's one of
#      Personio's four known values           -> decisive
#   3. keyword search over the title           -> fallback
#
# seniority is an optional dropdown field companies frequently leave
# blank, so it's common to fall all the way through to the title.

_SENIORITY_MAP = {
    "student": "intern",
    "entry-level": "junior",
    "experienced": "mid",
    "executive": "senior",
}


def _classify_experience(employment_type, seniority, title):
    employment_type = (employment_type or "").strip().lower()
    if employment_type in ("intern", "trainee"):
        return "intern"

    mapped = _SENIORITY_MAP.get((seniority or "").strip().lower())
    if mapped:
        return mapped

    return extract_experience_level(title)


# ============================================================
# PARSE - misc
# ============================================================

_TZ_NO_COLON_RE = re.compile(r"([+-]\d{2})(\d{2})$")


def _iso_with_colon(timestamp):
    """Personio's createdAt offset has no colon ("+0200"). Older
    Pythons' fromisoformat() (which days_since() uses) only accept
    "+02:00", so normalize it defensively before handing it off."""
    if not timestamp:
        return timestamp
    return _TZ_NO_COLON_RE.sub(r"\1:\2", timestamp.strip())


# office text observed in real feeds sometimes leads with a workplace
# descriptor ("Hybrid - Barcelona, Spain", "On-site - Berlin"). geoloc's
# structural fallback already strips a "Remote -" prefix on its own,
# but not "Hybrid"/"On-site" - left alone, that prefix leaks into the
# parsed city (e.g. "Hybrid - Barcelona" as the "city") whenever the
# real city isn't in geoloc's popular-city list. Strip it here, before
# handing the string to geoloc, for location-extraction purposes only
# - the untouched original is still what's used for remote detection.
_WORKPLACE_PREFIX_RE = re.compile(r"^(?:hybrid|on-?site)\s*[-:,]\s*", re.IGNORECASE)


def _clean_for_geoloc(office):
    return _WORKPLACE_PREFIX_RE.sub("", office).strip()


def _extract_locations(offices):
    if not offices:
        return []
    return _geoloc_extract_locations([_clean_for_geoloc(o) for o in offices])


def _all_offices(position):
    """Personio jobs can have a primary <office> plus zero or more
    extra ones nested under <additionalOffices><office>...</office>
    (can be a single <office> or several). Collect every office string
    so multi-location postings ("Hybrid - Barcelona, Spain" +
    "Hybrid - London") don't silently lose all but the first."""
    offices = []

    primary = position.findtext("office")
    if primary and primary.strip():
        offices.append(primary.strip())

    additional = position.find("additionalOffices")
    if additional is not None:
        for office_el in additional.findall("office"):
            if office_el.text and office_el.text.strip():
                offices.append(office_el.text.strip())

    return offices


def _parse_job(position, token):
    job_id = position.findtext("id")
    title = position.findtext("name")
    offices = _all_offices(position)
    office_signal = " ".join(offices)
    employment_type = position.findtext("employmentType")
    seniority = position.findtext("seniority")
    created_at = position.findtext("createdAt")

    parsed = {
        "company": token,
        "title": title,
        "url": JOB_URL.format(token=token, job_id=job_id) if job_id else None,
        "date": days_since(_iso_with_colon(created_at)),
        "seniority": _classify_experience(employment_type, seniority, title),
        "remote": is_remote(office_signal, title),
    }

    set_remote_type(parsed, None, office_signal, title)

    locations = _extract_locations(offices)
    if locations:
        parsed["locations"] = locations


    keywords = extract_keywords(" ".join([title or ""] + [v.text or "" for v in position.findall(".//jobDescription/value")]))  # the text itself is not saved
    if keywords:
        parsed["keywords"] = keywords

    return parsed


# ============================================================
# FETCH JOBS (one call returns the whole board)
# ============================================================

def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    try:
        boards.check_robots(f"{token}.jobs.personio.de")
        # bytes, not text: the XML states its own encoding
        root = ET.fromstring(net.get(BASE_URL.format(token=token)).content)
    except ET.ParseError as e:  # a missing board is a 404, so this one may just be broken today
        return boards.failed(RuntimeError(f"unreadable XML: {e}"))
    except Exception as e:
        return boards.failed(e)
    jobs = [_parse_job(position, token) for position in root.findall(".//position")]
    return boards.result(jobs, len(jobs))
