from datetime import datetime, timezone

from . import boards, net
from .codes.exp import extract_experience_level
from .codes.remoty import is_remote, set_remote_type
from .codes.keywords import extract as extract_keywords
from .codes.geoloc import extract_locations as _geoloc_extract_locations


# ============================================================
# CONFIG
# ============================================================

NAME = "GREENHOUSE"
TENANTS_FILE = "data/greenhouse.json"
load_tenants = boards.load_slugs

BASE_URL = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"

# Metadata field names (lowercased) that indicate remote/workplace type.
REMOTE_METADATA_KEYS = ["workplace type", "remote", "work location type", "location type"]


# ============================================================
# JOB LINK
# ============================================================

def _job_url(url, token):
    """A link on the company's own site does not say which board it is on: add it."""
    if url and "gh_jid=" in url and "greenhouse.io" not in url:
        url += f"&gh_board={token}"
    return url


# ============================================================
# PARSE
# ============================================================

def _extract_remote(job):
    """Look through job metadata for a workplace-type / remote field.
    Returns the raw text value (e.g. "Remote", "Hybrid", "Onsite") or None -
    used as a keyword signal for is_remote(), not as a boolean itself,
    since its wording varies by company."""
    metadata = job.get("metadata")
    if not metadata:
        return None

    for m in metadata:
        name = (m.get("name") or "").strip().lower()
        if any(key in name for key in REMOTE_METADATA_KEYS):
            return m.get("value")

    return None


def _days_since(iso_timestamp):
    """Convert Greenhouse's ISO 'updated_at' timestamp into the same
    days-ago int that Workday's parse_posted_days_ago() produces, so
    both scrapers' 'date' field means the same thing."""
    if not iso_timestamp:
        return None

    try:
        posted = datetime.fromisoformat(str(iso_timestamp).replace("Z", "+00:00"))
    except ValueError:
        return None

    if posted.tzinfo is None:
        posted = posted.replace(tzinfo=timezone.utc)

    delta = datetime.now(timezone.utc) - posted

    return max(delta.days, 0)


def _parse_job(job, token):
    """Turn a raw Greenhouse job into our clean job shape."""
    title = job.get("title")
    location_name = (job.get("location") or {}).get("name", "")
    remote_field = _extract_remote(job)

    # Some companies model "Remote" as a boolean checkbox field in
    # Greenhouse (True/False), others as free text (e.g. "Remote",
    # "Hybrid"). Handle both: a bool goes straight to is_remote()'s
    # explicit flag; text gets folded into the keyword-search signal.
    if isinstance(remote_field, bool):
        remote = is_remote(location_name, title, ats_remote_flag=remote_field)
    else:
        remote_text = remote_field if isinstance(remote_field, str) else None
        remote_signal = " ".join(filter(None, [location_name, remote_text]))
        remote = is_remote(remote_signal, title)

    # Same `locations` output shape as every other scraper: a list of
    # {"country", "city"} dicts, "city" omitted when unknown. Greenhouse
    # only gives us a single free-text display string, which can itself
    # list several locations (e.g. "New York or Remote") - geoloc's
    # extract_locations() splits that apart, structural-parses each
    # piece, and only falls back to popular city/country matching as a
    # last resort.
    locations = _geoloc_extract_locations([location_name])

    parsed = {
        "company": token,
        "title": title,
        "url": _job_url(job.get("absolute_url"), token),
        "date": _days_since(job.get("updated_at")),
        "seniority": extract_experience_level(title),
        "remote": remote,
    }

    set_remote_type(parsed, remote_field, location_name, title)

    if locations:
        parsed["locations"] = locations


    keywords = extract_keywords(" ".join([title or "", job.get("content") or ""]))  # the text itself is not saved
    if keywords:
        parsed["keywords"] = keywords

    return parsed


# ============================================================
# FETCH JOBS (one call returns the whole board)
# ============================================================

def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    try:
        data = net.get(BASE_URL.format(token=token), timeout=60).json()["jobs"]
    except Exception as e:
        return boards.failed(e)
    jobs = [_parse_job(j, token) for j in data]
    return boards.result(jobs, len(jobs))
