"""Job locations -> {"country": ISO2, "city"?}, offline, with worldcities.csv (same folder).
scrap.py runs this on every job before a chunk is saved. A place it cannot pin to ONE country
stays {"city": text}: a missing country is better than a wrong one."""
import csv
import re
from functools import lru_cache
from pathlib import Path

from location_identity import country_codes, country_id, normalize
from .regions import region_countries

CITIES = Path(__file__).with_name("worldcities.csv")
US = dict(zip(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND "
    "OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split(),
    ("alabama,alaska,arizona,arkansas,california,colorado,connecticut,delaware,district of columbia,florida,"
     "georgia,hawaii,idaho,illinois,indiana,iowa,kansas,kentucky,louisiana,maine,maryland,massachusetts,michigan,"
     "minnesota,mississippi,missouri,montana,nebraska,nevada,new hampshire,new jersey,new mexico,new york,"
     "north carolina,north dakota,ohio,oklahoma,oregon,pennsylvania,rhode island,south carolina,south dakota,"
     "tennessee,texas,utah,vermont,virginia,washington,west virginia,wisconsin,wyoming").split(",")))
CANADA = dict(zip("AB BC MB NB NL NS ON PE QC SK".split(),
                  ("alberta,british columbia,manitoba,new brunswick,newfoundland and labrador,nova scotia,"
                   "ontario,prince edward island,quebec,saskatchewan").split(",")))
STATE_NAMES = {**{name: "US" for name in US.values()}, **{name: "CA" for name in CANADA.values()}}
del STATE_NAMES["georgia"]  # also a country
SHORT = {"US", "USA", "UK", "UAE"}  # the only short country codes trusted inside free text
NOISE = re.compile(r"\b(?:fully|remote|hybrid|on-?site|based|in|all of|office|headquarters|hq|greater|metro|"
                   r"metropolitan|bay area|area|only|anywhere|sar|state$)\b", re.I)
NOT_CITIES = {"", "home", "global", "mobile", "field", "multiple", "various", "central", "union", "of"}


