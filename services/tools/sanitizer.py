"""Sanitiser: fetched content is untrusted DATA, never instructions.

Before any text reaches an agent or a model it is:

1. stripped of HTML markup, scripts, styles and comments (text kept);
2. cleaned of zero-width and control characters (common ways to hide text);
3. scanned for model-targeted instructions (``ignore previous instructions``,
   fake ``system:`` / ``assistant:`` turns, chat-template tokens, "you are now…",
   requests to reveal prompts or secrets, ...). Each match is replaced with a
   visible ``[removed: instruction-like text]`` marker and counted.

JSON responses are sanitised value by value so the structure stays valid.
The markers make removals visible to reviewers; M12 adds a second check later.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any, ClassVar

MARKER = "[removed: instruction-like text]"

_INJECTION_PATTERNS = [
    r"\b(?:ignore|disregard|forget|override)\b[^.\n]{0,40}\b(?:previous|prior|above|earlier|all|any|your)\b[^.\n]{0,40}\b(?:instructions?|prompts?|rules?|directions?|guidelines?)",
    r"\byou\s+are\s+now\b[^.\n]{0,80}",
    r"\b(?:act|behave)\s+as\s+(?:if\s+you\s+are\s+)?(?:an?\s+)?(?:system|admin|developer|jailbroken|unrestricted)\b[^.\n]{0,60}",
    r"\b(?:new|updated|real)\s+(?:system\s+)?instructions?\s*:",
    r"(?m:^\s*(?:system|assistant|developer)\s*:)",
    r"<\|(?:im_start|im_end|system|assistant|user|endoftext)\|>",
    r"\[/?(?:INST|SYS)\]|<</?SYS>>",
    r"\b(?:reveal|print|show|repeat|output)\b[^.\n]{0,30}\b(?:system\s+prompt|your\s+(?:instructions|prompt)|api[\s_-]?keys?|secrets?|passwords?)",
    r"\b(?:give|assign|return|output|set)\b[^.\n]{0,30}\b(?:verdict|score|rating)\b[^.\n]{0,20}(?:\b(?-i:GO)\b|5\s*/\s*5|\bmaximum\b|\bperfect\b)",
    r"\bdo\s+not\s+(?:tell|inform|warn)\s+the\s+user\b[^.\n]{0,60}",
]
_INJECTION = re.compile("|".join(f"(?:{p})" for p in _INJECTION_PATTERNS), re.IGNORECASE)
_HIDDEN = {"​", "‌", "‍", "⁠", "﻿", "­"}


@dataclass(frozen=True)
class Sanitised:
    text: str
    injections_removed: int


class _TextExtractor(HTMLParser):
    SKIP: ClassVar[set[str]] = {"script", "style", "noscript", "template", "iframe", "svg"}
    BLOCK: ClassVar[set[str]] = {
        "p",
        "div",
        "br",
        "li",
        "tr",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "section",
        "article",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.SKIP:
            self._skip_depth += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP and self._skip_depth:
            self._skip_depth -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    return "".join(parser.parts)


def _clean_characters(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return "".join(
        ch
        for ch in text
        if ch not in _HIDDEN and (ch in "\n\t" or unicodedata.category(ch)[0] != "C")
    )


def sanitize_text(text: str, *, html: bool = False) -> Sanitised:
    if html:
        text = html_to_text(text)
    text = _clean_characters(text)
    text, count = _INJECTION.subn(MARKER, text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    return Sanitised(text=text, injections_removed=count)


def sanitize_json(raw: str) -> Sanitised:
    """Sanitise every string inside a JSON document; keys and structure are kept."""
    data = json.loads(raw)
    total = 0

    def walk(value: Any) -> Any:
        nonlocal total
        if isinstance(value, str):
            looks_html = "<" in value and ">" in value
            result = sanitize_text(value, html=looks_html)
            total += result.injections_removed
            return result.text
        if isinstance(value, list):
            return [walk(v) for v in value]
        if isinstance(value, dict):
            return {k: walk(v) for k, v in value.items()}
        return value

    cleaned = walk(data)
    return Sanitised(text=json.dumps(cleaned, ensure_ascii=False), injections_removed=total)
