"""Plate grammar validation (SDD 3.11 stage 6, FR-045).

Two layouts, normalised to Latin letters and digits:
- unified (Directive 1050/2025): 3 Latin letters + 4 digits, "ABC1234".
- legacy: the registration number on the lower line, an optional Latin letter + 5 digits
  ("A12345", "37065"). The service code, the Ge'ez labels and the "AA" region code on the upper
  line or at the sides are not part of the number; OCR often picks up a stray letter from them,
  so the number is extracted from the read rather than matched whole.
Patterns checked against 22 legacy plates in Addis Ababa footage (Bole Road, 2026).
TODO: confirm the unified pattern against real plate photos and the Directive text.
"""
from __future__ import annotations

import re

UNIFIED = re.compile(r"^[A-Z]{3}[0-9]{4}$")
LEGACY = re.compile(r"^[A-Z]?[0-9]{5}$")
_LEGACY_IN = re.compile(r"(?=([A-Z]?[0-9]{5}))")

# common OCR confusions used for repair: letter positions <-> digit positions
TO_DIGIT = {"O": "0", "D": "0", "Q": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "B": "8", "G": "6"}
TO_LETTER = {"0": "O", "1": "I", "2": "Z", "5": "S", "8": "B", "6": "G"}


def _clean(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def layout_of(text: str) -> str | None:
    if UNIFIED.match(text):
        return "unified"
    if LEGACY.match(text):
        return "legacy"
    return None


def repair_unified(text: str) -> str | None:
    """Fix letter/digit confusions by position. Returns a valid read or None."""
    t = _clean(text)
    if len(t) != 7:
        return None
    fixed = "".join(TO_LETTER.get(c, c) for c in t[:3]) + "".join(TO_DIGIT.get(c, c) for c in t[3:])
    return fixed if UNIFIED.match(fixed) else None


def extract_legacy(text: str) -> str | None:
    """Pull the legacy registration number out of a read that may carry stray code/region
    characters, e.g. "A31811A" -> "A31811", "2B23972" -> "B23972". Prefers a letter + 5 digits."""
    t = _clean(text)
    found = [m.group(1) for m in _LEGACY_IN.finditer(t)]
    if not found:
        return None
    with_letter = [f for f in found if f[0].isalpha()]
    return (with_letter or found)[0]


def validate(text: str) -> tuple[str, str | None, bool]:
    """Return (text, layout, partial)."""
    t = _clean(text)
    if layout_of(t):
        return t, layout_of(t), False
    # five digits in a row cannot be a unified plate (4 digits), so try legacy first
    order = (extract_legacy, repair_unified) if re.search(r"[0-9]{5}", t) else (repair_unified, extract_legacy)
    for fn in order:
        r = fn(t)
        if r:
            return r, ("legacy" if fn is extract_legacy else "unified"), False
    return t, None, True
