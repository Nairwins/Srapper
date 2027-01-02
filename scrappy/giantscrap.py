"""Companies whose own career site answers in JSON (or XML): one small function each.

Each function takes an offset and returns (jobs, total, next offset or None).
data/giants.json lists the ones to run.
"""
import html
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from xml.etree import ElementTree

from . import boards, net
from .sitesscrap import _day as day, allowed, sitemap

NAME = "GIANTS"
TENANTS_FILE = "data/giants.json"
WORKERS = 20
net.RATE.update({"walmart.com": 4, "theheinekencompany.com": 1 / 5, "atlassian.com": 1, "asml.com": 3})  # Heineken: its Crawl-delay


def load_tenants(path):
    boards.extract_keywords("")  # read skills.db once, not once per thread
    return boards.load_slugs(path)


def _job(company, title, url, posted, places=(), stated=None, text=""):
    """places: ready {"country", "city"} entries, or raw text."""
    raw = [p for p in places if isinstance(p, str) and p]
    job = boards.make_job(company, title.strip(), url, posted, raw[0] if raw else "", stated, text)
    found = [p for p in places if isinstance(p, dict)] + (boards.extract_locations(raw) if raw else [])
    if found:
        job["locations"] = [p for i, p in enumerate(found) if p not in found[:i]]
    return job


def _next(offset, rows, total):
    offset += len(rows)
    return offset if rows and offset < (total or 0) else None


def _china(name):
    """A Chinese city name; places abroad carry no 市, 省 or 区."""
    if re.search("香港|澳门|台北|台湾", name):
        return {"country": "HK" if "香港" in name else "MO" if "澳门" in name else "TW", "city": name}
    return {"country": "CN", "city": name} if re.search("[市省区县]$", name) else name


# ------------------------------------------------------------
# one function per company
# ------------------------------------------------------------

def _throne(company, api, path, page):
    def fetch(offset):
        data = net.post(api, headers={"website-path": path, "accept-language": "en-US"}, timeout=90, json={
            "limit": 1000, "offset": offset, "keyword": "", "category_id_list": [], "subject_id_list": [],
            "location_code_list": [], "job_function_id_list": []}).json()["data"]
        jobs = []
        for j in data["job_post_list"]:
            names, place = [], j.get("city_info")
            while place:
                names.append(place.get("en_name") or place.get("name"))
                place = place.get("parent")
            jobs.append(_job(company, j["title"], page + str(j["id"]), j.get("publish_time"),
                             [boards.join(*names)], None, f"{j.get('description')} {j.get('requirement')}"))
        return jobs, data["count"], _next(offset, jobs, data["count"])
    return fetch


def _shopify(offset):
    page = boards.get("https://www.shopify.com/careers").text
    data = json.loads(re.search(r'<script[^>]*id="rmx-data"[^>]*>(.*?)</script>', page, re.S).group(1))
    roles = next(i["props"]["roles"] for i in data["h"].values() if (i.get("props") or {}).get("roles"))
    jobs = [_job("Shopify", r["title"], "https://www.shopify.com" + r["href"], None, r.get("locations") or [],
                 "remote" if all(p.startswith("Remote") for p in r.get("locations") or ["-"]) else None) for r in roles]
    return jobs, len(jobs), None


def _bending_spoons(offset):
    page = boards.get("https://jobs.bendingspoons.com/").text
    data = json.loads(re.search(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S).group(1))
    jobs = []
    for j in data["props"]["pageProps"]["list"]:
        if j.get("isEvent") or j.get("status", "active") != "active":
            continue
        places = [{"country": o["country"]["isoCode"], "city": o["title"].split(" (")[0]}
                  for o in j.get("officeLocations") or [] if (o.get("country") or {}).get("isoCode")]
        remote = j.get("availableAsRemoteInDefaultCountries") or j.get("additionalRemoteWorkCountries")
        text = json.dumps([j.get(k) for k in ("highLevelDescription", "responsibilities", "requirements")],
                          ensure_ascii=False)
        jobs.append(_job("Bending Spoons", j["jobTitle"], f"https://jobs.bendingspoons.com/positions/{j['id']}",
                         None, places, "remote" if remote else None, boards.plain(text)))
    return jobs, len(jobs), None


