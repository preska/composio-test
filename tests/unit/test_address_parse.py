"""The address parser accepts the forms employees actually type."""

import pytest

from helpdesk.workflows.address import ADDRESS


@pytest.mark.parametrize(
    "text,street,unit",
    [
        ("6769 Cedar Ln, Portland, OR 97214", "6769 Cedar Ln", None),
        ("12 Test Street, Portland, OR 97201", "12 Test Street", None),
        ("400 Oak Avenue, Apt 3, Austin, TX 78704", "400 Oak Avenue", ", Apt 3"),
        ("400 Oak Ave apt 3, Austin, TX 78704", "400 Oak Ave", " apt 3"),
    ],
)
def test_address_forms(text, street, unit):
    m = ADDRESS.search(text)
    assert m and m["street"] == street and m["unit"] == unit


def test_incomplete_address_is_not_parsed():
    assert ADDRESS.search("12 Test Street, Portland") is None
