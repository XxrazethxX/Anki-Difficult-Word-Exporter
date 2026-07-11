from __future__ import annotations

import html
import re


_BR_RE = re.compile(r"<\s*br\s*/?\s*>", re.IGNORECASE)
_BLOCK_CLOSE_RE = re.compile(r"</\s*(div|p|li|tr|h[1-6])\s*>", re.IGNORECASE)
_SOUND_RE = re.compile(r"\[sound:[^\]]+\]", re.IGNORECASE)
_IMG_RE = re.compile(r"<\s*img\b[^>]*>", re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"[ \t\r\n\f\v]+")


def clean_field(value: str | None) -> str:
    if not value:
        return ""
    text = str(value)
    text = _SOUND_RE.sub(" ", text)
    text = _BR_RE.sub(" ", text)
    text = _BLOCK_CLOSE_RE.sub(" ", text)
    text = _IMG_RE.sub(" ", text)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = text.replace("\xa0", " ")
    text = _WHITESPACE_RE.sub(" ", text)
    return text.strip()


def is_rtl_text(text: str) -> bool:
    for char in text:
        codepoint = ord(char)
        if (
            0x0590 <= codepoint <= 0x08FF
            or 0xFB1D <= codepoint <= 0xFDFF
            or 0xFE70 <= codepoint <= 0xFEFF
        ):
            return True
    return False

