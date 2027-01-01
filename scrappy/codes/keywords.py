"""Skill keywords from plain text or HTML, no AI. Words come from skills.db (same folder).
Other languages and everyday jobs come from languages.txt: they are saved as the English keyword.
This file, skills.db and languages.txt are shared by the scraper (Srapper) and the resume search: keep both copies the same.

skills(name, canonical, exact): name = a spelling to look for, canonical = what gets saved (NULL = name),
exact = the only capitalisations that count, for everyday words ("Go", "R") (NULL = any)."""
import html
import re
import sqlite3
import unicodedata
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


LANGUAGES = Path(__file__).with_name("languages.txt")
WORD = re.compile(r"[^\W_]+")
ASIAN = re.compile("[\u0e00-\u0e7f\u1100-\u11ff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")  # written without spaces
PLAIN = str.maketrans({"ł": "l", "ß": "ss", "ø": "o", "æ": "ae", "œ": "oe", "đ": "d", "ı": "i", "’": "'"})
ENGLISH = {"the", "and", "of", "to", "with", "you", "your", "our", "we", "will", "is", "are", "or", "be", "this", "that"}
FEW = 3  # an English text with fewer keywords is also read with languages.txt


def bare(text):
    """lower case without accents: 'Führerschein' -> 'fuhrerschein'"""
    text = unicodedata.normalize("NFKD", text.lower().translate(PLAIN))
    return "".join(c for c in text if not unicodedata.combining(c))


class Languages:
    """One part of languages.txt."""

    def __init__(self, lines):
        self.exact, self.starts, self.ends, self.inside, self.asian = {}, {}, {}, {}, {}
        for line in lines:
            name, _, terms = line.partition("=")
            for term in filter(None, map(str.strip, terms.split(","))):
                if ASIAN.search(term):
                    self.asian.setdefault(unicodedata.normalize("NFKC", term).lower(), name.strip())
                    continue
                word = " ".join(WORD.findall(bare(term)))
                kind = (self.inside if term[0] == term[-1] == "*" else self.starts if term[-1] == "*"
                        else self.ends if term[0] == "*" else self.exact)
                kind.setdefault(word, name.strip())
        self.size = max(t.count(" ") + 1 for t in (*self.exact, *self.starts))
        self.finder = re.compile("(?=(%s))" % "|".join(map(re.escape, sorted(self.asian, key=len, reverse=True))))

        self.parts = lru_cache(maxsize=200_000)(self._parts)

    def _parts(self, word):
        """keywords of *ends and *inside* spellings in one word"""
        out = {}
        for k in range(3, len(word)):
            name = self.ends.get(word[-k:])
            if name:
                out[name] = None
        for start in range(len(word) - 3 if self.inside else 0):
            for end in range(start + 4, len(word) + 1):
                name = self.inside.get(word[start:end])
                if name:
                    out[name] = None
        return out

    def find(self, text):
        out = {}
        found = WORD.findall(bare(text))
        skip = 0  # words inside an ignored phrase
        for i, word in enumerate(found):
            if i < skip:
                continue
            for n in range(min(self.size, len(found) - i), 0, -1):  # the longest spelling wins
                part = " ".join(found[i:i + n])
                name = self.exact.get(part) or next(
                    (self.starts[part[:k]] for k in range(len(part), len(part) - len(found[i + n - 1]), -1)
                     if part[:k] in self.starts), None)
                if name:
                    out[name] = None
                    skip = i + n if name == "(ignore)" else skip
                    break
            if i < skip:
                continue
            out.update(self.parts(word))
        if ASIAN.search(text):
            skip = 0
            for m in self.finder.finditer(unicodedata.normalize("NFKC", text).lower()):
                name = self.asian[m[1]]
                if m.start() >= skip:
                    out[name] = None
                    skip = m.end(1) if name == "(ignore)" else skip
        out.pop("(ignore)", None)
        return out


@lru_cache(maxsize=1)
def languages():
    """(always looked for, only when nothing else is found)"""
    always, last = re.split(r"(?m)^\[.*\]$", re.sub(r"(?m)^#.*$", "", LANGUAGES.read_text(encoding="utf-8")))[1:]
    return Languages(filter(str.strip, always.splitlines())), Languages(filter(str.strip, last.splitlines()))


def is_english(text):
    found = re.findall(r"[^\W\d_]+", text.lower())
    return len(found) > 15 and sum(w in ENGLISH for w in found) > .08 * len(found) and not ASIAN.search(text[:200])


def extract(text, terms=None, size=None):
    """text -> keywords in order of appearance, each once. terms: a smaller table to look for"""
    out = listed(text, terms, size)
    if terms is not None:
        return out
    text = plain(text)
    if len(out) >= FEW and is_english(text):
        return out
    always, last = languages()
    return list(dict.fromkeys([*out, *always.find(text)])) or list(last.find(text))


def listed(text, terms=None, size=None):
    """only what skills.db knows"""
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
