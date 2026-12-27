"""What leaves the helpdesk for the model: the least the task needs.

The model never gets the sender's name, title or location; it gets their employee
ID, and the agent reads a record field only through get_record. Personal details
in the message itself are masked before any model call. Code that acts on them
(the address workflow) reads the original message, never this masked copy.
"""

from __future__ import annotations

import re

from ..addresses import mask_addresses

MASKS: list[tuple[str, re.Pattern]] = [
    ("[email]", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("[id number]", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("[phone number]", re.compile(r"(?<!\w)(?:\+?1[ .-]?)?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}\b")),
    ("[account number]", re.compile(r"\b\d(?:[ ]?\d){7,}\b")),  # bank, routing or card numbers
]


def personal_details(text: str, public: str = "") -> list[str]:
    """The kinds of personal detail in a text, by label, never the detail itself.
    Anything that also appears in `public` (the policies) is allowed."""
    text = re.sub(r"\S+://\S+", "", text)  # ticket links hold long numbers
    found = ["[street address]"] if mask_addresses(text) != text else []
    return found + [label for label, rx in MASKS if any(m.group(0) not in public for m in rx.finditer(text))]


def redact(text: str) -> str:
    # Street addresses first, with the same definition the address workflow parses,
    # so any address the workflow could act on is masked before the model sees it.
    text = mask_addresses(text)
    for label, rx in MASKS:
        text = rx.sub(label, text)
    return text
