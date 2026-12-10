"""Deterministic QA manuscript generator for testing EditorView and SimulatedJudge."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

__all__ = ["GENRE_LEXICONS", "BASE_WORDS", "generate_debug_manuscript"]

GENRE_LEXICONS: Dict[str, List[str]] = {
    "Sci-Fi": [
        "space", "alien", "technology", "quantum", "star", "ship", "laser",
        "future", "cyber", "planet", "galaxy", "orbit", "system", "science",
    ],
    "Fantasy": [
        "magic", "sword", "dragon", "king", "queen", "spell", "realm",
        "curse", "knight", "blood", "god", "myth", "darkness", "light",
    ],
    "Horror": [
        "blood", "dark", "fear", "night", "dead", "shadow", "terror",
        "cold", "scream", "ghost", "creepy", "kill", "monster", "fright",
    ],
    "Romance": [
        "love", "heart", "kiss", "eyes", "touch", "smile", "warm",
        "together", "passion", "feel", "hold", "sweet", "gentle", "forever",
    ],
    "Mystery": [
        "clue", "detect", "murder", "secret", "hide", "find", "who",
        "shadow", "truth", "lie", "solve", "case", "investigate", "motive",
    ],
    "Comedy": [
        "laugh", "joke", "funny", "smile", "crazy", "ridiculous", "silly",
        "hilarious", "stupid", "prank", "giggle", "absurd", "chuckle",
    ],
    "News": [
        "report", "today", "official", "state", "announce", "public", "source",
        "event", "fact", "inform", "issue", "record", "update", "local",
    ],
}

BASE_WORDS: List[str] = [
    "time", "person", "year", "way", "day", "thing", "man", "world", "life", "hand",
    "part", "child", "eye", "woman", "place", "work", "week", "case", "point", "company",
    "number", "group", "problem", "fact", "house", "night", "water", "room", "mother", "area",
    "money", "story", "month", "right", "study", "book", "job", "word", "business", "issue",
    "side", "kind", "head", "service", "friend", "father", "power", "hour", "game", "line",
    "end", "member", "law", "car", "city", "community", "name", "five", "once", "white",
    "least", "road", "form", "action", "change", "ground", "order", "mind", "foot", "court",
    "value", "state", "office", "door", "health", "art", "war", "history", "party", "result",
    "system", "force", "idea", "type", "rule", "voice", "market", "matter", "table", "level",
]


def _build_patterned_sentences(words: List[str], pattern_lengths: List[int]) -> str:
    """Formats a flat word list into capitalized sentences cycling through ``pattern_lengths``."""
    sentences: List[str] = []
    word_idx = 0
    total_words = len(words)
    pattern_idx = 0

    while word_idx < total_words:
        sentence_len = pattern_lengths[pattern_idx % len(pattern_lengths)]
        pattern_idx += 1
        chunk = words[word_idx : min(total_words, word_idx + sentence_len)]
        word_idx += sentence_len
        if chunk:
            sentences.append(" ".join(chunk).capitalize() + ".")

    return " ".join(sentences)


def generate_debug_manuscript(
    contract: Optional[Dict[str, Any]] = None,
    quality: str = "sub-par",
) -> str:
    """Generates a deterministic test manuscript matching contract word and genre rules."""
    target_words = 300
    boost_keywords: List[str] = []
    genre = "Sci-Fi"

    if contract:
        rules = contract.get("rules", contract)
        target_words = rules.get("words", rules.get("min_words", 300))
        boost_keywords = [
            kw.lower() for kw in rules.get("boost_keywords", rules.get("keywords", []))
        ]
        genre = str(contract.get("genre", "Sci-Fi")).split("/")[0].strip()

    genre_words = GENRE_LEXICONS.get(genre, ["story", "world", "write", "paper"])

    if quality == "great":
        words: List[str] = list(boost_keywords)
        for _ in range(8):
            words.extend(genre_words)

        needed = target_words - len(words)
        for idx in range(max(0, needed)):
            words.append(BASE_WORDS[idx % len(BASE_WORDS)])

        return _build_patterned_sentences(words, [4, 20, 6, 24, 5, 18, 7, 22])

    if quality == "average":
        words = []
        if boost_keywords:
            words.append(boost_keywords[0])
        words.extend(genre_words[:2])

        pool = BASE_WORDS[:50]
        needed = target_words - len(words)
        for idx in range(max(0, needed)):
            words.append(pool[idx % len(pool)])

        return _build_patterned_sentences(words, [8, 16, 10, 18, 9, 15])

    pool = BASE_WORDS[:85]
    words = [pool[idx % len(pool)] for idx in range(target_words)]
    sentences = [
        " ".join(words[idx : idx + 8]).capitalize() + "."
        for idx in range(0, target_words, 8)
    ]
    return " ".join(sentences)