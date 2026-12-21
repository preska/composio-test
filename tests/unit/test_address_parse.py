"""The address parser accepts the forms employees actually type, and the mask covers it."""

import pytest

from helpdesk.addresses import find_address, has_street_address, mask_addresses
from helpdesk.gateway.redact import redact

REALISTIC = [
    ("6769 Cedar Ln, Portland, OR 97214", "6769 Cedar Ln, Portland, OR 97214"),
    ("I moved. My new home address is 7 Test Street, Austin, TX 78701.", "7 Test Street, Austin, TX 78701"),
    ("7 Test Street, Austin TX 78701", "7 Test Street, Austin, TX 78701"),
    ("400 Oak Avenue, Apt 3, Austin, TX 78704", "400 Oak Avenue Apt 3, Austin, TX 78704"),
    ("400 Oak Ave apt 3, Austin, TX 78704", "400 Oak Ave apt 3, Austin, TX 78704"),
    ("3901 W 32nd Ave, Denver CO 80212", "3901 W 32nd Ave, Denver, CO 80212"),
    ("88 W Schiller St #3, Chicago IL 60610", "88 W Schiller St #3, Chicago, IL 60610"),
    ("2210 Ridgecrest Dr, Apt 4B, Austin TX 78745", "2210 Ridgecrest Dr Apt 4B, Austin, TX 78745"),
    ("4417 SE Division St, Portland OR 97206", "4417 SE Division St, Portland, OR 97206"),
    ("1251 Avenue of the Americas, New York, NY 10020", "1251 Avenue of the Americas, New York, NY 10020"),
    ("123-45 Queens Blvd, Queens, NY 11375-1234", "123-45 Queens Blvd, Queens, NY 11375-1234"),
    ("500 N Main St NW, Washington, District of Columbia 20001", "500 N Main St NW, Washington, DC 20001"),
    ("17 test street, austin, tx 78701", "17 Test Street, Austin, TX 78701"),
    ("350 5th Ave, New York, NY 10118", "350 5th Ave, New York, NY 10118"),
    ("221 1/2 Baker St, St. Louis, MO 63101", "221 1/2 Baker St, St. Louis, MO 63101"),
    ("12 O'Farrell St, San Francisco, California 94102", "12 O'Farrell St, San Francisco, CA 94102"),
    ("100 Martin Luther King Jr Blvd, Winston-Salem, NC 27101", "100 Martin Luther King Jr Blvd, Winston-Salem, NC 27101"),
    ("N6084 County Road M, Plymouth, WI 53073", "N6084 County Road M, Plymouth, WI 53073"),
    ("1200 Hwy 9, Unit 4, Boulder Creek, CA 95006", "1200 Hwy 9 Unit 4, Boulder Creek, CA 95006"),
    ("8 Lakeview Ct Ste 200, Austin, TX 78704", "8 Lakeview Ct Ste 200, Austin, TX 78704"),
    ("Updating my address: 1415 Birch Rd, Seattle, WA 98103 (apt 4B). thanks!", "1415 Birch Rd apt 4B, Seattle, WA 98103"),
    # the address starts at the last number that can start one, not at the date
    (
        "from 1/15 i'll be living at 3901 W 32nd Ave, Denver CO 80212. can u change it",
        "3901 W 32nd Ave, Denver, CO 80212",
    ),
    ("742 Evergreen Terrace, Springfield, OR 97477, effective jan 5", "742 Evergreen Terrace, Springfield, OR 97477"),
]  # fmt: skip

NOT_ADDRESSES = [
    "can you fix my address?",
    "PO Box 123, Austin, TX 78701",  # not a home address
    "12 Test Street, Portland",  # no state or ZIP
    "I have 20 PTO days, ticket #4521",
    "My start date was 2026-03-01",
    "Effective Dec 1, 2026",
    "I have 2 kids and live near the park",
    "call me at 415 555 0134",
]


@pytest.mark.parametrize("text,expected", REALISTIC)
def test_realistic_addresses_are_parsed(text, expected):
    assert str(find_address(text)) == expected


@pytest.mark.parametrize("text", NOT_ADDRESSES)
def test_non_addresses_are_not_parsed(text):
    assert find_address(text) is None


@pytest.mark.parametrize("text,expected", REALISTIC)
def test_every_parsed_address_is_masked_for_the_model(text, expected):
    masked = redact(text)
    assert "[street address]" in masked
    street = expected.split(",")[0].split()[1]  # a street word, e.g. "Cedar"
    assert street not in masked and find_address(masked) is None


def test_street_line_without_city_counts_for_routing_and_is_masked():
    text = "I moved to 12 Test Street last week"
    assert has_street_address(text) and find_address(text) is None
    assert mask_addresses(text) == "I moved to [street address] last week"


@pytest.mark.parametrize("text", ["I have 2 kids and live near the park", "ticket #4521 is about my laptop"])
def test_ordinary_sentences_are_not_street_addresses(text):
    assert not has_street_address(text) and mask_addresses(text) == text
