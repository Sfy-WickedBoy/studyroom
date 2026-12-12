"""Find real passages and headings for previews and study tasks without generating text."""

import re
from dataclasses import dataclass

from .classify import GLOSSARY, course_aliases

HEADINGS = re.compile(
    r"^(?:#{1,6}\s+\S|第\s*[\d零一二三四五六七八九十百千万]+\s*[章讲课单元节类部分篇周]"
    r"|[一二三四五六七八九十]+[、.．]|\d+(?:\.\d+){1,3}\s+\S|\d{2}\s+\D"
    r"|(?:chapter|unit|section|part|lesson|lecture|week|module|exercise)\s*\d+"
    r"|\[(?:专题|重点|考点)|【(?:专题|重点|考点|例题)|(?:专题|考点|例题)\s*[\d一二三四五六七八九十]+)",
    re.I,
)
TERMS = tuple(dict.fromkeys(t for _, group in GLOSSARY for t in group))


@dataclass(frozen=True)
class Passage:
    title: str
    text: str


def sections(body: str, limit=24) -> list[Passage]:
    headings = []
    seen = set()
    for match in re.finditer(r"^[^\n]+", body, re.MULTILINE):
        title = match[0].strip()
        if not 3 <= len(title) <= 60 or not HEADINGS.match(title):
            continue
        title = title.lstrip("#").strip()
        if title in seen or len(title) < 2:
            continue
        headings.append((match.start(), match.end(), title))
        seen.add(title)
        if len(headings) >= limit + 1:
            break
    return [
        Passage(
            name, body[end : headings[i + 1][0] if i + 1 < len(headings) else len(body)].strip()
        )
        for i, (_, end, name) in enumerate(headings[:limit])
    ]


def concepts(body: str, subject: str = "", limit=8) -> list[str]:
    """Count literal concepts, prioritizing the current course. Never invent headings."""
    _, course_terms = course_aliases(subject) if subject else ([], ())
    terms = course_terms or TERMS
    norm = body.casefold()
    hits = []
    for term in terms:
        key = term.casefold()
        if key.isascii() and len(key) <= 4:
            matches = list(re.finditer(rf"(?<![a-z]){re.escape(key)}(?![a-z])", norm))
            if matches:
                hits.append((len(matches), matches[0].start(), term))
        elif key in norm:
            hits.append((norm.count(key), norm.index(key), term))
    selected = []
    for _, _, term in sorted(hits, key=lambda match: (-match[0], match[1], -len(match[2]))):
        if any(term in saved or saved in term for saved in selected):
            continue
        selected.append(term)
        if len(selected) == limit:
            break
    return selected
