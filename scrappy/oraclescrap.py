"""Oracle Recruiting Cloud: "host|site|company"."""
import re

from . import boards, sites

NAME = "ORACLE"
TENANTS_FILE = "data/oracle.json"
load_tenants = sites.load
TIME_LIMIT = 4 * 60 * 60  # listing and descriptions together
API = "/hcmRestApi/resources/latest/recruitingCEJobRequisition"
WINDOW = 10_000  # nothing is listed past this row
# A bigger site is read in two halves: posted in the last 30 days, then the older jobs.
HALVES = {1: ",selectedPostingDatesFacet=30", 2: ",selectedPostingDatesFacet=31"}
WORKPLACE = {"ORA_HYBRID": "hybrid", "ORA_REMOTE": "remote", "ORA_FULL_TIME_REMOTE": "remote",
             "ORA_ON_SITE": "onsite", "ORA_ONSITE": "onsite"}


def _place(name, country):
    parts = [p.strip() for p in (name or "").split(",") if p.strip()]
    if not country:
        return {"city": ", ".join(parts)} if parts else None
    return {"country": country, "city": parts[0]} if len(parts) > 1 else {"country": country}


def fetch_jobs(tenant_info, offset=0):
    host, site = tenant_info["wd"], tenant_info["site"]
    half, start = divmod(offset, WINDOW)
    try:
        if not offset:
            sites.check_robots(f"https://{host}{API}s")
        data = sites.read_json(boards.get(
            f"https://{host}{API}s", onlyData="true", expand="requisitionList.secondaryLocations",
            finder=f"findReqs;siteNumber={site},limit={min(200, WINDOW - start)},offset={start},"
                   f"sortBy=POSTING_DATES_DESC{HALVES.get(half, '')}"))["items"][0]
        total = data.get("TotalJobsCount") or 0
        if total > WINDOW and not half:
            return fetch_jobs(tenant_info, WINDOW)
        rows = data.get("requisitionList") or []
        jobs = []
        for j in rows:
            if not j.get("Title") or not sites.mine(tenant_info, host, str(j["Id"])):
                continue
            job = boards.make_job(
                tenant_info["label"], j["Title"].strip(),
                f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{j['Id']}",
                j.get("PostedDate"), j.get("PrimaryLocation") or "", WORKPLACE.get(j.get("WorkplaceTypeCode")),
                boards.plain(" ".join(j.get(k) or "" for k in (
                    "ShortDescriptionStr", "ExternalResponsibilitiesStr", "ExternalQualificationsStr"))))
            places = [_place(j.get("PrimaryLocation"), j.get("PrimaryLocationCountry"))]
            places += [_place(p.get("Name"), p.get("CountryCode")) for p in j.get("secondaryLocations") or []]
            places = [p for i, p in enumerate(places) if p and p not in places[:i]]
            if places:
                job["locations"] = places
            jobs.append(job)
        after = start + len(rows)
        if rows and after < min(total, WINDOW):
            return boards.result(jobs, total, False, half * WINDOW + after)
        if half == 1:
            return boards.result(jobs, total, False, 2 * WINDOW)
        return boards.result(jobs, total)
    except Exception as e:
        return boards.failed(e)


def _description(job):
    host, site, posting = re.match(r"https://([^/]+)/.*/sites/([^/]+)/job/(.+)", job["url"]).groups()
    item = boards.get(f"https://{host}{API}Details", onlyData="true", expand="all",
                      finder=f'ById;Id="{posting}",siteNumber={site}').json()["items"][0]
    return boards.plain(" ".join(item.get(k) or "" for k in (
        "ExternalDescriptionStr", "ExternalResponsibilitiesStr", "ExternalQualificationsStr")))


def add_descriptions(jobs, deadline):
    boards.add_descriptions(jobs, deadline, _description, NAME, workers=30)
