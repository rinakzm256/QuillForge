"""Deterministic QA manuscript generator for testing `EditorView` and `SimulatedJudge`.

`debug_autofill.py` synthesizes repeatable test drafts across three quality presets
(`"great"`, `"average"`, and `"sub-par"`) tailored to an active contract's word target,
genre lexicon, and boost keywords. This allows rapid verification of word-wrapping,
scrolling, and grading thresholds without manual typing.

EventBus Subscriptions / Emissions:
    None (pure text-generation utility invoked by `EditorView._on_debug_autofill`).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

__all__ = ["GENRE_LEXICONS", "BASE_WORDS", "generate_debug_manuscript"]


# ======================================================================
# Genre Lexicons & Neutral Vocabulary Pools
# ======================================================================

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


# ======================================================================
# Sentence Assembly & Quality-Tier Manuscript Synthesis
# ======================================================================


def _build_patterned_sentences(words: List[str], pattern_lengths: List[int]) -> str:
    """Formats a flat word list into capitalized sentences cycling through `pattern_lengths`.

    Varying sentence lengths across short and long clauses mimics natural prose rhythm
    when testing sentence-variance heuristics and line wrapping.

    Args:
        words: Ordered sequence of lowercase tokens to group into sentences.
        pattern_lengths: Repeating cycle of target word counts per sentence.

    Returns:
        Single space-joined paragraph string with capitalized sentences ending in periods.
    """
    sentences: List[str] = []
    word_idx = 0
    total_w = len(words)
    p_idx = 0

    while word_idx < total_w:
        slen = pattern_lengths[p_idx % len(pattern_lengths)]
        p_idx += 1
        chunk = words[word_idx : min(total_w, word_idx + slen)]
        word_idx += slen
        if chunk:
            sentences.append(" ".join(chunk).capitalize() + ".")

    return " ".join(sentences)


def generate_debug_manuscript(
    contract: Optional[Dict[str, Any]] = None,
    quality: str = "sub-par",
) -> str:
    """Generates a deterministic test manuscript matching contract word and genre rules.

    Quality Tiers:
        * `"great"`: Includes all `boost_keywords`, repeats the genre lexicon 8x, fills
          remaining length from the full `BASE_WORDS` pool, and alternates short/long
          sentences (`[4, 20, 6, 24, 5, 18, 7, 22]`).
        * `"average"`: Includes at most one boost keyword and two genre words, draws
          filler from the first 50 `BASE_WORDS`, and uses moderate sentence variation.
        * `"sub-par"` (default fallback): Uses zero keywords or genre vocabulary and
          emits uniform 8-word sentences from the first 85 `BASE_WORDS`.

    Args:
        contract: Optional active contract payload defining `words`/`min_words`, `genre`,
            and `boost_keywords`/`keywords`. Defaults to a 300-word `"Sci-Fi"` target.
        quality: Desired simulation quality tier (`"great"`, `"average"`, or `"sub-par"`).

    Returns:
        Generated manuscript text meeting the contract's target word count.
    """
    target_words = 300
    boost_keywords: List[str] = []
    genre = "Sci-Fi"

    if contract:
        rules = contract.get("rules", contract)
        target_words = rules.get("words", rules.get("min_words", 300))
        boost_keywords = [
            k.lower() for k in rules.get("boost_keywords", rules.get("keywords", []))
        ]
        genre = str(contract.get("genre", "Sci-Fi")).split("/")[0].strip()

    genre_words = GENRE_LEXICONS.get(genre, ["story", "world", "write", "paper"])

    if quality == "great":
        words: List[str] = list(boost_keywords)
        for _ in range(8):
            words.extend(genre_words)

        needed = target_words - len(words)
        for i in range(max(0, needed)):
            words.append(BASE_WORDS[i % len(BASE_WORDS)])

        return _build_patterned_sentences(words, [4, 20, 6, 24, 5, 18, 7, 22])

    if quality == "average":
        words = []
        if boost_keywords:
            words.append(boost_keywords[0])
        words.extend(genre_words[:2])

        pool = BASE_WORDS[:50]
        needed = target_words - len(words)
        for i in range(max(0, needed)):
            words.append(pool[i % len(pool)])

        return _build_patterned_sentences(words, [8, 16, 10, 18, 9, 15])

    # Default / "sub-par": uniform 8-word sentences with zero genre or keyword alignment
    pool = BASE_WORDS[:85]
    words = [pool[i % len(pool)] for i in range(target_words)]
    sentences = [
        " ".join(words[i : i + 8]).capitalize() + "."
        for i in range(0, target_words, 8)
    ]
    return " ".join(sentences)