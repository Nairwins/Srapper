from . import boards, named

NAME = "KEKA"
TENANTS_FILE = "data/keka.json"  # "subdomain/portal|Company"
load_tenants = boards.load_named


def fetch_jobs(tenant_info, offset=0):
    tenant, portal = tenant_info["token"].split("/")
    site = f"https://{tenant}.keka.com/careers"
    try:
        answer = boards.get(f"{site}/api/jobs/{portal}/active")
        if "tenantnotfound" in answer.url.lower() or "/content/403" in answer.url:
            raise boards.Gone("careers page closed")
        jobs = []
        for j in answer.json():
            job = boards.make_job(tenant_info["label"], j["title"].strip(),
                                  f"{site}{'' if portal == 'default' else '/' + portal}/jobdetails/{j['id']}",
                                  j.get("publishedOn"), text=boards.plain(j.get("description")))
            named.set_places(job, [(p.get("city") or p.get("name"), None, p.get("countryName") or p.get("countryCode"))
                                   for p in j.get("jobLocations") or []])
            jobs.append(job)
        return boards.result(jobs, len(jobs))
    except Exception as e:
        return named.failed(e, offset)