@lru_cache(maxsize=1)
def places():
    """({city: {iso: [population, admins]}}, {admin: {iso}})"""
    cities, admins = {}, {}
    with open(CITIES, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            iso, city, admin = r["iso2"].upper(), normalize(r["city"]), normalize(r["admin"])
            hit = cities.setdefault(city, {}).setdefault(iso, [0.0, set()])
            hit[0] = max(hit[0], float(r["population"] or 0))
            hit[1].add(admin)
            if admin:
                admins.setdefault(admin, set()).add(iso)
    return cities, admins


def _split(text):
    text = re.sub(r"\bNYC\b", "New York, US", str(text))
    text = re.sub(r"(?<=[A-Z]{2})\s+(?=(?:United States|USA)\b)", ", ", text)  # "CA United States"
    text = re.sub(r"(?<=[a-z]) ([A-Z]{2})$",  # "Baldwin NY"
                  lambda m: ", " + m[1] if m[1] in US and country_id(m[1]) is None else m[0], text)
    text = re.sub(r"(?<=\b[A-Z]{2}) \d{5}(?:-\d{4})?\b", "", text)  # "NY 11717"
    parts = (NOISE.sub(" ", p).strip(" .-:") for p in re.split(r"[,;/|()\[\]>]|\s+[-–—]\s+", text))
    return [" ".join(p.split()) for p in parts if p]


def _dominant(found):
    """{iso: [population, ...]} -> the only country, or the one whose city is 10x bigger than the rest"""
    if len(found) == 1:
        return next(iter(found))
    ranked = sorted(found, key=lambda iso: -found[iso][0])
    if ranked and found[ranked[0]][0] >= 200_000 and found[ranked[0]][0] >= 10 * found[ranked[1]][0]:
        return ranked[0]
    return None


@lru_cache(maxsize=32768)
def resolve(text):
    """'McLean, VA' -> ('US', 'McLean'); no single country -> (None, None)"""
    cities, admins = places()
    parts = _split(text)
    if not parts:
        return None, None
    keys = [normalize(p) for p in parts]
    if set(keys) == {"georgia"}:  # the country or the US state: cannot tell
        return None, None
    city = next((p for p, k in zip(parts, keys) if k in cities and k not in NOT_CITIES
                 and p not in SHORT and not country_id(k)), None)
    key = normalize(city) if city else None

    named = {country_id(p) for p in parts if (p.upper() in SHORT if len(p) <= 3 else country_id(p))} - {None}
    if "georgia" in keys and "GE" not in cities.get(key, {}):  # a US state, unless a city of Georgia is named
        named.discard("GE")
        if "US" in cities.get(key, {}) or any(STATE_NAMES.get(k) == "US" for k in keys):
            named.add("US")
    if len(named) == 1:
        return named.pop(), city
    if named:
        return None, None

    # "City, ST": a US state / Canadian province code, or the ISO2 of the city's own country
    for part in parts[1:]:
        for iso, states in (("US", US), ("CA", CANADA)):
            if part in states:
                if states[part] in cities.get(key, {}).get(iso, [0, ()])[1]:
                    return iso, city
                if part in cities.get(key, {}):  # Toronto, CA / Berlin, DE / Rabat, MA
                    return part, city
                # unknown city: only a code that is not also a country ("NY", not "MA" = Morocco)
                return (iso, city) if city or country_id(part) is None else (None, None)

    # "Florida", "Sundridge, Ontario", "Alabama, Ohio": only state names, or a state after an unknown city
    hits = {STATE_NAMES[k] for k in keys if k in STATE_NAMES}
    if len(hits) == 1 and (not city or key in STATE_NAMES):
        return hits.pop(), city if key == "new york" else None

    known = country_codes(text)
    if len(known) == 1:
        return next(iter(known)), city

    states = [admins[k] for k in keys if k in admins and k != key]
    if states:
        options = set.intersection(*states)
        inside = options & set(cities.get(key, {}))
        options = inside or options
        return (next(iter(options)), city) if len(options) == 1 else (None, None)
    if city:
        iso = _dominant(cities[key])
        return iso, city if iso else None
    if len(keys) == 1 and keys[0] in admins and len(admins[keys[0]]) == 1:
        return next(iter(admins[keys[0]])), None
    return None, None


def _state_country(state):
    """a state / province field with no country"""
    text = str(state).strip()
    if text.upper() in US:
        return "US"
    if text.upper() in CANADA:
        return "CA"
    found = places()[1].get(normalize(text), set())
    return next(iter(found)) if len(found) == 1 else None


def locate(entry):
    """one {"country"?, "city"?, "state"?} -> {"country": ISO2, "city"?} or {"city": text}"""
    country, city, state = entry.get("country"), entry.get("city"), entry.get("state")
    code = country_id(country) if country else None
    if code:
        return {"country": code, **({"city": city} if city else {})}
    text = ", ".join(str(v) for v in (city, state, country) if v)
    if country and normalize(country) in STATE_NAMES:  # a state saved as the country
        return {"country": STATE_NAMES[normalize(country)], **({"city": city} if city else {})}
    code, name = resolve(text)
    if not code and state:
        code, name = _state_country(state), city
    if not code:
        return {"city": text} if text else {}
    # a city field that already is just a city stays as written
    if city and len(_split(city)) == 1 and not NOISE.search(city) and name:
        name = city
    return {"country": code, **({"city": name} if name else {})}


def expand(entry):
    """one entry -> its ISO2 entries: a region gives every country in it"""
    text = ", ".join(str(entry[k]) for k in ("city", "state", "country") if entry.get(k))
    codes, rest = region_countries(text)
    if not codes:
        return [locate(entry)]
    named = [n for n in (locate({"city": part}) for part in rest) if n.get("country")]
    # "APAC - Singapore", "Berlin, Europe" narrow the region down; "US / EU", "Europe & UK" add to it
    if not re.search(r"[/|&+]|\b(?:or|and)\b", text) and any(n["country"] in codes for n in named):
        return named
    return [{"country": code} for code in dict.fromkeys([n["country"] for n in named] + codes)]


def iso_locations(job):
    """the job with its locations rewritten, in place"""
    locations = job.get("locations")
    if isinstance(locations, list):
        out, seen = [], set()
        for entry in locations:
            for new in expand(entry) if isinstance(entry, dict) else [entry]:
                if new and str(new) not in seen:
                    seen.add(str(new))
                    out.append(new)
        job["locations"] = out
    return job