def _uber(offset):
    page = offset // 100 + 1
    data = boards.get("https://jobs.uber.com/api/jobs/search/", page=page, pagesize=100).json()
    jobs = []
    for j in data["jobs"]:
        places = []
        for p in j.get("Locations") or []:
            code = p.get("CountryCode") or ""
            places.append({k: v for k, v in (("country", code.upper()), ("city", p.get("City"))) if v}
                          if len(code) == 2 else boards.join(p.get("City"), p.get("Region"), p.get("Country")))
        link = next((u["Url"] for u in j.get("Urls") or [] if u.get("IsDefault")), f"/en/jobs/{j['Id']}/")
        jobs.append(_job("Uber", j["Title"], "https://jobs.uber.com" + link if link[0] == "/" else link,
                         day(j.get("DisplayDate")), places, "remote" if j.get("Remote") is True else None,
                         boards.plain(j.get("Description"))))
    return jobs, data["totalJobs"], offset + 100 if page < data["totalPages"] and jobs else None


def _mercor(offset):
    rows = boards.get("https://aws.api.mercor.com/work/listings-explore-page").json()["listings"]
    jobs = []
    for j in rows:
        slug = re.sub(r"[-\s]+", "-", re.sub(r"[^\w\s-]", "", j["title"].lower())).strip("-")
        mode = (j.get("workArrangement") or "").lower()
        jobs.append(_job((j.get("companyName") or "").strip() or "Mercor", j["title"],
                         f"https://work.mercor.com/jobs/{j['listingId']}/{slug}", day(j.get("postedAt")),
                         [j.get("location") or ""], mode if mode in ("remote", "hybrid") else None,
                         j.get("description") or ""))
    return jobs, len(jobs), None


def _jd(offset):
    rows = net.post("https://zhaopin.jd.com/web/job/job_list", params={
        "pageIndex": offset // 100 + 1, "pageSize": 100, "workCityJson": "[]", "jobTypeJson": "[]",
        "jobSearch": "", "depTypeJson": "[]"}).json()
    # a job has no page of its own: its number is only a fragment on the list page
    jobs = [_job("JD.com", j["positionNameOpen"] or j["positionName"],
                 f"https://zhaopin.jd.com/web/job/job_info_list/3#requirement-{j['requirementId']}",
                 j.get("publishTime"), [{"country": "CN", "city": j["workCity"]}] if j.get("workCity") else [],
                 None, f"{j.get('workContent')} {j.get('qualification')}") for j in rows]
    return jobs, None, offset + 100 if len(rows) == 100 else None


