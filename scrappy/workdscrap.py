import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from . import net, reuse
from .codes.exp import extract_experience_level
from .codes.remoty import is_remote, set_remote_type
from .codes.date import parse_posted_days_ago
from .codes.geoloc import extract_locations as _geoloc_extract_locations
from .codes.keywords import extract as extract_keywords


# ============================================================
# CONFIG
# ============================================================

NAME = "WORKDAY"
TENANTS_FILE = "data/workday.json"
PAGE_SIZE = 20
SEARCH_CAP = 2_000  # one search never shows more; bigger boards are split by a filter

# These clusters answer GitHub's servers with a bot challenge, so they are not called.
# Their boards stay in the list. WORKDAY_CLUSTERS=all calls every cluster.
CHALLENGED = {"wd1", "wd3", "wd5", "wd103"}

# Listing and descriptions together must fit in this.
TIME_LIMIT = 4 * 60 * 60
MAX_PAGES = 3_000
WORKERS = 48  # net.py paces each cluster on its own

# Descriptions cost one extra request per job.
FETCH_DESCRIPTIONS = True


# ============================================================
# LOAD TENANTS
# ============================================================

def load_tenants(tenants_file=None):

    path = tenants_file or TENANTS_FILE

    with open(path, "r", encoding="utf-8") as f:
        raw_list = json.load(f)

    tenants = []
    skipped = 0

    for entry in raw_list:
        parts = entry.split("|")

        if len(parts) != 3:
            print(f"  [!] SKIPPING malformed entry: {entry}")
            continue

        tenant, wd, site = (p.strip() for p in parts)

        if wd in CHALLENGED and os.environ.get("WORKDAY_CLUSTERS") != "all":
            skipped += 1
            continue

        tenants.append({
            "key": f"{tenant}|{wd}|{site}",
            "label": tenant,
            "tenant": tenant,
            "wd": wd,
            "site": site,
        })

    if skipped:
        print(f"WORKDAY: {skipped:,} boards on {', '.join(sorted(CHALLENGED))} not called (bot challenge)")

    # one board of each cluster in turn, so every cluster is busy from the start
    seen = {}
    for t in tenants:
        seen[t["wd"]] = t["turn"] = seen.get(t["wd"], 0) + 1
    return sorted(tenants, key=lambda t: t["turn"])


# ============================================================
# BUILD URL
# ============================================================

def _build_url(tenant, wd, site):
    return (
        f"https://{tenant}.{wd}.myworkdayjobs.com"
        f"/wday/cxs/{tenant}/{site}/jobs"
    )


# ============================================================
# FETCH ONE PAGE (raw HTTP)
# ============================================================

def _fetch_page(url, offset, facets):
    return net.post(url, json={
        "limit": PAGE_SIZE, "offset": offset, "searchText": "", "appliedFacets": facets,
    }).json()


def _filters(facets):
    """Every filter of a search as {parameter: {value id: jobs}}; filters can be nested in groups."""
    found = {}
    for facet in facets or []:
        for value in facet.get("values") or []:
            if value.get("id") and value.get("count"):
                found.setdefault(facet.get("facetParameter"), {})[value["id"]] = value["count"]
            elif value.get("facetParameter"):
                for name, values in _filters([value]).items():
                    found.setdefault(name, {}).update(values)
    found.pop(None, None)
    return found


def _split(facets, applied):
    """Smaller searches covering the same jobs: the filter covering most jobs, cut finest."""
    options = {n: v for n, v in _filters(facets).items() if n not in applied and len(v) > 1}
    if not options:
        return []
    def score(item):
        counts = item[1].values()
        return min(sum(counts), 50_000) - 2 * max(counts)
    name, values = max(options.items(), key=score)
    return [{**applied, name: [v]} for v in values]


# ============================================================
# PARSE
# ============================================================

