import re

from . import boards, named

NAME = "FACTORIAL"
TENANTS_FILE = "data/factorial.json"  # "subdomain|Company"
load_tenants = boards.load_named
REMOTE = re.compile(r"remot[eo]|teletrabajo|t[eé]l[eé]travail|home.?office", re.I)
PLACE = "M16 4.678"  # start of the map pin drawn beside the place


def _job(company, url):
    page = boards.get(url).text
    title = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
    if not title or "styledText" not in page:
        return None  # closed: sent back to the list
    place = next((boards.plain(li) for li in re.findall(r"<li\b.*?</li>", page, re.S) if PLACE in li), "")
    inside = re.search(r"\((.+)\)", place)  # "Hybrid (Palma, Spain)"
    mode = "remote" if REMOTE.match(place) else "hybrid" if re.match(r"h[iíy]br", place, re.I) else None
    job = boards.make_job(company, boards.plain(title.group(1)), url, stated=mode,
                          text=boards.plain(page.split("styledText", 1)[1].split("<section")[0].partition(">")[2]))
    named.set_places(job, [(inside.group(1) if inside else "" if mode else place, None, None)])
    return job


def fetch_jobs(tenant_info, offset=0):
    """The sitemap gives no titles, so each posting page is read."""
    try:
        text = boards.get(f"https://{tenant_info['token']}.factorial.com/sitemap.xml").text
        if "<urlset" not in text:
            raise RuntimeError("no sitemap")
        urls = sorted(set(re.findall(r"<loc>\s*(https://[^<\s]+/job_posting/[^<\s]+-\d+)\s*</loc>", text)))
        jobs = [job for url in urls if (job := _job(tenant_info["label"], url))]
        return boards.result(jobs, len(urls))
    except Exception as e:
        return named.failed(e, offset)
