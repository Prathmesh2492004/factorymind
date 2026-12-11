"""Markdown -> retrieval chunks.

Documents are split on headings so each chunk is one self-contained section
("Failure Modes > Bearing wear"). The heading breadcrumb is kept with the chunk:
it is shown in search results and boosts keyword matches.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MAX_CHARS = 1200      # longer sections are split on paragraph boundaries
TARGET_CHARS = 800
CHUNKER_VERSION = "2"  # bump to force re-indexing when chunking rules change

_HEADING = re.compile(r"^(#{1,4})\s+(.*\S)\s*$")
# List items, table rows, quotes and "Label:" lines (Symptoms:, Corrective action:) start their own line.
_BLOCK_LINE = re.compile(r"^\s*(?:[-*]\s|\d+\.\s|\||>|[A-Z][A-Za-z ()/]{2,30}:\s)")


def unwrap(text: str) -> str:
    """Join hard-wrapped prose lines into one line per paragraph; keep lists and tables as they are."""
    out: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if (out and stripped and out[-1].strip() and not _BLOCK_LINE.match(line)
                and not out[-1].lstrip().startswith("|")):
            out[-1] = out[-1].rstrip() + " " + stripped
        else:
            out.append(line.rstrip())
    return "\n".join(out)


@dataclass
class ParsedDoc:
    meta: dict[str, str]
    body: str


@dataclass
class Chunk:
    heading: str
    content: str


def parse_front_matter(text: str) -> ParsedDoc:
    meta: dict[str, str] = {}
    text = text.lstrip("﻿")
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            for line in text[3:end].strip().splitlines():
                if ":" in line:
                    key, value = line.split(":", 1)
                    meta[key.strip()] = value.strip().strip('"').strip("'")
            text = text[end + 4:]
    return ParsedDoc(meta, text)


def _split_long(text: str) -> list[str]:
    if len(text) <= MAX_CHARS:
        return [text]
    parts, current = [], ""
    for para in re.split(r"\n\s*\n", text):
        if current and len(current) + len(para) > TARGET_CHARS:
            parts.append(current.strip())
            current = ""
        current += para + "\n\n"
    if current.strip():
        parts.append(current.strip())
    return parts


def chunk_markdown(body: str) -> list[Chunk]:
    chunks: list[Chunk] = []
    stack: list[tuple[int, str]] = []    # (level, title) of the current heading path
    lines: list[str] = []
    seen_heading = False

    def flush() -> None:
        text = unwrap("\n".join(lines)).strip()
        lines.clear()
        if not text or not stack:
            return
        # Drop the document title (H1) from the breadcrumb: it is stored on the document.
        path = [title for level, title in stack if level > 1] or [stack[0][1]]
        heading = " > ".join(path)
        for part in _split_long(text):
            chunks.append(Chunk(heading, part))

    for line in body.splitlines():
        m = _HEADING.match(line)
        if m:
            flush()
            seen_heading = True
            level = len(m.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, m.group(2)))
        elif seen_heading:          # text before the first heading (disclaimer) is skipped
            lines.append(line)
    flush()
    return chunks
