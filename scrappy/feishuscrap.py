import requests

from . import boards, named, net

NAME = "FEISHU"
TENANTS_FILE = "data/feishu.json"  # "subdomain/site;site|Company", or a whole host instead of the subdomain
WORKERS = 6
net.RATE["feishu.cn"] = 4
load_tenants = boards.load_named
SIZE = 100
NO_SITE = -9000003


def _site(base, site):
    """Every posting of one career site, None when there is no such site"""
    headers = {"website-path": site, "portal-channel": "saas-career", "portal-platform": "pc"}
    try:
        answer = net.post(base + "/api/v1/csrf/token", headers=headers, json={"portal_entrance": 1}).json()
    except requests.HTTPError:
        boards.get(base + "/index")  # a 404 here: no such company
        raise
    headers["x-csrf-token"] = (answer.get("data") or {}).get("token") or ""
    rows = []
    while True:
        answer = net.post(base + "/api/v1/search/job/posts", headers=headers, json={
            "keyword": "", "limit": SIZE, "offset": len(rows), "job_category_id_list": [], "tag_id_list": [],
            "location_code_list": [], "subject_id_list": [], "recruitment_id_list": [], "job_function_id_list": [],
            "portal_entrance": 1}).json()
        if answer.get("code") == NO_SITE:
            return None
        if answer.get("code"):
            raise RuntimeError(f"answer {answer['code']}: {answer.get('message')}")
        page = answer["data"].get("job_post_list") or []
        rows += page
        if not page or len(rows) >= answer["data"]["count"]:
            return rows


def _place(city):
    chain = []
    while isinstance(city, dict):
        chain.append(city.get("en_name") or city.get("name"))
        city = city.get("parent")
    return (chain[0], None, chain[-1] if len(chain) > 1 else None) if chain else (None, None, None)


def fetch_jobs(tenant_info, offset=0):
    tenant, sites = tenant_info["token"].split("/")
    base = f"https://{tenant}" if "." in tenant else f"https://{tenant}.jobs.feishu.cn"  # Xiaomi has its own address
    try:
        jobs, found = {}, False
        for site in sites.split(";"):
            rows = _site(base, site)
            found = found or rows is not None
            for j in rows or []:  # a posting can be on several sites
                if j["id"] in jobs:
                    continue
                job = boards.make_job(tenant_info["label"], j["title"].strip(), f"{base}/{site}/position/{j['id']}/detail",
                                      j.get("publish_time"), text=f"{j.get('description') or ''} {j.get('requirement') or ''}")
                named.set_places(job, [_place(c) for c in j.get("city_list") or [j.get("city_info")]])
                jobs[j["id"]] = job
        if not found:
            raise boards.Gone("no such career site")
        return boards.result(list(jobs.values()), len(jobs))
    except Exception as e:
        return named.failed(e, offset)
