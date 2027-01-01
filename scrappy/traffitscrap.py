import json

from . import boards, named

NAME = "TRAFFIT"
TENANTS_FILE = "data/traffit.json"  # "subdomain|Company"
load_tenants = boards.load_named


def fetch_jobs(tenant_info, offset=0):
    try:
        jobs = []
        for j in boards.get(f"https://{tenant_info['token']}.traffit.com/public/job_posts/published").json():
            advert = j.get("advert") or {}
            values = {v.get("field_id"): v.get("value") for v in advert.get("values") or []}
            job = boards.make_job(tenant_info["label"], advert.get("name") or j["name"], j["url"].split("?")[0],
                                  (j.get("valid_start") or "").replace(" ", "T") or None, "", None,
                                  boards.plain(" ".join(str(values.get(k) or "") for k in
                                                        ("description", "responsibilities", "requirements", "benefits"))))
            geo = values.get("geolocation")
            geo = json.loads(geo) if isinstance(geo, str) and geo.startswith("{") else geo
            if isinstance(geo, dict):
                named.set_places(job, [(geo.get("locality"), geo.get("region1"), geo.get("iso") or geo.get("country"))])
            jobs.append(job)
        return boards.result(jobs, len(jobs))
    except Exception as e:
        return named.failed(e, offset)
