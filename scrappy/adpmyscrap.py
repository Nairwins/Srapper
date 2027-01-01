"""ADP's newer career centers, myjobs.adp.com: large employers. The list holds the descriptions."""
from . import boards, net

NAME = "ADPMYJOBS"
TENANTS_FILE = "data/adpmyjobs.json"  # "site|Company"
load_tenants = boards.load_ids
SITE = "https://myjobs.adp.com"
FIELDS = "reqId,jobTitle,publishedJobTitle,postingDate,jobDescription,requisitionLocations"
PAGE = 100
_orgs = {}


def _place(location):
    address = location.get("address") or location
    found = {"city": address.get("cityName"),
             "state": (address.get("countrySubdivisionLevel1") or {}).get("codeValue"),
             "country": (address.get("country") or {}).get("codeValue") or address.get("countryCode")}
    return {k: v for k, v in found.items() if isinstance(v, str) and v}


def fetch_jobs(tenant_info, offset=0):
    """The reported count stops at 10,000 while the pages go on: a short page is the end."""
    site, = tenant_info["token"]
    try:
        if site not in _orgs:
            _orgs[site] = boards.get(f"{SITE}/public/staffing/v1/career-site/{site}").json()["orgoid"]
        data = net.get(f"{SITE}/public/staffing/v1/job-requisitions", headers={"orgoid": _orgs[site]}, params={
            "careerSiteDomain": site, "$top": PAGE, "$skip": offset, "$select": FIELDS}).json()
        rows = data["jobRequisitions"]
        jobs = []
        for row in rows:
            places = [p for p in map(_place, row.get("requisitionLocations") or []) if p]
            job = boards.make_job(
                tenant_info["label"], (row.get("publishedJobTitle") or row["jobTitle"]).strip(),
                f"{SITE}/{site}/cx/job-details?reqId={row['reqId']}", row.get("postingDate"),
                "; ".join(p.get("city") or "" for p in places), text=boards.plain(row.get("jobDescription")))
            if places:
                job["locations"] = places
            jobs.append(job)
        done = len(rows) < PAGE
        return boards.result(jobs, data.get("count"), done, None if done else offset + len(rows))
    except Exception as e:
        return boards.failed(e)