_LOCATION_FROM_PATH_RE = re.compile(r"/job/([^/]+)/")
_GENERIC_LOCATION_COUNT_RE = re.compile(r"^\d+\s+Locations?$", re.IGNORECASE)


def _extract_location_from_path(external_path):
    """Workday job URLs embed a location slug like "san-francisco-ca" or
    "new-york-ny" - city words joined by hyphens, then a trailing
    2-3 letter state/country code, also hyphen-joined. Blindly
    replacing every hyphen with a comma (the old approach) mangles any
    multi-word city ("san-francisco-ca" -> "san, francisco, ca", losing
    "francisco" once comma-split). Instead, treat only the LAST
    hyphen-segment as the region and join everything before it back
    into the city name."""
    if not external_path:
        return None

    match = _LOCATION_FROM_PATH_RE.search(external_path)
    if not match:
        return None

    if "---" in match.group(1):  # "California---Palo-Alto": region first
        return ", ".join(p.replace("-", " ").strip() for p in reversed(match.group(1).split("---")))

    parts = [p for p in match.group(1).split("-") if p]
    if not parts:
        return None

    if len(parts) == 1:
        return parts[0].replace("_", " ").title()

    city = " ".join(parts[:-1]).replace("_", " ").title()
    region = parts[-1]
    region = region.upper() if len(region) <= 3 else region.title()

    return f"{city}, {region}"


def _is_useful_location(text):
    if not text:
        return False
    return not _GENERIC_LOCATION_COUNT_RE.match(text.strip())


def _extract_locations(api_locations, path_location):
    """Same `locations` output shape as every other scraper: a list of
    {"country", "city"} dicts, "city" omitted when unknown.

    Prefer the API's own location text (it can list several locations
    joined with "; ", e.g. "New York, NY; Remote - USA" - geoloc's
    extract_locations() splits that apart). Only fall back to the
    URL-derived location when the API text isn't useful (e.g.
    Workday's generic "3 Locations" placeholder). Either way, geoloc's
    popular-list matcher does the actual detection and canonicalizes
    the spelling to match every other scraper's output."""
    if _is_useful_location(api_locations):
        raw_candidates = [api_locations]
    elif path_location:
        raw_candidates = [path_location]
    elif api_locations:
        raw_candidates = [api_locations]
    else:
        raw_candidates = []

    return _geoloc_extract_locations(raw_candidates)


def _parse_job(job, tenant, wd, site):
    """Turn a raw Workday job into our clean job shape."""
    external_path = job.get("externalPath")

    job_url = (
        f"https://{tenant}.{wd}.myworkdayjobs.com/{site}{external_path}"
        if external_path
        else None
    )

    api_locations = job.get(
        "locationsText",
        (job.get("bulletFields") or [None])[0],
    )
    path_location = _extract_location_from_path(external_path)

    locations = _extract_locations(api_locations, path_location)

    # Check both sources for "remote" - the URL segment is often the
    remote_signal = " ".join(filter(None, [api_locations, path_location]))

    remote = is_remote(
        remote_signal,
        job.get("title"),
        ats_remote_flag=job.get("IsRemote"),
    )

    posted_days = parse_posted_days_ago(job.get("postedOn"))

    clean_job = {
        "company": tenant,
        "title": job.get("title"),
        "url": job_url,
        "seniority": extract_experience_level(job.get("title")),
    }

    if locations:
        clean_job["locations"] = locations

    if posted_days is not None:
        clean_job["date"] = posted_days

    if remote:
        clean_job["remote"] = True

    set_remote_type(clean_job, job.get("remoteType"), remote_signal, job.get("title"))

    return clean_job


# ============================================================
# DESCRIPTION -> KEYWORDS (runs after every job is listed)
# ============================================================

_JOB_URL_RE = re.compile(r"https://(([^./]+)\.[^/]+)/([^/]+)(/.+)")


