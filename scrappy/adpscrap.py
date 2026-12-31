"""ADP Workforce Now career centers. The list has no description: one request per job."""
from urllib.parse import parse_qs, urlparse

from . import boards, net

NAME = "ADP"
TENANTS_FILE = "data/adp.json"  # "cid|ccId|Company"
load_tenants = boards.load_ids
net.RATE["adp.com"] = 3  # at 8 a second it starts to answer 500
WORKERS = 6
TIME_LIMIT = 4.5 * 60 * 60  # listing and descriptions together
SITE = "https://workforcenow.adp.com/mascsr/default"
API = SITE + "/careercenter/public/events/staffing/v1/job-requisitions"
PAGE = 100


def _place(location):
    address = location.get("address") or {}
    text = " ".join(((location.get("nameCode") or {}).get("shortName") or "").split())
    parts = [p.strip() for p in text.split(",")]
    country = (address.get("countryCode") or {}).get("codeValue")
    if not country and len(parts) > 2 and len(parts[-1]) == 2:  # "Fenton, MO, US"
        country = parts[-1].upper()
    city = address.get("cityName")
    if country:
        return {"country": country, "city": city} if city else {"country": country}
    if city:
        state = (address.get("countrySubdivisionLevel1") or {}).get("codeValue")
        return {"city": city, "state": state} if state else {"city": text or city}
    return {"city": text} if text else {}


def _external_id(row):
    for field in (row.get("customFieldGroup") or {}).get("stringFields") or []:
        if (field.get("nameCode") or {}).get("codeValue") == "ExternalJobID":
            return field.get("stringValue")


def fetch_jobs(tenant_info, offset=0):
    """$skip counts from 1 (0 is the same as 1), and a page is 20 jobs whatever $top says."""
    cid, center = tenant_info["token"]
    try:
        data = boards.get(API, **{"cid": cid, "ccId": center, "lang": "en_US", "locale": "en_US",
                                  "$skip": offset, "$top": PAGE, "userQuery": ""}).json()
        rows = data["jobRequisitions"]
        jobs = []
        for row in rows:
            title = (row.get("requisitionTitle") or "").strip()
            if not title:
                continue
            places = [p for p in map(_place, row.get("requisitionLocations") or []) if p]
            job = boards.make_job(
                tenant_info["label"], title,
                f"{SITE}/mdf/recruitment/recruitment.html?cid={cid}&ccId={center}"
                f"&jobId={_external_id(row) or row['itemID']}&lang=en_US",
                row.get("postDate"), "; ".join(p.get("city") or "" for p in places))
            if places:
                job["locations"] = places
            jobs.append(job)
        total = (data.get("meta") or {}).get("totalNumber") or 0
        offset = max(offset, 1) + len(rows)
        done = not rows or offset > total
        return boards.result(jobs, total, done, None if done else offset)
    except Exception as e:
        return boards.failed(e)


def _description(job):
    query = {k: v[0] for k, v in parse_qs(urlparse(job["url"]).query).items()}
    return boards.get(f"{API}/{query['jobId']}", cid=query["cid"], ccId=query["ccId"],
                      lang="en_US", locale="en_US").json()["requisitionDescription"]


def add_descriptions(jobs, deadline):
    boards.add_descriptions(jobs, deadline, _description, NAME, workers=WORKERS)
