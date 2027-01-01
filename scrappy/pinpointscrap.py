import re
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

from . import boards

NAME = "PINPOINT"
TENANTS_FILE = "data/pinpoint.json"
load_tenants = boards.load_slugs


def _dates(host):
    """Job id -> publication date, from the site's feed: the postings have none."""
    try:
        root = ElementTree.fromstring(boards.get(f"https://{host}/en/jobs.xml").content)
        return {(item.findtext("guid") or "").rsplit("/", 1)[-1]:
                parsedate_to_datetime(item.findtext("pubDate")).isoformat() for item in root.iter("item")}
    except Exception:
        return {}  # the jobs matter more than their dates


def _place(place):
    # some companies type "1" or a street in these fields
    city, province = ((place.get(k) or "").strip(" ,") for k in ("city", "province"))
    if not re.search(r"[^\W\d]", city):
        return (place.get("name") or "").strip(" ,")
    return boards.join(city, province if re.search(r"[^\W\d]", province) else "")


def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    host = f"{token}.pinpointhq.com"
    try:
        boards.check_robots(host)
        rows = boards.get(f"https://{host}/postings.json").json()["data"]
        dates = _dates(host) if rows else {}
        jobs = []
        for j in rows:
            text = " ".join(j.get(k) or "" for k in
                            ("description", "key_responsibilities", "skills_knowledge_expertise"))
            jobs.append(boards.make_job(
                token, j["title"], j["url"], dates.get(str((j.get("job") or {}).get("id"))),
                _place(j.get("location") or {}), j.get("workplace_type"), text))
        return boards.result(jobs, len(jobs))
    except Exception as e:
        return boards.failed_strict(e)