def _add_keywords(job):
    """Fetch one job's description and keep only its keywords."""
    match = _JOB_URL_RE.match(job.get("url") or "")
    if not match:
        return
    host, tenant, site, path = match.groups()

    try:
        data = net.get(f"https://{host}/wday/cxs/{tenant}/{site}{path}", tries=1).json()
        text = data["jobPostingInfo"]["jobDescription"]
    except (net.Blocked, RuntimeError, requests.RequestException, ValueError, KeyError, TypeError):
        return

    keywords = extract_keywords(f"{job.get('title') or ''} {text}")  # the text itself is not saved
    if keywords:
        job["keywords"] = keywords


def _age(job):
    """Sort key: newest first, "30+" after 30, unknown last."""
    date = job.get("date")
    if date is None:
        return 10_000
    if isinstance(date, str):
        return int(date.rstrip("+")) + 0.5
    return date


def add_descriptions(jobs, deadline):
    """Add keywords, newest first, each cluster in its own threads, until the deadline."""
    if not FETCH_DESCRIPTIONS:
        return

    to_read, copies = reuse.known(jobs, NAME)
    clusters = {}
    for job in sorted(to_read, key=_age):
        clusters.setdefault(net.site_name(job.get("url") or ""), []).append(job)

    def read(queue):
        for job in queue:
            if time.monotonic() >= deadline:
                return
            if net.rate(job["url"]) < 0.5:  # too slow for one more request per job
                return
            _add_keywords(job)

    with ThreadPoolExecutor(3 * max(1, len(clusters))) as pool:
        for queue in clusters.values():
            for i in range(3):
                pool.submit(read, queue[i::3])

    reuse.share(to_read, copies)
    found = sum(1 for job in jobs if job.get("keywords"))
    print(f"WORKDAY keywords: {found:,} of {len(jobs):,} jobs")


# ============================================================
# FETCH JOBS
# ============================================================

def _failed(error):
    gone = isinstance(error, requests.HTTPError) and error.response.status_code == 404
    return {"jobs": [], "total": None, "error": f"HTTP 404: {error}" if gone else str(error),
            "error_type": "not_found" if gone else "other", "done": True, "next_offset": None}


def fetch_jobs(tenant_info, offset):
    """One page. A board over SEARCH_CAP is read again in filtered searches: the ones still
    to read wait in tenant_info["searches"], and offset counts inside the current one."""
    tenant, wd, site = tenant_info["tenant"], tenant_info["wd"], tenant_info["site"]
    if not tenant_info.get("searches"):
        tenant_info.update(searches=[{}], seen=set(), board_total=None)
        offset = 0
    searches, seen = tenant_info["searches"], tenant_info["seen"]
    applied = searches[0]

    try:
        data = _fetch_page(_build_url(tenant, wd, site), offset, applied)
        raw_jobs = data.get("jobPostings") or []
        if offset == 0:
            tenant_info["search_total"] = data.get("total") or 0  # later pages say 0
            if tenant_info["board_total"] is None:
                tenant_info["board_total"] = tenant_info["search_total"]
        total = tenant_info["search_total"]
        jobs = [_parse_job(j, tenant, wd, site) for j in raw_jobs if j.get("externalPath")]
    except (net.Blocked, RuntimeError, requests.RequestException, ValueError, AttributeError) as e:
        tenant_info["searches"] = None
        return _failed(e)

    jobs = [j for j in jobs if j["url"] not in seen]
    seen.update(j["url"] for j in jobs)

    smaller = _split(data.get("facets"), applied) if offset == 0 and total >= SEARCH_CAP and len(applied) < 3 else []
    next_offset = offset + PAGE_SIZE
    if smaller:
        searches[:1] = smaller
        next_offset = 0
    elif len(raw_jobs) < PAGE_SIZE or next_offset >= min(total or SEARCH_CAP, SEARCH_CAP):
        searches.pop(0)
        next_offset = 0

    done = not searches
    return {"jobs": jobs, "total": tenant_info["board_total"], "error": None, "error_type": None,
            "done": done, "next_offset": None if done else next_offset}
