"""Taleo Enterprise career sections: "host|section|company"."""
import collections
import html
import json
import re
from datetime import datetime
from urllib.parse import quote, unquote

from location_identity import normalize

from . import boards, net, sites
from .codes.date import days_since
from .codes.geoiso import places, resolve

NAME = "TALEO"
TENANTS_FILE = "data/taleo.json"
load_tenants = sites.load
TIME_LIMIT = 2 * 60 * 60  # listing and descriptions together
PORTAL = re.compile(r"\bportal=(\d{3,})")
_portals = {}


def _search(page):
    def empty(*names):
        return {"searchFilterSelections": [{"id": n, "selectedValues": []} for n in names]}
    return {"multilineEnabled": False,
            "sortingSelection": {"sortBySelectionParam": "3", "ascendingSortingOrder": "false"},
            "fieldData": {"fields": {"KEYWORD": "", "LOCATION": ""}, "valid": True},
            "filterSelectionParam": empty("POSTING_DATE", "LOCATION", "JOB_FIELD"),
            "advancedSearchFiltersSelectionParam": empty(
                "ORGANIZATION", "LOCATION", "JOB_FIELD", "JOB_NUMBER", "URGENT_JOB", "EMPLOYEE_STATUS",
                "STUDY_LEVEL", "WILL_TRAVEL", "JOB_SHIFT"),
            "pageNo": page}


def _date(columns):
    for text in columns:
        for form in ("%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y", "%Y-%m-%d", "%b-%d-%Y", "%d-%b-%Y"):
            try:
                return datetime.strptime(str(text).strip(), form).isoformat()
            except ValueError:
                pass
    return None


def _places(value):
    try:
        return [str(p) for p in json.loads(value)]
    except (ValueError, TypeError):
        return [value] if value else []


def _readable(place):
    """"US-SD-Aurora" -> "Aurora, SD, US", without a street address"""
    parts = [p.strip() for p in place.split("-") if p.strip()]
    return ", ".join(reversed([p for p in parts if not re.search(r"\d", p)] or parts))


def fetch_jobs(tenant_info, offset=0):
    host, section, page = tenant_info["wd"], tenant_info["site"], offset + 1
    base = f"https://{host}/careersection"
    try:
        if not offset:
            sites.check_robots(f"{base}/{section}/jobsearch.ftl")
            sites.check_robots(f"{base}/rest/jobboard/searchjobs")
            found = PORTAL.search(boards.get(f"{base}/{section}/jobsearch.ftl", lang="en").text)
            if not found:
                raise net.Blocked("section without a portal number")
            _portals[tenant_info["key"]] = found[1]
        data = sites.read_json(net.post(
            f"{base}/rest/jobboard/searchjobs", json=_search(page),
            params={"lang": "en", "portal": _portals[tenant_info["key"]]},
            headers={"tz": "GMT+00:00", "tzname": "UTC"}))
        if data.get("careerSectionUnAvailable"):
            return {**boards.failed("section closed"), "error_type": "not_found"}
        jobs = []
        for row in data["requisitionList"]:
            columns, number = row["column"], row.get("contestNo") or row["jobId"]
            if not sites.mine(tenant_info, host, number):
                continue
            where = row.get("locationsColumns") or []
            named = [p for i in where for p in _places(columns[i])]
            job = boards.make_job(
                tenant_info["label"], boards.plain(columns[row["linkedColumn"]]),
                f"{base}/{section}/jobdetail.ftl?job={quote(number, safe='')}&lang=en",
                _date(c for i, c in enumerate(columns) if i not in where), "; ".join(named))
            if named:
                job["locations"] = [{"city": _readable(p)} for p in named]
            jobs.append(job)
        paging = data["pagingData"]
        last = page * (paging.get("pageSize") or 25) >= paging["totalCount"]
        return boards.result(jobs, paging["totalCount"], last, None if last else page)
    except Exception as e:
        return boards.failed(e)


def _description(job):
    page = boards.get(job["url"]).text
    field = re.search(r'name="initialHistory"[^>]*value="([^"]*)"', page)[1]
    values = [re.sub(r"\\(.)", r"\1", unquote(v)) for v in html.unescape(field).split("!|!")]
    names = re.search(r"\bdescRequisition:\s*\{[^{}]*?\b_hlid:\s*\[([^\]]*)\]", page)
    start = next((i for i, v in enumerate(values) if v.startswith("rdPager!$!")), None)
    if job.get("date") is None and names and start is not None:
        names = re.findall(r"'([^']*)'", names[1])
        if "reqlistitem.postingdate" in names:
            place = start + names.index("reqlistitem.postingdate")
            if place < len(values):
                posted = _date([re.sub(r",? \d{1,2}:\d{2}.*$", "", values[place])])
                if posted:
                    job["date"] = days_since(posted)
    return boards.plain(" ".join(v[3:] for v in values if v.startswith("!*!")))


def _settle_countries(jobs):
    """Sections often say only "Aurora": such a city belongs to the country of the company's other jobs."""
    companies = collections.defaultdict(list)
    for job in jobs:
        companies[job["company"]] += [p for p in job.get("locations") or [] if p.get("city") and not p.get("country")]
    for found in companies.values():
        countries = collections.Counter(c for c in (resolve(p["city"])[0] for p in found) if c)
        if not countries:
            continue
        home, n = countries.most_common(1)[0]
        if n <= sum(countries.values()) / 2:
            continue
        cities = places()[0]
        for place in found:
            parts = [p.strip() for p in place["city"].split(",")]
            city = next((p for p in parts if home in cities.get(normalize(p), {})), None)
            if city and (len(parts) == 1 or resolve(place["city"])[0] is None):
                place.update(country=home, city=city)


def add_descriptions(jobs, deadline):
    _settle_countries(jobs)
    boards.add_descriptions(jobs, deadline, _description, NAME, workers=8)
