from . import boards, named, net

NAME = "GEM"
TENANTS_FILE = "data/gem.json"  # "board|Company"
TIME_LIMIT = 2 * 60 * 60
load_tenants = boards.load_named
API = "https://jobs.gem.com/api/public/graphql/batch"
LIST = """query JobBoardList($boardId: String!) { oatsExternalJobPostings(boardId: $boardId) { jobPostings {
 id extId title locations { name city isoCountry isRemote } job { locationType } } } }"""
DETAIL = """query ExternalJobPostingQuery($boardId: String!, $extId: String!) {
 oatsExternalJobPosting(boardId: $boardId, extId: $extId) { descriptionHtml firstPublishedTsSec } }"""


def _ask(name, query, **variables):
    answer = net.post(API, json=[{"operationName": name, "variables": variables, "query": query}]).json()[0]
    if answer.get("errors"):
        raise RuntimeError(answer["errors"][0].get("message"))
    return answer["data"]


def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    try:
        board = _ask("JobBoardList", LIST, boardId=token)["oatsExternalJobPostings"]
        if board is None:
            raise boards.Gone("no such board")
        jobs = []
        for j in board["jobPostings"]:
            places = j.get("locations") or []
            kind = (j.get("job") or {}).get("locationType") or ""
            job = boards.make_job(tenant_info["label"], j["title"], f"https://jobs.gem.com/{token}/{j['extId'] or j['id']}",
                                  None, "", kind.replace("_", " ") or ("remote" if places and all(p.get("isRemote") for p in places) else None))
            named.set_places(job, [(p.get("city") or ("" if p.get("isoCountry") else p.get("name")), None,
                                    p.get("isoCountry")) for p in places])
            jobs.append(job)
        return boards.result(jobs, len(jobs))
    except Exception as e:
        return named.failed(e, offset)


def _description(job):
    board, posting = job["url"].split("/")[-2:]
    data = _ask("ExternalJobPostingQuery", DETAIL, boardId=board, extId=posting)["oatsExternalJobPosting"]
    if data.get("firstPublishedTsSec"):
        job["date"] = boards.days_since(int(data["firstPublishedTsSec"]) * 1000)
    return boards.plain(data.get("descriptionHtml"))


def add_descriptions(jobs, deadline):
    boards.add_descriptions(jobs, deadline, _description, NAME)
