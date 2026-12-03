"""Candidate phrases for text entry, extracted from the user's own words.

Jev does not generate text, so code proposes every short phrase from the conversation and a Choice picks the
one to type. Nothing here knows any place name: it is word n-grams within clauses, with common request words
trimmed from the edges. Earlier turns stay in, so "the walk back" can still type the turn-1 place.
"""

from __future__ import annotations

import re

EDGE_STOPWORDS = {
    "i",
    "i'm",
    "im",
    "me",
    "my",
    "we",
    "us",
    "you",
    "the",
    "a",
    "an",
    "to",
    "at",
    "in",
    "of",
    "from",
    "and",
    "or",
    "on",
    "for",
    "with",
    "by",
    "near",
    "show",
    "give",
    "get",
    "take",
    "find",
    "directions",
    "direction",
    "walking",
    "walk",
    "route",
    "back",
    "change",
    "plans",
    "please",
    "now",
    "okay",
    "ok",
    "how",
    "do",
    "need",
    "that",
    "this",
    "is",
    "are",
    "be",
    "where",
    "started",
    "start",
    "go",
    "can",
    "could",
    "actually",
    "reverse",
    "there",
    "here",
    "it",
    "want",
    "let's",
    "lets",
    "then",
    "again",
}
CLAUSE_SPLIT = re.compile(r"[.,!?;:\n]+")
WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9'’&\-]*")


def extract_spans(turns: list[str], max_len: int = 6, limit: int = 120) -> list[tuple[str, int]]:
    """Returns [(phrase, turn_number)] in first-occurrence order, deduplicated case-insensitively."""
    seen: set[str] = set()
    out: list[tuple[str, int]] = []
    for t_i, text in enumerate(turns, start=1):
        for clause in CLAUSE_SPLIT.split(text):
            words = WORD.findall(clause)
            for i in range(len(words)):
                if words[i].lower() in EDGE_STOPWORDS:
                    continue
                for j in range(i, min(i + max_len, len(words))):
                    if words[j].lower() in EDGE_STOPWORDS:
                        continue
                    phrase = " ".join(words[i : j + 1])
                    key = phrase.lower()
                    if key not in seen:
                        seen.add(key)
                        out.append((phrase, t_i))
                        if len(out) >= limit:
                            return out
    return out
