"""Compact search index over output/chunk_*.json.gz, so the API never loads the jobs themselves.

dedupe.py calls write_chunks() + build() before the data commit; main.py opens Index(folder).
    output/index_NN.db   sqlite, one table blobs(name, data). Jobs are numbered newest first
                         (then chunk order), and each value is the set of jobs having it, one bit per job:
                         k:<keyword> (saved or in the title), s:<seniority>, r:<remote_type>,
                         b:remote, l:<country name>, c:<company>
    output/chunk_*.gz    normal gzip JSON lists; restartable every BLOCK jobs, so a few can be read alone
An index that does not match the chunks next to it is ignored (Index.open returns None).
"""
import glob
import gzip
import heapq
import json
import os
import re
import sqlite3
import sys
import zlib
from array import array
from bisect import bisect_right
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import accumulate, chain
from pathlib import Path

from location_identity import country_codes, country_id, country_name
from scrappy.codes import keywords as skills

VERSION = 1
BLOCK = 128  # jobs per readable piece of a chunk
FILE_BYTES = 30_000_000  # of blobs per index file; GitHub refuses files over 100 MB
TITLES = 1 << 16  # jobs per blob of titles
BATCH = 1 << 18  # jobs ranked at once by a q search
ONES = [tuple(i for i in range(8) if byte >> i & 1) for byte in range(256)]
WORD = frozenset(b"abcdefghijklmnopqrstuvwxyz0123456789")


# ---------- one job ----------

def normalize_days(date_value):
    """Job "date" fields are: an int (days ago), a Workday '30+'-style
    string, or None (unknown). Turn all of that into a plain int for
    filtering/sorting, treating unknown as "very old" so it never
    wins a recency sort or slips under a `days=` cutoff by accident."""
    if date_value is None:
        return 10_000
    if isinstance(date_value, int):
        return date_value
    if isinstance(date_value, str):
        match = re.match(r"^\s*(\d+)(\+?)", date_value)
        if match:  # "30+" is older than 30
            return int(match.group(1)) + bool(match.group(2))
    return 10_000


def job_countries(job):
    locations = job.get("locations") or []
    if isinstance(locations, (dict, str)):
        locations = [locations]
    countries = []
    for loc in locations:
        # Scraped rows normally have one authoritative country field. Use the
        # cached exact lookup on this hot path instead of reparsing addresses.
        if (isinstance(loc, dict) and isinstance(loc.get("country"), str)
                and not (loc.get("country_code") or loc.get("countryCode") or loc.get("addressCountry"))):
            code = country_id(loc["country"])
            if code:
                countries.append(country_name(code).casefold())
        else:
            countries.extend(country_name(code).casefold() for code in country_codes(loc))
    return countries


def company_key(name):
    return re.sub(r"[\W_]+", "", str(name or "").casefold())


def wanted_terms(wanted):
    """{spelling: (keyword, exact)} for every spelling of the wanted keywords"""
    terms = {k: v for k, v in skills.table().items() if v[0] in wanted}
    for word in wanted:
        terms.setdefault(skills.key(word), (word, None))  # not in the database: still found in titles
    return terms


def title_hits(title, terms, size, firsts):
    if firsts.isdisjoint(skills.words(title)):  # cheap test before the full one
        return []
    return skills.extract(title, terms, size)


# ---------- writing ----------

def write_chunk(path, jobs):
    """A plain .json.gz list; returns where each BLOCK of jobs starts in it, and where the last one ends."""
    squeeze = zlib.compressobj(9, zlib.DEFLATED, 31)
    starts = array("I")
    with open(path, "wb") as f:
        f.write(squeeze.compress(b"[") + squeeze.flush(zlib.Z_FULL_FLUSH))
        for i in range(0, len(jobs), BLOCK):
            starts.append(f.tell())
            text = json.dumps(jobs[i:i + BLOCK], ensure_ascii=False, separators=(",", ":"))[1:-1]
            text += "," if i + BLOCK < len(jobs) else ""
            f.write(squeeze.compress(text.encode("utf-8")) + squeeze.flush(zlib.Z_FULL_FLUSH))
        starts.append(f.tell())
        f.write(squeeze.compress(b"]") + squeeze.flush())
    return starts


