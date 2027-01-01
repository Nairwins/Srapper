import html
import re
from datetime import date
from urllib.parse import urlsplit

from . import boards, named, net

NAME = "PANDAPE"
TENANTS_FILE = "data/pandape.json"  # "subdomain|Company"
TIME_LIMIT = 4 * 60 * 60
WORKERS = 4
net.RATE["infojobs.com.br"] = 2  # answers 403 for a while when asked faster
load_tenants = boards.load_named
_moved = {}  # subdomain -> the address it redirects to
MONTHS = "jan fev mar abr mai jun jul ago set out nov dez".split()
MODES = {"remoto": "remote", "home office": "remote", "híbrido": "hybrid", "presencial": "onsite"}


def _date(text):
    """'19 nov' is the last 19 November"""
    found = re.match(r"(\d{1,2})\s+(\w{3})", text)
    if not found or found[2].lower() not in MONTHS:
        return None
    today, month, day = date.today(), MONTHS.index(found[2].lower()) + 1, int(found[1])
    year = today.year - ((month, day) > (today.month, today.day))
    return f"{year}-{month:02}-{day:02}"


def _cards(page, site, company):
    for card in re.split(r'<a\b[^>]*card-vacancy', page)[1:]:
        link = re.search(r'href="(/Detail/\d+)"', card)
        title = re.search(r"<h3[^>]*>(.*?)</h3>", card, re.S)
        if not link or not title:
            continue
        facts = [boards.plain(f) for f in re.findall(r"</i>\s*</div>(.*?)</div>", card, re.S)]
        place = re.search(r'icon-location-pin[^>]*>\s*</i>\s*</div>(.*?)</div>', card, re.S)
        posted = re.search(r'vacancy-date[^>]*>(.*?)</div>', card, re.S)
        job = boards.make_job(company, boards.plain(title.group(1)), site + link.group(1),
                              _date(boards.plain(posted.group(1))) if posted else None, "",
                              next((MODES[f.lower()] for f in facts if f.lower() in MODES), None))
        city, _, state = boards.plain(place.group(1) if place else "").rpartition(" - ")
        if place:
            named.set_places(job, [(city, state, "BR") if city and len(state) == 2 else (state, None, "BR" if "brasil" in state.lower() else None)])
        yield job


def fetch_jobs(tenant_info, offset=0):
    token, page = tenant_info["token"], offset or 1
    site = _moved.get(token, f"https://{token}.pandape.infojobs.com.br")
    try:
        if page == 1:
            answer = boards.get(site + "/Vacancies")
            text, total = answer.text, None
            _moved[token] = site = "https://" + urlsplit(answer.url).hostname
            if "hdn_PageNumber" not in text:
                raise RuntimeError("not a job list")
            done = not re.search(r'id="hdn_isLast"[^>]*value="false"', text, re.I)
        else:
            data = net.post(site + "/ListVacancies", params={"PageNumber": page, "PageSize": 20}).json()
            text, total, done = data.get("view") or "", data.get("subtotal"), data.get("isLast") is not False
        jobs = list(_cards(text, site, tenant_info["label"]))
        done = done or not jobs
        return boards.result(jobs, total, done, None if done else page + 1)
    except Exception as e:
        return named.failed(e, offset)


def _description(job):
    page = boards.get(job["url"]).text
    data = named.posting(page)
    if data is None:  # some pages keep the text only in their description tag
        return boards.plain(re.search(r'<meta name="description" content="([^"]*)"', page).group(1))
    if data.get("datePosted"):  # the list prints no year
        job["date"] = boards.days_since(data["datePosted"][:19])
    return boards.plain(html.unescape(data.get("description") or ""))


def add_descriptions(jobs, deadline):
    boards.add_descriptions(jobs, deadline, _description, NAME, workers=4)
