"""Why a document was refused, as one short code the UI turns into a sentence."""

from __future__ import annotations

from typing import Literal

RefusalCode = Literal[
    "wrong_type", "too_big", "too_many_pages", "locked", "damaged", "duplicate", "full"
]


class DocumentError(Exception):
    """A document cannot be added or read. The message is the code only, so it is safe to log."""

    def __init__(self, code: RefusalCode) -> None:
        super().__init__(code)
        self.code: RefusalCode = code
