"""A job open to a whole region ("Anywhere in Europe", "Remote - APAC") -> every country in it."""
import re

_EUROPE = ("AD AL AT BA BE BG BY CH CY CZ DE DK EE ES FI FR GB GR HR HU IE IS IT LI LT LU LV MC MD ME MK MT NL NO "
           "PL PT RO RS RU SE SI SK SM UA VA XK")
_EU = "AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK"
_NORTH = "AG BB BS BZ CA CR CU DM DO GD GT HN HT JM KN LC MX NI PA SV TT US VC"
_SOUTH = "AR BO BR CL CO EC GY PE PY SR UY VE"
_LATIN = "AR BO BR CL CO CR CU DO EC GT HN MX NI PA PE PR PY SV UY VE"
_ASIA = ("AE AF AM AZ BD BH BN BT CN GE HK ID IL IN IQ IR JO JP KG KH KP KR KW KZ LA LB LK MM MN MO MV MY NP OM PH "
         "PK PS QA SA SG SY TH TJ TL TM TR TW UZ VN YE")
_AFRICA = ("AO BF BI BJ BW CD CF CG CI CM CV DJ DZ EG ER ET GA GH GM GN GQ GW KE KM LR LS LY MA MG ML MR MU MW MZ NA "
           "NE NG RW SC SD SL SN SO SS ST SZ TD TG TN TZ UG ZA ZM ZW")
_MIDDLE_EAST = "AE BH IL IQ IR JO KW LB OM PS QA SA SY TR YE"
_APAC = "AU BD BN CN FJ HK ID IN JP KH KR LA LK MM MN MO MY NP NZ PG PH PK SG TH TW VN"

REGIONS = {name: codes.split() for names, codes in (
    (("europe",), _EUROPE),
    (("eu", "european union", "eea", "european economic area"), _EU),
    (("north america", "namer"), _NORTH),
    (("south america",), _SOUTH),
    (("latin america", "latam"), _LATIN),
    (("americas",), _NORTH + " " + _SOUTH),
    (("asia",), _ASIA),
    (("apac", "asia pacific"), _APAC),
    (("africa",), _AFRICA),
    (("middle east",), _MIDDLE_EAST),
    (("emea",), _EUROPE + " " + _MIDDLE_EAST + " " + _AFRICA),
) for name in names}

# words around a region name that do not change which countries it means
_FILLER = re.compile(r"\b(?:fully|remote(?:ly)?|hybrid|anywhere|home|based|work|from|in|the|within|across|all of|only|"
                     r"region|wide|time ?zones?|countries)\b")


def region_countries(text):
    """-> (ISO2 codes of every region named, the other parts of the text). A region has to be a whole part:
    "South Africa" or "Bank of Asia" is not one."""
    codes, rest = {}, []
    for part in re.split(r"[,;/|()\[\]&+]|\s+[-–—]\s+|\s+(?:or|and)\s+", str(text), flags=re.I):
        name = " ".join(_FILLER.sub(" ", part.lower().replace("-", " ")).split()).strip(" .:")
        if name in REGIONS:
            codes.update(dict.fromkeys(REGIONS[name]))
        elif name:
            rest.append(part.strip())
    return list(codes), rest
