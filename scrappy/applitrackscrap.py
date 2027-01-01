"""Frontline AppliTrack: US school districts. One request gives a script that writes every posting."""
import re
from datetime import datetime

from . import boards

NAME = "APPLITRACK"
TENANTS_FILE = "data/applitrack.json"
POSTING = re.compile(r"""<ul class=\\?['"]postingsList\\?['"] id=\\?['"]p(\d+)_([^\\'"\s>]*)""", re.I)
TITLE = re.compile(r"""<td id=\\?['"]wrapword\\?['"][^>]*>(.*?)</td>""", re.I | re.S)
TOTAL = re.compile(r"Viewing All Types(?:&nbsp;|\s)*\(<b>([\d,]+)</b>", re.I)
WRITES = re.compile(r"(?<!\\)'\);\s*(?:function setUpPageBreaks.*?)?document\.write\('", re.I | re.S)
END = re.compile(r"(?<!\\)'\);")  # after the last posting: the rest of the script
ESCAPE = re.compile(r"\\u([0-9a-fA-F]{4})|\\x([0-9a-fA-F]{2})")


def load_tenants(path):
    """"slug|District", and "slug|District|CA" outside the US."""
    tenants = boards.load_named(path)
    for tenant in tenants:
        label, _, country = tenant["label"].partition("|")
        tenant.update(label=label, country=country or "US")
    return tenants


def _unescape(text):
    text = ESCAPE.sub(lambda m: chr(int(m[1] or m[2], 16)), text)
    for escaped, plain in (("\\'", "'"), ('\\"', '"'), ("\\/", "/"), ("\\r", " "), ("\\n", " "), ("\\t", " ")):
        text = text.replace(escaped, plain)
    return text


def _field(block, label):
    found = re.search(rf"{label}:\s*</span><br\s*/?>.*?<span[^>]*>(.*?)</span>", block, re.I | re.S)
    return boards.plain(found.group(1)) if found else ""


def fetch_jobs(tenant_info, offset=0):
    base = f"https://www.applitrack.com/{tenant_info['token']}/onlineapp/JobPostings"
    try:
        answer = boards.get(f"{base}/Output.asp", all=1)
        try:
            page = answer.content.decode("utf-8")
        except UnicodeDecodeError:
            page = answer.content.decode("windows-1252", "replace")
        page = WRITES.sub("", page)
        starts = list(POSTING.finditer(page))
        if not starts and "document.write" not in page:
            raise RuntimeError("not a job list")
        jobs = {}
        for start, end in zip(starts, [m.start() for m in starts[1:]] + [len(page)]):
            block, (number, district) = _unescape(END.split(page[start.start():end], maxsplit=1)[0]), start.groups()
            title = TITLE.search(block)
            if not title:
                continue
            try:
                posted = datetime.strptime(_field(block, "Date Posted"), "%m/%d/%Y").isoformat()
            except ValueError:
                posted = None
            code = f"{number}_{district}" if district else number
            job = boards.make_job(
                _field(block, "District") or tenant_info["label"], boards.plain(title.group(1)),
                f"{base}/view.asp?AppliTrackJobId={code}&AppliTrackLayoutMode=detail&AppliTrackViewPosting=1",
                posted, _field(block, "Location"), text=boards.plain(block))
            job["locations"] = [{"country": tenant_info["country"]}]  # the place is a school's name
            jobs.setdefault(code, job)
        total = TOTAL.search(page)
        return boards.result(list(jobs.values()), int(total.group(1).replace(",", "")) if total else len(jobs))
    except Exception as e:
        return boards.failed_strict(e)
