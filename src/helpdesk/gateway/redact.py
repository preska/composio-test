"""What leaves the helpdesk for the model: the least the task needs.

The model never gets the sender's name, title or location; it gets their employee
ID, and the agent reads a record field only through get_record. Personal details
in the message itself are masked before any model call. Code that acts on them
(the address workflow) reads the original message, never this masked copy.
"""

from __future__ import annotations

import re

_SUFFIX = (
    r"St|Street|Ave|Avenue|Rd|Road|Blvd|Boulevard|Dr|Drive|Way|Pl|Place|Ct|Court|Ln|Lane|Pkwy|Parkway|Ter|Terrace"
)
MASKS: list[tuple[str, re.Pattern]] = [
    ("[email]", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    # "12 Test Street, Apt 4, Portland, OR 97201": number, street, then city, state and ZIP if present
    (
        "[street address]",
        re.compile(
            rf"\b\d{{1,6}}\s+(?:[A-Z][\w'.-]*\s+){{1,4}}(?:{_SUFFIX})\b\.?"
            r"(?:,?\s*(?:Apt|Unit|Suite|#)\s*[\w-]+)?"
            r"(?:,\s*[A-Z][A-Za-z .'-]+)?(?:,?\s*[A-Z]{2})?(?:\s+\d{5}(?:-\d{4})?)?"
        ),
    ),
    ("[id number]", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("[phone number]", re.compile(r"(?<!\w)(?:\+?1[ .-]?)?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}\b")),
    ("[account number]", re.compile(r"\b\d(?:[ ]?\d){7,}\b")),  # bank, routing or card numbers
]


def redact(text: str) -> str:
    for label, rx in MASKS:
        text = rx.sub(label, text)
    return text