def _fingerprint(path):
    with open(path, "rb") as f:
        f.seek(-8, os.SEEK_END)  # gzip ends with a checksum of the content
        return [os.path.basename(path), os.path.getsize(path), f.read().hex()]


def _bitmap(numbers, total):
    bitmap = bytearray((total + 7) // 8)
    for n in numbers:
        bitmap[n >> 3] |= 1 << (n & 7)
    return bitmap


def _pack_set(numbers, total):
    """sorted job numbers -> blob: B + zipped bitmap when common, else the gaps between them (Z + zipped, D + not)"""
    if len(numbers) * 200 > total:
        return b"B" + zlib.compress(_bitmap(numbers, total), 9)
    out, last = bytearray(), 0
    for n in numbers:
        gap, last = n - last, n
        while gap > 127:
            out.append(gap & 127 | 128)
            gap >>= 7
        out.append(gap)
    small = zlib.compress(out, 9)
    return b"Z" + small if len(small) < len(out) else b"D" + out


def _unpack_set(blob, total):
    """-> int, bit n set = job n is in the set"""
    kind, data = blob[:1], blob[1:]
    if kind != b"D":
        data = zlib.decompress(data)
    if kind != b"B":
        bitmap, n, gap, shift = bytearray((total + 7) // 8), 0, 0, 0
        for byte in data:
            gap |= (byte & 127) << shift
            if byte > 127:
                shift += 7
                continue
            n += gap
            bitmap[n >> 3] |= 1 << (n & 7)
            gap = shift = 0
        data = bitmap
    return int.from_bytes(data, "little")


def _pack(numbers):
    return zlib.compress(array("I", numbers).tobytes(), 9)


def _unpack(blob):
    numbers = array("I")
    numbers.frombytes(zlib.decompress(blob))
    return numbers


class _Writer:
    """Fills index_01.db, index_02.db... each up to FILE_BYTES"""

    def __init__(self, folder):
        self.folder, self.count, self.room, self.db = folder, 0, 0, None

    def add(self, name, data):
        if self.db is None or (self.room < len(data) and name != "meta"):
            self.close()
            self.count += 1
            self.room = FILE_BYTES
            self.db = sqlite3.connect(os.path.join(self.folder, f"index_{self.count:02d}.db"))
            self.db.execute("PRAGMA page_size=1024")  # most values are small
            self.db.execute("CREATE TABLE blobs(name TEXT PRIMARY KEY, data BLOB) WITHOUT ROWID")
        self.db.execute("INSERT INTO blobs VALUES(?,?)", (name, data))
        self.room -= len(data) + len(name) + 8

    def close(self):
        if self.db is not None:
            self.db.commit()
            self.db.close()


def remove(folder):
    for path in glob.glob(os.path.join(folder, "index_*.db*")):
        os.remove(path)


def build(folder, starts):
    """starts: {chunk path: write_chunk()'s result}, every chunk of the folder"""
    remove(folder)
    paths = sorted(starts)

    days = []
    for path in paths:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            days.append(array("q", (normalize_days(job.get("date")) for job in json.load(f))))
    sizes = [len(d) for d in days]
    days = array("q", chain.from_iterable(days))
    total = len(days)
    order = array("I", sorted(range(total), key=days.__getitem__))  # stable: ties stay in chunk order
    number = array("I", bytes(4 * total))
    for n, position in enumerate(order):
        number[position] = n

    sets, titles, companies, odd = defaultdict(lambda: array("I")), [b""] * total, defaultdict(set), {}

    @lru_cache(maxsize=200_000)
    def read_title(title):
        words = skills.words(title)
        strange = words != skills.words(skills.plain(title)) or words != skills.words(skills.plain(title.lower()))
        return strange, () if strange else skills.extract(title)

    position = 0
    for path in paths:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            jobs = json.load(f)
        for job in jobs:
            n = number[position]
            position += 1
            title, company = job.get("title") or "", (job.get("company") or "").lower()
            titles[n] = title.lower().encode("utf-8")
            strange, found = read_title(title)
            if strange:  # HTML or letters that lower() splits: looked at again in each search
                odd[n] = title
            companies[company_key(job.get("company"))].add(company)
            kind = job.get("remote_type") or ("remote" if job.get("remote") else None)
            names = {"c:" + company, "s:" + (job.get("seniority") or job.get("experience_level") or "").lower()}
            names.update("k:" + k for k in chain(job.get("keywords") or (), found))
            names.update("l:" + c for c in job_countries(job))
            if kind:
                names.add("r:" + kind)
            if job.get("remote"):
                names.add("b:remote")
            for name in names:
                sets[sys.intern(name)].append(n)

    out = _Writer(folder)
    ends = dict(sorted(Counter(days).items()))
    out.add("order", _pack(order))
    for i, path in enumerate(paths):
        out.add(f"starts:{i}", _pack(starts[path]))
    out.add("lengths", _pack(map(len, titles)))
    for i in range(0, total, TITLES):
        out.add(f"titles:{i // TITLES}", zlib.compress(b"\n".join(titles[i:i + TITLES]) + b"\n", 9))
    for name in sorted(sets):
        out.add(name, _pack_set(sorted(sets[name]), total))
    out.add("meta", zlib.compress(json.dumps({
        "version": VERSION, "files": out.count, "chunks": [_fingerprint(p) for p in paths], "sizes": sizes, "block": BLOCK,
        "days": list(ends), "ends": list(accumulate(ends.values())),
        "companies": {k: sorted(v) for k, v in companies.items()}, "odd": list(odd.items()),
    }).encode()))
    out.close()


# ---------- reading ----------

def _numbers(bits, start=0):
    """the job numbers in a set, in order"""
    data = bits.to_bytes((bits.bit_length() + 7) // 8, "little")
    for i, byte in enumerate(data):
        if byte:
            for bit in ONES[byte]:
                yield start + 8 * i + bit


def _take(bits, skip, amount):
    """[skip:skip + amount] of the job numbers in a set"""
    data, found, step = bits.to_bytes((bits.bit_length() + 7) // 8, "little"), [], 1024
    for i in range(0, len(data), step):
        part = int.from_bytes(data[i:i + step], "little")
        size = part.bit_count()
        if skip >= size:
            skip -= size
            continue
        found += list(_numbers(part, 8 * i))[skip:skip + amount - len(found)]
        skip = 0
        if len(found) >= amount:
            break
    return found


def _levels(base, sets):
    """(count, jobs of base in exactly count of the sets), highest count first, without empty ones"""
    planes = []  # binary counters: planes[i] = the jobs whose count has bit i
    for carry in sets:
        carry &= base
        for i, plane in enumerate(planes):
            planes[i], carry = plane ^ carry, plane & carry
            if not carry:
                break
        else:
            if carry:
                planes.append(carry)

    def split(jobs, i, count):
        if not jobs:
            return
        if i < 0:
            yield count, jobs
            return
        high = jobs & planes[i]
        yield from split(high, i - 1, count + (1 << i))
        yield from split(jobs ^ high, i - 1, count)
    return split(base, len(planes) - 1, 0)


class Index:
    @classmethod
    def open(cls, folder):
        """The folder's index, or None when there is none or it was made from other chunks"""
        paths = sorted(glob.glob(os.path.join(folder, "index_*.db")))
        try:
            return cls(folder, paths) if paths else None
        except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, zlib.error) as e:
            print(f"index ignored: {e!r}", file=sys.stderr)
            return None

    def __init__(self, folder, paths):
        self.folder = folder
        self.files = [sqlite3.connect(Path(p).resolve().as_uri() + "?mode=ro&immutable=1", uri=True,
                                      check_same_thread=False) for p in paths]
        meta = json.loads(zlib.decompress(self.blob("meta")))
        chunks = sorted(glob.glob(os.path.join(folder, "chunk_*.json.gz")))
        if meta["version"] != VERSION or meta["files"] != len(paths) or meta["chunks"] != [_fingerprint(p) for p in chunks]:
            raise ValueError("made from other chunks")
        self.chunks, self.block, self.days, self.ends = chunks, meta["block"], meta["days"], meta["ends"]
        self.companies, self.odd = meta["companies"], dict(meta["odd"])
        self.firsts = [0, *accumulate(meta["sizes"])]  # position of each chunk's first job
        self.total = self.firsts[-1]
        self.order = _unpack(self.blob("order"))
        self.starts = [_unpack(self.blob(f"starts:{i}")) for i in range(len(chunks))]
        # per index, so that a replaced index never answers with old sets
        self.set = lru_cache(maxsize=256)(self.set)
        self.holding = lru_cache(maxsize=32)(self.holding)

    def blob(self, name):
        for db in self.files:
            row = db.execute("SELECT data FROM blobs WHERE name=?", (name,)).fetchone()
            if row:
                return row[0]
        return None

    def set(self, name):
        blob = self.blob(name)
        return _unpack_set(blob, self.total) if blob else 0

    def any(self, names):
        bits = 0
        for name in names:
            bits |= self.set(name)
        return bits

    def filtered(self, filters):
        bits = (1 << self.total) - 1
        if filters["company"]:
            keys = {company_key(c) for c in filters["company"]} - {""}
            bits &= self.any("c:" + name for key in keys for name in self.companies.get(key, ()))
        for field, prefix in (("seniority", "s:"), ("remote_type", "r:"), ("country", "l:")):
            if filters[field]:
                bits &= self.any(prefix + value for value in set(filters[field]))
        if filters["remote"] is not None:
            remote = bits & self.set("b:remote")
            bits = remote if filters["remote"] else bits ^ remote
        if filters["days"] is not None:  # newest first: the first ones
            i = bisect_right(self.days, filters["days"])
            bits &= (1 << (self.ends[i - 1] if i else 0)) - 1
        return bits

    def jobs(self, numbers):
        blocks, found = {}, []
        for n in numbers:
            chunk = bisect_right(self.firsts, self.order[n]) - 1
            block, i = divmod(self.order[n] - self.firsts[chunk], self.block)
            if (chunk, block) not in blocks:
                start, end = self.starts[chunk][block:block + 2]
                with open(self.chunks[chunk], "rb") as f:
                    f.seek(start)
                    text = zlib.decompressobj(-15).decompress(f.read(end - start)).decode("utf-8")
                blocks[chunk, block] = json.loads("[" + text.rstrip(",") + "]")
            found.append(blocks[chunk, block][i])
        return found

    # ----- titles, only needed by q and by keywords that are not in skills.db

    @property
    def titles(self):
        """(every lower case title, joined by line ends; where each starts)"""
        if "_titles" not in self.__dict__:
            count = -(-self.total // TITLES)
            text = b"".join(zlib.decompress(self.blob(f"titles:{i}")) for i in range(count))
            self._titles = text, array("I", accumulate((n + 1 for n in _unpack(self.blob("lengths"))), initial=0))
        return self._titles

    def title(self, n):
        text, starts = self.titles
        return text[starts[n]:starts[n + 1] - 1].decode("utf-8")

    def holding(self, part, whole=False):
        """the jobs whose title contains some text; whole: as a word of letters and digits"""
        text, starts = self.titles
        part = part.encode("utf-8")
        bitmap = bytearray((self.total + 7) // 8)
        end = -1  # of the last title found
        for match in re.finditer(re.escape(part) + (b"(?![a-z0-9])" if whole else b""), text):
            at = match.start()
            if at < end or (whole and at and text[at - 1] in WORD):
                continue
            n = bisect_right(starts, at) - 1
            end = starts[n + 1]
            bitmap[n >> 3] |= 1 << (n & 7)
        return int.from_bytes(bitmap, "little")

    # ----- searches: (how many jobs match, the jobs asked for)

    def by_keywords(self, filters, wanted, offset, amount):
        base = self.filtered(filters)
        terms = wanted_terms(wanted)
        sets = {word: self.set("k:" + word) for word in wanted}
        for spelling, (word, _exact) in terms.items():
            if spelling not in skills.table() or skills.table()[spelling][0] != word:  # not indexed: read titles
                tokens = spelling.split()
                near = base
                for token in tokens:
                    near &= self.holding(token, token[-1].isalnum())
                found = []
                for n in _numbers(near):
                    words = skills.words(self.title(n))
                    if n not in self.odd and any(words[i:i + len(tokens)] == tokens for i in range(len(words))):
                        found.append(n)
                sets[word] |= int.from_bytes(_bitmap(found, self.total), "little")
        size, firsts = skills.longest(terms), {t.split()[0] for t in terms}
        for n, title in self.odd.items():
            for word in title_hits(title, terms, size, firsts):
                sets[word] |= 1 << n

        total, found = 0, []
        for count, bits in _levels(base, sets.values()):
            if not count:
                continue
            if len(found) < amount:
                found += _take(bits, max(0, offset - total), amount - len(found))
            total += bits.bit_count()
        held = {word: bits.to_bytes((self.total + 7) // 8, "little") for word, bits in sets.items()} if found else {}
        return total, [{**job, "matched": [w for w in wanted if held[w][n >> 3] >> (n & 7) & 1]}
                       for n, job in zip(found, self.jobs(found))]

    def by_text(self, filters, query, tokens, score, offset, amount):
        """Same order as scoring every job, but skips the titles that cannot reach the page.
        score(title ratio, share of the tokens in the title, company in query, query in title)"""
        from difflib import SequenceMatcher
        base = self.filtered(filters)
        total, room = base.bit_count(), offset + amount
        if offset >= total:
            return total, []
        named = self.any("c:" + name for names in self.companies.values() for name in names if name and name in query)
        inside = self.holding(query)
        groups = []
        for count, bits in _levels(base, [self.holding(token, True) for token in tokens]):
            share = count / len(tokens) if tokens else 0.0
            for company in (True, False):
                for whole in (True, False):
                    part = bits & named if company else bits ^ (bits & named)
                    part = part & inside if whole else part ^ (part & inside)
                    if part:
                        groups.append((score(1.0, share, company, whole), share, company, whole, part))
        groups.sort(key=lambda g: -g[0])

        letters = Counter(query).items()
        best = []  # heap of the (score, -job number) on or before the page, worst first
        for highest, share, company, whole, bits in groups:
            for start in range(0, bits.bit_length(), BATCH):
                if len(best) == room and highest < best[0][0]:
                    break
                same = defaultdict(list)  # title -> its jobs
                for n in _numbers(bits >> start & (1 << BATCH) - 1, start):
                    same[self.title(n)].append(n)

                def limit(title, common=None):  # SequenceMatcher.ratio() is never above this
                    size = len(query) + len(title)
                    common = min(len(query), len(title)) if common is None else common
                    return score(2.0 * common / size if size else 1.0, share, company, whole)
                for title in sorted(same, key=limit, reverse=True):
                    if len(best) == room:
                        if limit(title) < best[0][0]:
                            break
                        if limit(title, sum(min(k, title.count(c)) for c, k in letters)) < best[0][0]:
                            continue
                    value = score(SequenceMatcher(None, query, title).ratio(), share, company, whole)
                    for n in same[title]:
                        if len(best) < room:
                            heapq.heappush(best, (value, -n))
                        elif (value, -n) > best[0]:
                            heapq.heapreplace(best, (value, -n))
                        else:
                            break
        page = sorted(best, key=lambda row: (-row[0], -row[1]))[offset:]
        return total, self.jobs([-n for _value, n in page])
