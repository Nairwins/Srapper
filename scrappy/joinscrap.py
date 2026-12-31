import json
import re
import time

from . import boards, net

NAME = "JOIN"
TENANTS_FILE = "data/join.json"
TIME_LIMIT = 4 * 60 * 60
load_tenants = boards.load_slugs

DATA = re.compile(r'id="island-page-data"[^>]*>(.*?)</script>', re.S)
# The company page shows five jobs; its own search gives them all, with dates.
SEARCH_URL = "https://join.com/candidate-api/graphql"
QUERY = """query PublicJobsList($input: PublicJobsQueryInput!) { publicJobs(input: $input) {
  items { idParam title createdAt workplaceType city { cityName countryName } }
  pageInfo { pageCount rowCount } } }"""


def _company(token):
    page = boards.get(f"https://join.com/companies/{token}")
    found = DATA.search(page.text)
    if not found:
        raise RuntimeError("unknown page")
    data = json.loads(found.group(1))["pageData"]
    company = data["company"]
    if company["domain"].lower() not in page.url.lower():
        raise RuntimeError(f"the page shows another company, {company['domain']}")
    return company, data["jobs"]["pagination"].get("total")


def _search(company_id, page):
    answer = net.post(SEARCH_URL, headers={"content-language": "en-us"}, json={"query": QUERY, "variables": {"input": {
        "companyId": int(company_id), "paginationPage": {"page": page, "pageSize": 100},
        "sort": [{"name": "title", "direction": "ASC"}, {"name": "id", "direction": "ASC"}]}}}).json()
    if answer.get("errors"):  # too many requests, for one
        raise RuntimeError(f"search: {str(answer['errors'])[:120]}")
    return answer["data"]["publicJobs"]


def fetch_jobs(tenant_info, offset=0):
    page = offset or 1
    try:
        if page == 1:
            company, total = _company(tenant_info["token"])
            if not total:
                return boards.result([], 0)
            tenant_info["company"] = company
        company = tenant_info["company"]
        found = _search(company["id"], page)
        jobs = []
        for item in filter(None, found["items"]):  # closed jobs come as null
            city = item.get("city") or {}
            jobs.append(boards.make_job(
                company.get("name") or company["domain"], item.get("title") or "",
                f"https://join.com/companies/{company['domain']}/{item['idParam']}", item.get("createdAt"),
                location=boards.join(city.get("cityName"), city.get("countryName")),
                stated={"REMOTE": "remote", "HYBRID": "hybrid"}.get(item.get("workplaceType"))))
        done = page >= found["pageInfo"]["pageCount"]
        return boards.result(jobs, found["pageInfo"]["rowCount"], done, None if done else page + 1)
    except Exception as e:
        return boards.failed_strict(e)


def add_descriptions(jobs, deadline=None):
    boards.add_descriptions(jobs, deadline or time.monotonic() + TIME_LIMIT, boards.posting_text, NAME)
