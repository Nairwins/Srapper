"""ApplicantPro, and isolved Hire which is the same platform on another domain (isolvedscrap.py)."""
import json
import re
from datetime import datetime

from . import boards

NAME = "APPLICANTPRO"
TENANTS_FILE = "data/applicantpro.json"
TIME_LIMIT = 3 * 60 * 60  # listing and descriptions together
DOMAIN_ID = re.compile(r"\bdomainId\s*:\s*(\d+)")
DETAILS = {}  # job url -> where its description is


def load_tenants(path, domain="applicantpro.com"):
    tenants = boards.load_named(path)
    for tenant in tenants:
        tenant["host"] = f"{tenant['token']}.{domain}"
    return tenants


def _date(text):
    for form in ("%b %d, %Y", "%d-%b-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime((text or "").strip(), form).isoformat()
        except ValueError:
            pass


def _query(url, **filters):
    data = boards.get(url, getParams=json.dumps(filters, separators=(",", ":"))).json()["data"]
    return data["jobs"], data["jobCount"]


def _options(filters, name):
    return [o["id"] for o in filters.get(name) or [] if o.get("id") not in (None, "")]


def _rows(url):
    """Every job of a board. One answer holds 300 at most: a longer board is read by state,
    a state with more by city, and jobs without a state from the differently sorted lists."""
    rows, total = _query(url)
    found = {j["id"]: j for j in rows}
    if len(found) >= total:
        return found, total
    filters = boards.get(f"{url}/search-filters/all", domainId=url.rsplit("/", 1)[1], showLocation=1).json()
    if not isinstance(filters, dict):  # keep what we have, the total shows the gap
        return found, total
    asks = []
    for state in _options(filters, "stateId"):
        rows, count = _query(url, stateId=state)
        found.update((j["id"], j) for j in rows)
        if len(rows) < count:
            asks += [{"stateId": state, "city": city} for city in _options(filters, "city")]
    for ask in asks + [{"sort": order} for order in _options(filters, "sort")]:
        if len(found) >= total:
            break
        found.update((j["id"], j) for j in _query(url, **ask)[0])
    return found, total


def fetch_jobs(tenant_info, offset=0):
    host = tenant_info["host"]
    try:
        page = boards.get(f"https://{host}/jobs/")
        if "notset.php" in page.url:
            raise boards.Gone("no board at this address")
        domain = DOMAIN_ID.search(page.text)
        if not domain:
            raise RuntimeError("no job list on the page")
        url = f"https://{host}/core/jobs/{domain.group(1)}"
        rows, total = _rows(url)
        jobs = []
        for j in rows.values():
            link = j.get("jobUrl") or f"https://{host}/jobs/{j['id']}"  # a group's board links to its members' sites
            DETAILS[link] = f"{url}/{j['id']}/job-details"
            job = boards.make_job(tenant_info["label"], boards.plain(j["title"]), link,
                                  _date(j.get("startDateRef")), boards.plain(j.get("jobLocation")),
                                  j.get("workplaceType"))
            place = {"country": j.get("iso3"), "city": boards.plain(j.get("city")), "state": j.get("abbreviation")}
            if any(place.values()):
                job["locations"] = [{k: v for k, v in place.items() if v}]
            jobs.append(job)
        return boards.result(jobs, total)
    except Exception as e:
        return boards.failed_strict(e)


def _description(job):
    data = boards.get(DETAILS[job["url"]]).json()["data"]
    return boards.plain(data.get("advertisingDescriptionHtml") or data.get("description")
                        or data.get("advertisingDescription"))


def add_descriptions(jobs, deadline, name=NAME):
    boards.add_descriptions(jobs, deadline, _description, name)
