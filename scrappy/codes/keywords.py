"""Skill keywords from plain text or HTML, no AI. Words come from skills.db (same folder).
This file and skills.db are shared by the scraper (Srapper) and the resume search: keep both copies the same.

skills(name, canonical, exact): name = a spelling to look for, canonical = what gets saved (NULL = name),
exact = the only capitalisations that count, for everyday words ("Go", "R") (NULL = any)."""
import html
import re
import sqlite3
from functools import lru_cache
from pathlib import Path

DB = Path(__file__).with_name("skills.db")
# a word keeps inner . ' & (node.js, R&D) and a trailing + # (c++, c#); / and - split words
TOKEN = re.compile(r"(?:(?<![A-Za-z0-9])\.)?[A-Za-z0-9]+(?:[.'&][A-Za-z0-9]+)*[+#]*")
BEFORE_LETTER = {"series", "class", "grade", "schedule", "type", "plan", "level", "phase", "section", "vitamin"}


def words(text):
    return [w.lower() for w in TOKEN.findall(str(text))]


def key(name):
    return " ".join(words(name))


def plain(text):
    text = html.unescape(str(text or ""))
    return html.unescape(re.sub(r"<[^>]*>", " ", text))


@lru_cache(maxsize=1)
def table():
    """{spelling key: (canonical, exact spellings or None)}"""
    db = sqlite3.connect(DB.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        rows = db.execute("SELECT name, canonical, exact FROM skills").fetchall()
    finally:
        db.close()
    return {key(n): (c or n, frozenset(e.split("|")) if e else None) for n, c, e in rows if key(n)}


def longest(terms):
    return max((t.count(" ") + 1 for t in terms), default=0)


@lru_cache(maxsize=1)
def _longest():
    return longest(table())


def extract(text, terms=None, size=None):
    """text -> keywords in order of appearance, each once. terms: a smaller table to look for"""
    if terms is None:
        terms, size = table(), _longest()
    size = size or longest(terms)
    text = plain(text)
    found = list(TOKEN.finditer(text))
    low = [m.group().lower() for m in found]
    out = {}
    for i, first in enumerate(found):
        for n in range(1, min(size, len(found) - i) + 1):
            hit = terms.get(" ".join(low[i:i + n]))
            if not hit:
                continue
            name, exact = hit
            if exact:  # an everyday word: spelling, no hyphen ("Go-to"), not "Series C"
                start, end = first.start(), found[i + n - 1].end()
                if (text[start:end] not in exact or text[start - 1:start] == "-" or text[end:end + 1] == "-"
                        or (len(low[i]) == 1 and i and low[i - 1] in BEFORE_LETTER)
                        or (name == "excel" and low[i + 1:i + 2] in (["in"], ["at"]))):  # "Excel in a team"
                    continue
            out[name] = None
    return list(out)


def canonical(word):
    """'K8s' -> 'kubernetes'; a word the database does not know stays as it is, lower case"""
    hit = table().get(key(word))
    return hit[0] if hit else key(word)
