from . import boards, net
from .codes.date import days_since
from .codes.exp import extract_experience_level
from .codes.remoty import is_remote, set_remote_type
from .codes.keywords import extract as extract_keywords
from .codes.geoloc import extract_locations as _geoloc_extract_locations


# ============================================================
# CONFIG
# ============================================================

NAME = "ASHBY"
TENANTS_FILE = "data/ashby.json"
load_tenants = boards.load_slugs

BASE_URL = "https://api.ashbyhq.com/posting-api/job-board/{token}"


# ============================================================
# PARSE
# ============================================================

def _location_entry_from_postal(postal):
    """Build one {country, city} entry from a postalAddress object.
    `city` is omitted entirely when Ashby didn't provide one - never a
    null placeholder. Returns None if there's no country either (nothing
    usable in this address)."""
    if not postal:
        return None

    country = postal.get("addressCountry")
    city = postal.get("addressLocality")

    if not country:
        return None

    entry = {"country": country}
    if city:
        entry["city"] = city

    return entry


def _extract_locations(job):
    """Collect one {country, city} entry per address mentioned across the
    job's primary address AND all of its secondaryLocations, in order,
    de-duplicated. Returns a list - empty if Ashby gave us no address
    data at all.

    Structured postalAddress data (real ATS-provided city/country) is
    always preferred. Only when Ashby gives us NO postal address at
    all do we fall back, as a last resort, to parsing/matching the
    free-text `location` display field via geoloc."""
    locations = []

    def add(entry):
        if entry and entry not in locations:
            locations.append(entry)

    add(_location_entry_from_postal((job.get("address") or {}).get("postalAddress")))

    for secondary in job.get("secondaryLocations") or []:
        add(_location_entry_from_postal((secondary.get("address") or {}).get("postalAddress")))

    if not locations:
        for entry in _geoloc_extract_locations([job.get("location")]):
            add(entry)

    return locations


def _parse_job(job, token, org_name):
    """Turn a raw Ashby job into our clean job shape."""
    title = job.get("title")
    location_name = job.get("location") or ""

    # Ashby models remote status two ways: a nullable boolean `isRemote`,
    # or a free-text `workplaceType` ("Remote"/"Hybrid"/"InOffice"/None).
    # Same handling as Greenhouse's metadata: a real bool goes straight to
    # is_remote()'s explicit flag; otherwise workplaceType (if present)
    # gets folded into the keyword-search signal alongside location.
    is_remote_flag = job.get("isRemote")
    workplace_type = job.get("workplaceType")

    if isinstance(is_remote_flag, bool):
        remote = is_remote(location_name, title, ats_remote_flag=is_remote_flag)
    else:
        remote_text = workplace_type if isinstance(workplace_type, str) else None
        remote_signal = " ".join(filter(None, [location_name, remote_text]))
        remote = is_remote(remote_signal, title)

    parsed = {
        "company": org_name or token,
        "title": title,
        "url": job.get("jobUrl"),
        "date": days_since(job.get("publishedAt")),
        "seniority": extract_experience_level(title),
        "remote": remote,
    }

    # NOTE: Ashby's "locations" (plural) is a list of {country, city}
    # pairs - deliberately NOT the same shape as Greenhouse/Workday's
    # "location" (singular), which is a plain display string. Keeping
    # the key names different avoids consumers silently treating a list
    # as a string (or vice versa) when merging output across scrapers.
    locations = _extract_locations(job)
    if locations:
        parsed["locations"] = locations


    set_remote_type(parsed, workplace_type, location_name, title)

    keywords = extract_keywords(" ".join([title or "", job.get("descriptionPlain") or job.get("descriptionHtml") or ""]))  # the text itself is not saved
    if keywords:
        parsed["keywords"] = keywords

    return parsed


# ============================================================
# FETCH JOBS (one call returns the whole board)
# ============================================================

def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    try:
        data = net.get(BASE_URL.format(token=token)).json()
        if data.get("errors"):  # an unknown board can answer 200
            raise ValueError(f"Ashby API error: {data['errors']}")
    except Exception as e:
        return boards.failed(e)
    org_name = data.get("organizationName") or token
    jobs = [_parse_job(j, token, org_name) for j in data.get("jobs", [])]
    return boards.result(jobs, len(jobs))
