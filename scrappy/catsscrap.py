"""CATS career portals (catsone.com): the page carries its data as one flat React Router array."""
import json

from . import boards

NAME = "CATS"
TENANTS_FILE = "data/cats.json"  # "tenant|Company"
load_tenants = boards.load_ids
TIME_LIMIT = 60 * 60  # listing and descriptions together
MARK = "streamController.enqueue("


def _page_data(url):
    """{"_1": 2} means flat[1]: flat[2]; a list holds indexes; below zero is nothing; ["D", ms] is a date."""
    page = boards.get(url).text
    start = page.find(MARK)
    if start < 0:
        raise RuntimeError("no portal data on the page")
    flat = json.loads(json.JSONDecoder().raw_decode(page, start + len(MARK))[0].split("\n", 1)[0])
    made = {}

    def at(i):
        if i < 0:
            return None
        if i in made:
            return made[i]
        value = flat[i]
        if isinstance(value, dict):
            made[i] = out = {}
            for key, target in value.items():
                out[flat[int(key[1:])]] = at(target)
            return out
        if isinstance(value, list):
            if value and isinstance(value[0], str):
                return value[1] if value[0] == "D" else None
            made[i] = out = []
            out.extend(at(target) for target in value)
            return out
        return value

    return at(0)["loaderData"]


def fetch_jobs(tenant_info, offset=0):
    tenant, = tenant_info["token"]
    try:
        data = _page_data(f"https://{tenant}.catsone.com/careers/")
        portal = data["portals/cats-careers/portal"]["portal"]
        if portal.get("active") is False:
            raise ValueError("the portal is closed")
        jobs = {}
        for row in data["portals/cats-careers/jobs"]["jobs"]:
            fields = row.get("fields") or {}
            remote = (fields.get("remoteType") or "").lower()
            place = {k: v for k, v in (("country", fields.get("country")), ("state", row.get("state")),
                                       ("city", row.get("city"))) if v}
            job = boards.make_job(
                tenant_info["label"], " ".join(row["positionTitle"].split()),
                f"https://{tenant}.catsone.com/careers/{portal['portalId']}/jobs/{row['jobId']}", row.get("datePosted"),
                place.get("city") or "", "hybrid" if "hybrid" in remote else "remote" if "fully" in remote else None)
            if place:
                job["locations"] = [place]
            jobs[job["url"]] = job
        return boards.result(list(jobs.values()), len(jobs))
    except Exception as e:
        return boards.failed(e)


def _description(job):
    detail = _page_data(job["url"])["portals/cats-careers/job"]["job"]
    for place in job.get("locations") or []:
        if detail.get("countryCode") and not place.get("country"):
            place["country"] = detail["countryCode"]
    return boards.plain(detail.get("descriptionHtml"))


def add_descriptions(jobs, deadline):
    boards.add_descriptions(jobs, deadline, _description, NAME)
