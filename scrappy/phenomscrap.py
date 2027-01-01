"""Phenom careers sites: one POST gives 500 jobs, with the skills Phenom read in each description."""
import json
from urllib.parse import quote

from . import boards, net

NAME = "PHENOM"
TENANTS_FILE = "data/phenom.json"  # "host|locale|country in its paths|company"
SIZE = 500
WINDOW = 9500  # a search shows nothing past 10,000: larger boards are read in parts
FIELDS = ("category", "state", "city")


def load_tenants(path):
    with open(path, "r", encoding="utf-8") as f:
        rows = [s.split("|") for s in json.load(f)]
    return [{"key": host, "label": boards.file_name(name), "token": host, "locale": locale, "country": country}
            for host, locale, country, name in rows]


def _search(tenant, chosen, start):
    data = net.post(f"https://{tenant['token']}/widgets", timeout=60, json={
        "lang": tenant["locale"], "country": tenant["country"], "deviceType": "desktop",
        "pageName": "search-results", "ddoKey": "refineSearch", "jobs": True, "counts": True,
        "all_fields": FIELDS, "selected_fields": chosen, "from": start, "size": SIZE,
        "sort": {"order": "desc", "field": "dateCreated"}}).json()["refineSearch"]
    return data.get("data") or {}, data.get("totalHits") or 0


def _parts(data, chosen, total):
    """The searches that together give this one, by the first facet that covers (nearly) all of it."""
    counts = {f.get("field"): f.get("value") or {} for f in data.get("aggregations") or []}
    for field in FIELDS:
        values = counts.get(field) or {}
        if field in chosen or len(values) < 2 or sum(values.values()) < 0.98 * total:
            continue
        groups, size = [[]], 0
        for value, n in values.items():  # small values share a search
            if groups[-1] and size + n > WINDOW:
                groups.append([])
                size = 0
            groups[-1].append(value)
            size += n
        return [{**chosen, field: group} for group in groups]
    return []


def _parse(tenant, j):
    places = j.get("multi_location") or [j.get("cityStateCountry") or j.get("location") or ""]
    places = [p for p in places if isinstance(p, str)] or [""]
    lang = tenant["locale"].split("_")[0]
    text = " ".join(str(j.get(k) or "") for k in ("descriptionTeaser", "ml_skills"))
    job = boards.make_job(
        tenant["label"], j["title"].strip(),
        f"https://{tenant['token']}/{tenant['country']}/{lang}/job/{quote(str(j['jobId']), safe='')}",
        j.get("postedDate") or j.get("dateCreated"),
        places[0], j.get("remote") if j.get("remote") in ("Remote", "Hybrid") else None, text)
    found = boards.extract_locations(places)
    if j.get("country") and len(places) == 1:
        found = [{"country": j["country"], **({"city": j["city"]} if j.get("city") else {})}]
    if found:
        job["locations"] = found
    return job


def fetch_jobs(tenant_info, offset=0):
    """offset = number of the part * 100,000 + position in it; one part unless the board is large"""
    parts = tenant_info.setdefault("parts", [{}])
    try:
        number, start = divmod(offset, 100_000)
        data, total = _search(tenant_info, parts[number], start)
        if not offset:
            tenant_info["total"] = total
        rows = data.get("jobs") or []
        jobs = [_parse(tenant_info, j) for j in rows if j.get("title") and j.get("jobId")]
        smaller = _parts(data, parts[number], total) if total > WINDOW and not start else []
        parts += smaller
        if smaller:
            jobs = []  # its parts give them again
        start += SIZE
        if smaller or not rows or start >= total or start > WINDOW:
            number, start = number + 1, 0
        done = number >= len(parts)
        return boards.result(jobs, tenant_info["total"], done, None if done else number * 100_000 + start)
    except Exception as e:
        return boards.failed(e)