def _netease(offset):
    data = net.post("https://hr.163.com/api/hr163/position/queryPage",
                    json={"currentPage": offset // 100 + 1, "pageSize": 100}).json()["data"]
    jobs = [_job("NetEase", j["name"], f"https://hr.163.com/job-detail.html?id={j['id']}&lang=zh", j.get("updateTime"),
                 [_china(p) for p in j.get("workPlaceNameList") or []], None,
                 f"{j.get('description')} {j.get('requirement')}") for j in data["list"]]
    return jobs, data["total"], _next(offset, jobs, data["total"])


def _meituan(offset):
    data = net.post("https://zhaopin.meituan.com/api/official/job/getJobList", json={
        "page": {"pageNo": offset // 100 + 1, "pageSize": 100}, "jobShareType": "1", "keywords": "", "cityList": [],
        "department": [], "jfJgList": [], "jobType": [{"code": "3", "subCode": []}], "typeCode": [],
        "specialCode": []}).json()["data"]
    jobs = [_job("Meituan", j["name"], f"https://zhaopin.meituan.com/web/position/detail?jobUnionId={j['jobUnionId']}",
                 j.get("refreshTime"), [_china(p["name"]) for p in j.get("cityList") or []], None,
                 f"{j.get('jobDuty')} {j.get('jobRequirement')}") for j in data["list"]]
    return jobs, data["page"]["totalCount"], _next(offset, jobs, data["page"]["totalCount"])


def _yandex(offset):
    link, jobs = "https://yandex.ru/jobs/api/publications?page_size=100", []
    while link:
        data = boards.get(link).json()
        for j in data["results"]:
            vacancy = j.get("vacancy") or {}
            modes = {m["slug"] for m in vacancy.get("work_modes") or []}
            jobs.append(_job("Yandex", j["title"], f"https://yandex.ru/jobs/vacancies/{j['publication_slug_url']}",
                             day(j.get("modified")),
                             [c["slug"].replace("-", " ").title() for c in vacancy.get("cities") or []],
                             "hybrid" if "mixed" in modes else None,
                             " ".join([j.get("short_summary") or ""] + [s["name"] for s in vacancy.get("skills") or []])))
        link = data.get("next")
        if link:
            link = "https://yandex.ru" + link if link[0] == "/" else link
    return jobs, len(jobs), None


def _naver(offset):
    data = json.loads(boards.get("https://recruit.navercorp.com/rcrt/loadJobList.do", firstIndex=offset).text)
    rows = data.get("list") or []
    jobs = [_job(j.get("sysCompanyCdNm") or "NAVER", j["annoSubject"], j["jobDetailLink"],
                 j["staYmdTime"][:10].replace(".", "-"), [{"country": "KR"}]) for j in rows]
    return jobs, data.get("totalSize"), offset + len(rows) if len(rows) == 10 else None


def _united_nations(offset):
    empty = {k: [] for k in ("aoe", "aoi", "el", "ct", "ds", "jn", "jf", "jc", "jle", "dept", "span")}
    data = net.post("https://careers.un.org/api/public/opening/jo/list/filteredV2/en", json={
        "filterConfig": {"keyword": "", **empty},
        "pagination": {"page": offset // 100, "itemPerPage": 100, "sortBy": "startDate", "sortDirection": -1}}).json()["data"]
    jobs = [_job("United Nations", j["postingTitle"], f"https://careers.un.org/jobSearchDescription/{j['jobId']}?language=en",
                 day(j.get("startDate")), [p.get("description") or "" for p in j.get("dutyStation") or []], None,
                 boards.plain(j.get("jobDescription"))) for j in data["list"]]
    return jobs, data.get("count"), _next(offset, jobs, data.get("count"))


def _nhs(offset):
    """England's and Wales' public health jobs, ten to a page: the employer is the company."""
    def read(page):
        root = ElementTree.fromstring(boards.get("https://www.jobs.nhs.uk/api/v1/search_xml", page=page).content)
        return root.findall("vacancyDetails"), root.findtext("totalResults")
    with ThreadPoolExecutor(5) as pool:
        pages = list(pool.map(read, range(offset // 10 + 1, offset // 10 + 21)))
    jobs = []
    for j in (row for rows, _ in pages for row in rows):
        places = [{"country": "GB", "city": p.text.rsplit(",", 1)[0].strip()} for p in j.iter("location") if p.text]
        jobs.append(_job(j.findtext("employer") or "NHS", j.findtext("title"), j.findtext("url"),
                         day(j.findtext("postDate")), places, None, j.findtext("description") or ""))
    return jobs, int(pages[0][1] or 0) or None, offset + 200 if len(pages[-1][0]) == 10 else None


def _ibm(offset):
    data = net.post("https://www-api.ibm.com/search/api/v2", json={
        "appId": "careers", "scopes": ["careers2"], "query": {"bool": {"must": []}}, "size": 100, "from": offset,
        "sort": [{"dcdate": "desc"}, {"_score": "desc"}], "lang": "zz", "localeSelector": {}, "sm": {"query": "", "lang": "zz"},
        "_source": ["title", "url", "description", "field_keyword_08", "field_keyword_17", "field_keyword_19", "dcdate"]}).json()["hits"]
    jobs = []
    for j in (h["_source"] for h in data["hits"]):
        mode = (j.get("field_keyword_17") or "").lower()
        place = j.get("field_keyword_19") or ""
        jobs.append(_job("IBM", j["title"], j["url"], day(j.get("dcdate")), ["" if place.lower().startswith("multiple") else place],
                         mode if mode in ("remote", "hybrid") else None, f"{j.get('field_keyword_08')} {j.get('description')}"))
    total = data["total"]["value"]
    return jobs, total, _next(offset, jobs, min(total, 10_000))  # the search shows 10,000 at most


def _tencent(offset):
    data = boards.get("https://careers.tencent.com/tencentcareer/api/post/Query", pageIndex=offset // 100 + 1, pageSize=100,
                      language="en-us", area="us", keyword="").json()["Data"]
    jobs = []
    for j in data["Posts"] or []:
        posted = re.sub(r"\D+", "-", j.get("LastUpdateTime") or "").strip("-")
        if not re.match(r"\d{4}-", posted):
            found = re.match(r"([A-Z][a-z]{2})[a-z]* (\d{1,2}),? ?(\d{4})", j.get("LastUpdateTime") or "")
            posted = f"{found[3]}-{'JanFebMarAprMayJunJulAugSepOctNovDec'.index(found[1]) // 3 + 1}-{found[2]}" if found else None
        jobs.append(_job("Tencent", j["RecruitPostName"], f"https://careers.tencent.com/en-us/jobdesc.html?postId={j['PostId']}",
                         day(posted), [boards.join(j.get("LocationName"), j.get("CountryName"))], None,
                         f"{j.get('CategoryName')} {j.get('Responsibility')}"))
    return jobs, data["Count"], _next(offset, jobs, data["Count"])


def _symphony(company, api, org, site):
    """Symphony Talent career sites; the page names the company's number."""
    google = "google" in api

    def fetch(offset):
        data = boards.get(api + ("api/job/search" if google else "api/job"), **(
            {"pageSize": 100, "offset": offset, "companyName": org, "orderBy": "posting_publish_time desc"} if google
            else {"Organization": org, "Limit": 100, "offset": offset + 1, "SortField": "open_date", "sortOrder": "descending"})).json()
        rows = [r["job"] for r in data.get("searchResults") or []] if google else data.get("queryResult") or []
        total = data.get("totalHits")
        jobs = []
        for j in rows:
            code = j.get("primary_country") or ""
            place = ({"country": code.upper(), **({"city": j["primary_city"]} if j.get("primary_city") else {})} if len(code) == 2
                     else boards.join(j.get("primary_city"), j.get("primary_state"), code))
            link = j.get("seo_url") or j.get("url") or ""
            if not link.startswith("http") or "myworkdayjobs" in link:
                slug = re.sub(r"[^a-z0-9]+", "-", j["title"].lower()).strip("-")
                link = f"{site}/job/{j['id']}/{slug}/"
            jobs.append(_job(company, j["title"], link, day(j.get("open_date")), [place], None,
                             boards.plain(html.unescape(j.get("description") or ""))))
        return jobs, total, _next(offset, jobs, total)
    return fetch


_listed = {}


def _pages(name, maps, pattern, read, size=100):
    """Job pages named by a sitemap, read by read(page text, url) -> job or None."""
    def one(url):
        try:
            return read(net.get(url, tries=2).text, url)
        except Exception:
            return None

    def fetch(offset):
        if name not in _listed:
            urls = {}
            for url in sitemap(maps):
                found = re.search(pattern, url)
                if found and allowed(url):
                    urls.setdefault(found[1], url)
            _listed[name] = list(urls.values())
        urls = _listed[name]
        with ThreadPoolExecutor(8) as pool:
            jobs = [j for j in pool.map(one, urls[offset:offset + size]) if j]
        if urls and not jobs and not offset:
            raise RuntimeError("no job on the job pages")
        return jobs, len(urls), offset + size if offset + size < len(urls) else None
    return fetch


def _walmart_page(page, url):
    found = re.search(r'<script[^>]*id="?__NEXT_DATA__"?[^>]*>(.*?)</script>', page, re.S)
    props = json.loads(found[1])["props"]["pageProps"]
    d = props["jobDetails"]
    title = re.search(r"<title[^>]*>(.*?)</title>", page, re.S)
    title = boards.plain(d.get("jobTitle") or d.get("title") or title[1].rpartition(" - ")[0])
    place = re.search(r'<p class="text-sm font-bold text-center">([^<]*)</p>', page)
    place = boards.plain(place[1]) if place else ""
    city = re.fullmatch(r"(.+), [A-Z]{2}", place)
    return _job(d.get("brand") or "Walmart", title, url, day(d.get("postedDate") or d.get("jobPostingStartDate") or d.get("postingDate")),
                [{"country": "US", "city": city[1]} if city else place], None, boards.plain(html.unescape(json.dumps(d, ensure_ascii=False)))) if title else None


def _asml_page(page, url):
    found = re.search(r'id="jobAnalyticsData"([^>]*)>', page)
    facts = {k: html.unescape(v) for k, v in re.findall(r'data-job-([a-z]+)="([^"]*)"', found[1])}
    text = boards.plain(page[found.end():found.end() + 40_000])
    return _job("ASML", facts["title"], url, day(facts.get("date")), [facts.get("location") or ""], None, text)


def _heineken(offset):
    site = "https://careers.theheinekencompany.com"
    page = boards.get(f"{site}/job-listing", page=f"0,0,{offset}").text
    links = list(dict.fromkeys(re.findall(r'href="(/job/[^"]+)"', page)))

    def read(link):
        text = boards.get(site + link).text
        found = re.search(r'"@type": "JobPosting",\s*"title": "((?:[^"\\]|\\.)*)"', text)
        posted = re.search(r'meta_date_publishdate_idx" content="([^"]*)"', text)
        title = json.loads(f'"{found[1]}"') if found else ""
        body = boards.plain(text.partition("<h1")[2][:30_000])
        country = link.split("/")[3].replace("-", " ").title()
        return _job("HEINEKEN", html.unescape(title), site + link, day(posted[1]) if posted else None, [country], None, body) if title else None
    jobs = [j for j in map(read, links) if j]
    more = f"page=0%2C0%2C{offset + 1}" in page
    return jobs, None, offset + 1 if more and links else None


def _lvmh(offset):
    """Every LVMH house but Sephora, which has its own site. One question shows 1,000 jobs at most: asked by country."""
    def ask(**params):
        return net.post("https://www.lvmh.com/api/search", json={"queries": [{"indexName": "PRD-en-us", "params": {
            "query": "", "filters": "category:job", **params}}]}).json()["results"][0]
    countries = sorted(ask(hitsPerPage=0, facets=["countryRegionFilter"], maxValuesPerFacet=300)["facets"]["countryRegionFilter"])
    country, jobs, page = countries[offset], [], 0
    while True:
        data = ask(hitsPerPage=100, page=page, facetFilters=[[f"countryRegionFilter:{country}"]])
        for j in data["hits"]:
            if j.get("maison") == "Sephora":
                continue
            text = " ".join(str(j.get(k) or "") for k in ("function", "description", "jobResponsabilities", "profile"))
            posted = datetime.fromtimestamp(j["publicationTimestamp"], timezone.utc).date().isoformat() if j.get("publicationTimestamp") else None
            jobs.append(_job(f"{j.get('maison') or ''} (LVMH)".strip(), j["name"],
                             f"https://www.lvmh.com/en/join-us/our-job-offers/{j['objectID']}", posted,
                             [boards.join(j.get("city"), j.get("countryRegion"))],
                             "hybrid" if "ybrid" in str(j.get("workingMode")) else None, boards.plain(html.unescape(text))))
        page += 1
        if page >= data["nbPages"]:
            return jobs, None, offset + 1 if offset + 1 < len(countries) else None


def _atlassian(offset):
    page = boards.get("https://www.atlassian.com/company/careers/all-jobs").text
    jobs = {}
    for number, title, place in re.findall(
            r'<a href="/company/careers/details/(\d+)"[^>]*>(.*?)</a></td><td[^>]*>(.*?)</td>', page, re.S):
        place = boards.plain(place)
        jobs[number] = _job("Atlassian", boards.plain(title), f"https://www.atlassian.com/company/careers/details/{number}", None,
                            [re.sub(r"(?i)\s*(or|and|/)?\s*remote.*", "", place)], "remote" if "remote" in place.lower() else None)
    return list(jobs.values()), len(jobs), None


COMPANIES = {
    "IBM": ("https://www-api.ibm.com/search/api/v2", _ibm),
    "Tencent": ("https://careers.tencent.com/tencentcareer/api/post/Query", _tencent),
    "Stellantis": ("https://careers.stellantis.com/job-search-results/", _symphony(
        "Stellantis", "https://jobsapi-google.m-cloud.io/", "companies/16115603-6c1b-4c45-b544-238a4e6c51b3", "https://careers.stellantis.com")),
    "DXC Technology": ("https://careers.dxc.com/job-search-results/", _symphony(
        "DXC Technology", "https://jobsapi-internal.m-cloud.io/", "2492", "https://careers.dxc.com")),
    "Walmart": ("https://careers.walmart.com/us/en/jobs/", _pages(
        "Walmart", "https://careers.walmart.com/sitemap.xml", r"/us/en/jobs/([\w-]+)$", _walmart_page)),
    "ASML": ("https://www.asml.com/en/careers/find-your-job/", _pages(
        "ASML", "https://www.asml.com/en/job_posting-sitemap.xml", r"-(j\d+)$", _asml_page)),
    "HEINEKEN": ("https://careers.theheinekencompany.com/job-listing", _heineken),
    "LVMH": ("https://www.lvmh.com/api/search", _lvmh),
    "Atlassian": ("https://www.atlassian.com/company/careers/all-jobs", _atlassian),
    "TikTok": ("https://api.lifeattiktok.com/api/", _throne("TikTok", "https://api.lifeattiktok.com/api/v1/public/supplier/search/job/posts", "tiktok", "https://lifeattiktok.com/search/")),
    "ByteDance": ("https://jobs.bytedance.com/api/", _throne("ByteDance", "https://jobs.bytedance.com/api/v1/public/supplier/search/job/posts", "en", "https://joinbytedance.com/search/")),
    "Shopify": ("https://www.shopify.com/careers", _shopify),
    "Bending Spoons": ("https://jobs.bendingspoons.com/", _bending_spoons),
    "Uber": ("https://jobs.uber.com/api/jobs/search/", _uber),
    "Mercor": ("https://aws.api.mercor.com/work/", _mercor),
    "JD.com": ("https://zhaopin.jd.com/web/job/", _jd),
    "NetEase": ("https://hr.163.com/api/", _netease),
    "Meituan": ("https://zhaopin.meituan.com/api/", _meituan),
    "Yandex": ("https://yandex.ru/jobs/api/publications", _yandex),
    "NAVER": ("https://recruit.navercorp.com/rcrt/loadJobList.do", _naver),
    "United Nations": ("https://careers.un.org/api/", _united_nations),
    "NHS": ("https://www.jobs.nhs.uk/api/v1/search_xml", _nhs),
}


def fetch_jobs(tenant_info, offset=0):
    try:
        site, fetch = COMPANIES[tenant_info["token"]]
        if not allowed(site):
            raise net.Blocked("robots.txt forbids it")
        jobs, total, following = fetch(offset)
        return boards.result(jobs, total, following is None, following)
    except Exception as e:
        return {**boards.failed(e), "error_type": "other"}  # a site that changed is not a company that closed
