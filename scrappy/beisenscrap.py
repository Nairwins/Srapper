import json
import re

from . import boards, named, net

NAME = "BEISEN"
TENANTS_FILE = "data/beisen.json"  # "subdomain|Company"
WORKERS = 8
SIZE = 500
net.RATE["zhiye.com"] = 4
load_tenants = boards.load_named
_portals = {}


def _portal(site):
    answer = boards.get(site + "/portal/registerSystemInfo")
    page = answer.text
    if "/404" in answer.url:  # older portals have no such page, but they have a home page
        if "/404" in boards.get(site + "/").url:
            raise boards.Gone("no such career site")
        raise RuntimeError("older portal")
    found = re.search(r"var\s+BSGlobal\s*=\s*", page)
    if not found:
        raise RuntimeError("no portal settings on the page")
    config = json.JSONDecoder().raw_decode(page, found.end())[0]
    if config.get("Message") == "企业已暂停招聘":  # recruiting paused
        return None
    if not config.get("PortalId"):
        raise RuntimeError(config.get("Message") or "no portal id")
    return config["PortalId"]


def fetch_jobs(tenant_info, offset=0):
    site = f"https://{tenant_info['token']}.zhiye.com"
    try:
        if not offset:
            _portals[site] = _portal(site)
            if not _portals[site]:
                return boards.result([], 0)
        data = net.post(site + "/api/Jobad/GetJobAdPageList", json={
            "PageIndex": offset, "PageSize": SIZE, "KeyWords": "", "SpecialType": 0, "PortalId": _portals[site],
            "DisplayFields": ["Category", "Description", "LocId", "Org", "Salary"]}).json()
        if str(data.get("Code")) != "200":
            raise RuntimeError(f"answer {data.get('Code')}: {data.get('Message')}")
        rows, jobs = data.get("Data") or [], []
        for j in rows:
            posted = next((d for d in (j.get("PostDate"), j.get("ChangeDate")) if d and not d.startswith("0001")), None)
            job = boards.make_job(tenant_info["label"], j["JobAdName"].strip(),
                                  f"{site}/portal/detail?jobAdId={j['Id']}", posted,
                                  text=boards.plain(f"{j.get('Duty') or ''} {j.get('Require') or ''}"))
            named.set_places(job, [named.chinese_place(p) for p in j.get("LocNames") or []])
            jobs.append(job)
        total = data.get("Count") or len(jobs)
        done = not rows or (offset + 1) * SIZE >= total
        return boards.result(jobs, total, done, None if done else offset + 1)
    except Exception as e:
        return named.failed(e, offset)
