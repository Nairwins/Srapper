import xml.etree.ElementTree as ET

from . import boards, named

NAME = "HOMERUN"
TENANTS_FILE = "data/homerun.json"  # "company|Company name"
load_tenants = boards.load_named
ATOM = "{http://www.w3.org/2005/Atom}"


def fetch_jobs(tenant_info, offset=0):
    try:
        root = ET.fromstring(boards.get(f"https://feed.homerun.co/{tenant_info['token']}").content)
        jobs = []
        for entry in root.findall(ATOM + "entry"):
            link = next(l.get("href") for l in entry.findall(ATOM + "link") if l.get("rel", "alternate") == "alternate")
            place = named.text(entry.findtext(f"{ATOM}location/{ATOM}name"))
            place = "" if place.lower() == "other" else place
            jobs.append(boards.make_job(
                tenant_info["label"], named.text(entry.findtext(ATOM + "title")), link.removesuffix("/apply"), entry.findtext(ATOM + "updated"),
                place, text=boards.plain(entry.findtext(ATOM + "description"))))
        return boards.result(jobs, len(jobs))
    except Exception as e:
        return named.failed(e, offset)
