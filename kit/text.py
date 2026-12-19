"""Small text helpers shared by the wording checks, the name swap and the report."""
from __future__ import annotations

import unicodedata

_PLAIN = str.maketrans({
    "\u2019": "'", "\u2018": "'", "\u02bc": "'", "`": "'", "\u00b4": "'",
    "\u00f8": "o", "\u0142": "l", "\u0111": "d", "\u0131": "i",
})


def fold(text: str) -> tuple[str, list[int]]:
    """Lowercase text, drop accents and straighten quotes.

    Also returns, for every character of the result, its position in the original text.
    """
    out: list[str] = []
    positions: list[int] = []
    for index, char in enumerate(text):
        plain = char.translate(_PLAIN)
        for piece in unicodedata.normalize("NFKD", plain).casefold().translate(_PLAIN):
            # Combining marks are accents; "Cf" characters are invisible (zero-width space and so on).
            if unicodedata.combining(piece) or unicodedata.category(piece) == "Cf":
                continue
            out.append(piece)
            positions.append(index)
    return "".join(out), positions


def one_line(value: object, limit: int = 220) -> str:
    """Make outside text safe to print: one line, no control characters, limited length.

    Without this, a line break in a company name or a scorer's reason could
    print something that looks like a section of the report.
    """
    text = "".join(" " if unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") else c for c in str(value))
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3] + "..."
