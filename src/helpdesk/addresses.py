"""US home addresses: one definition for the address parser, the router and the mask.

Accepts the forms people type, for example:

    6769 Cedar Ln, Portland, OR 97214
    7 Test Street, Austin TX 78701                  one-digit number, no comma before state
    3901 W 32nd Ave, Denver CO 80212                direction and numbered street
    88 W Schiller St #3, Chicago IL 60610           unit after the street
    2210 Ridgecrest Dr, Apt 4B, Austin TX 78745
    1415 Birch Rd, Seattle, WA 98103 (apt 4B)       unit in brackets
    1251 Avenue of the Americas, New York, NY 10020 no street suffix
    123-45 Queens Blvd, Queens, NY 11375-1234       hyphenated number, ZIP+4
    500 N Main St NW, Washington, District of Columbia 20001
    17 test street, austin, tx 78701                any case

A full address needs a house number, a street, a city, a state (code or name) and a
ZIP. A PO box is not a home address and is never accepted. Addresses outside the US
are not supported: the record sheet holds a US state and ZIP.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "PR": "Puerto Rico", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont",
    "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}  # fmt: skip
_CODE_FOR_NAME = {name.lower(): code for code, name in STATES.items()}

# Common USPS street suffixes and their abbreviations.
SUFFIXES = (
    "Alley|Aly|Avenue|Ave|Av|Bend|Bluff|Boulevard|Blvd|Broadway|Bypass|Byp|Causeway|Cswy|Center|Ctr|"
    "Circle|Cir|Close|Common|Commons|Court|Ct|Cove|Cv|Creek|Crescent|Cres|Crossing|Xing|Drive|Dr|"
    "Expressway|Expy|Extension|Ext|Freeway|Fwy|Gardens|Gdns|Glen|Green|Grove|Grv|Harbor|Hbr|Heights|Hts|"
    "Highway|Hwy|Hill|Hollow|Holw|Isle|Junction|Jct|Landing|Lndg|Lane|Ln|Loop|Mall|Manor|Mnr|Meadow|"
    "Meadows|Mdws|Mews|Motorway|Overlook|Oval|Park|Parkway|Pkwy|Pass|Path|Pike|Place|Pl|Plaza|Plz|"
    "Point|Pt|Port|Ridge|Rdg|Road|Rd|Route|Rte|Row|Run|Square|Sq|Station|Sta|Street|St|Terrace|Ter|"
    "Trace|Trce|Trail|Trl|Turnpike|Tpke|View|Vista|Walk|Way"
)
_DIRECTION = r"(?:N|S|E|W|NE|NW|SE|SW|North|South|East|West|Northeast|Northwest|Southeast|Southwest)\.?"
_UNIT_WORD = r"(?:Apt|Apartment|Unit|Suite|Ste|Fl|Floor|Bldg|Building|Rm|Room|Lot|Space|Spc|Trlr|Dept)"
_UNIT = rf"(?:{_UNIT_WORD}\.?\s*#?\s*|#\s*)[A-Za-z0-9-]+"

# A house number: 7, 6769, 12B, 123-45, 221 1/2, or a grid number such as N6084.
# Not part of a date (1/15), a unit (#3) or an ordinal (5th).
_HOUSE = r"(?<![\w/#-])[NSEW]?\d{1,6}(?:-\d{1,6})?[A-Za-z]?(?:\s+1/2)?(?![\w/])"
_WORD = r"[A-Za-z0-9][A-Za-z0-9'.-]*"
_STATE = "|".join(sorted([*STATES.values(), *STATES], key=len, reverse=True)).replace(" ", r"\s+")
_CITY = r"[A-Za-z][A-Za-z.'-]*(?:\s+[A-Za-z][A-Za-z.'-]*){0,3}?"
_TAIL = (
    rf"(?P<city>{_CITY})(?:\s*,\s*|\s+)(?P<state>{_STATE})\.?,?\s+(?P<zip>\d{{5}}(?:-\d{{4}})?)(?!\d)"
    rf"(?:\s*\((?P<unit2>{_UNIT_WORD}\.?[^)]*)\))?"
)
_SUFFIXED_STREET = rf"{_HOUSE}\s+(?:{_WORD}\s+){{0,5}}?(?:{SUFFIXES})\.?(?:\s+{_DIRECTION})?(?![\w'-])"

# Street, then a comma, then city: the street needs no suffix ("1251 Avenue of the Americas").
_FULL_COMMA = re.compile(
    rf"(?P<street>{_HOUSE}\s+{_WORD}(?:\s+{_WORD}){{0,6}}?)(?P<unit>\s*,?\s*{_UNIT})?\s*,\s*{_TAIL}",
    re.IGNORECASE,
)
# No comma after the street: it must end in a suffix, so the city can be told apart.
_FULL_SPACE = re.compile(
    rf"(?P<street>{_SUFFIXED_STREET})(?P<unit>\s*,?\s*{_UNIT})?\s+{_TAIL}",
    re.IGNORECASE,
)
_STARTS = re.compile(_HOUSE, re.IGNORECASE)

# A street line on its own, with no city or ZIP: "I moved to 12 Test Street". Name words
# must be capitalized or ordinals, so "I have 2 kids and live near the park" isn't one.
_NAME = rf"(?:{_DIRECTION}\s+)?(?:[A-Z][A-Za-z'.-]*|\d{{1,3}}(?:st|nd|rd|th))"
STREET_LINE = re.compile(
    rf"{_HOUSE}\s+{_NAME}(?:\s+{_NAME}){{0,4}}\s+(?i:{SUFFIXES})\b\.?(?:\s+{_DIRECTION}\b)?"
    rf"(?:\s*,?\s*(?i:{_UNIT}))?"
)
PO_BOX = re.compile(r"\bP\.?\s*O\.?\s*Box\b|\bPost\s+Office\s+Box\b", re.IGNORECASE)


@dataclass(frozen=True)
class Address:
    street: str
    unit: str
    city: str
    state: str  # two-letter code
    zip: str
    start: int
    end: int

    def __str__(self) -> str:
        street = f"{self.street} {self.unit}" if self.unit else self.street
        return f"{street}, {self.city}, {self.state} {self.zip}"


def _tidy(part: str) -> str:
    """Collapse spaces; capitalize words only if the person typed it all in lowercase."""
    part = re.sub(r"\s+", " ", part.strip())
    return " ".join(w[:1].upper() + w[1:] for w in part.split(" ")) if part == part.lower() else part


def _has_street_name(street: str) -> bool:
    """At least one word that is a name, not just a house number or a direction."""
    words = street.split()[1:]
    return any(re.search(r"[A-Za-z]{2}", w) and not re.fullmatch(_DIRECTION, w, re.IGNORECASE) for w in words)


def _candidates(text: str) -> list[re.Match]:
    out = []
    for start in _STARTS.finditer(text):
        for rx in (_FULL_COMMA, _FULL_SPACE):
            m = rx.match(text, start.start())
            if m and _has_street_name(m["street"]):
                out.append(m)
                break
    return out


def find_address(text: str) -> Address | None:
    """The full US home address in a message, or None.

    When several numbers could start one, the address starts at the last of them: in
    "from 1/15 I'll be living at 3901 W 32nd Ave, Denver CO 80212" it starts at 3901.
    """
    found = _candidates(text)
    if not found:
        return None
    m = max(found, key=lambda m: m.start())
    state = m["state"]
    code = state.upper() if len(state) == 2 else _CODE_FOR_NAME[re.sub(r"\s+", " ", state).lower()]
    unit = (m["unit"] or "").strip(" ,") or (m["unit2"] or "").strip()
    return Address(
        street=_tidy(m["street"]),
        unit=re.sub(r"\s+", " ", unit),
        city=_tidy(m["city"]),
        state=code,
        zip=m["zip"],
        start=m.start(),
        end=m.end(),
    )


def has_street_address(text: str) -> bool:
    """True if the message contains a street address, with or without city and ZIP."""
    return bool(STREET_LINE.search(text)) or bool(_candidates(text))


def mask_addresses(text: str, label: str = "[street address]") -> str:
    """Replace every address the parser would accept, then any street line left over.

    The mask must cover at least what the parser accepts, so an address the workflow
    can act on never reaches the model unmasked.
    """
    # Last address first; each replacement removes a house number, so the loop ends.
    while found := _candidates(text):
        m = max(found, key=lambda m: m.start())
        text = text[: m.start()] + label + text[m.end() :]
    return STREET_LINE.sub(label, text)
