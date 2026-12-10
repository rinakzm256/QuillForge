"""Editorial feedback templates and thematic genre lexicons for SimulatedJudge."""

from __future__ import annotations

from typing import Dict, Set

__all__ = ["GENRE_FEEDBACK", "GENRE_LEXICON"]

GENRE_FEEDBACK: Dict[str, Dict[str, str]] = {
    "Sci-Fi": {
        "S": "Mind-bending speculative fiction! {publisher} loved the vivid worldbuilding and technical authenticity.",
        "A": "Strong sci-fi premise. The futuristic tone and pacing kept the readers hooked.",
        "B": "Solid hard/soft sci-fi draft, though some high-concept elements needed extra grounding.",
        "C": "Accepted, but {publisher} notes the sci-fi tropes felt a bit formulaic.",
    },
    "Fantasy": {
        "S": "Spellbinding narrative! {publisher} praised the mythical depth and immersive lore.",
        "A": "Rich fantasy draft with compelling character stakes and crisp magical logic.",
        "B": "Good fantasy story, though the middle act lost a bit of momentum.",
        "C": "Accepted with edits—the lore exposition bogged down the story's main focus.",
    },
    "Horror": {
        "S": "Chilling perfection! {publisher} loved the suffocating tension and dread.",
        "A": "Deeply unsettling draft. Excellent atmospheric build-up and payoff.",
        "B": "Creepy narrative, though the climax felt slightly rushed.",
        "C": "Accepted, but the scares lacked punch due to length mismatches.",
    },
    "Romance": {
        "S": "Heartwarming and electric! {publisher} adored the character chemistry and emotional arc.",
        "A": "Charming romance draft with strong emotional resonance and clean dialogue.",
        "B": "Sweet story, though the romantic tension could use more build-up.",
        "C": "Accepted with edits—the resolution felt a bit abrupt.",
    },
    "Mystery": {
        "S": "Brilliant detective work! {publisher} praised the clever clues and satisfying reveal.",
        "A": "Engaging mystery with sharp pacing and tight investigative logic.",
        "B": "Good whodunit, though a few clues were slightly too obvious.",
        "C": "Accepted, but the resolution felt under-supported by earlier scenes.",
    },
    "Comedy": {
        "S": "Hilarious manuscript! {publisher} reported the editorial team was laughing out loud.",
        "A": "Witty and energetic piece with great comedic timing.",
        "B": "Fun draft, though a couple of jokes didn't quite land.",
        "C": "Accepted, though the humor felt a bit forced in places.",
    },
    "News": {
        "S": "Hard-hitting journalism! {publisher} praised the crisp reporting and objective depth.",
        "A": "Solid reportage with clear facts, sharp structure, and engaging commentary.",
        "B": "Decent news brief, though it read slightly more like opinion than news.",
        "C": "Accepted, but required editorial tightening for newsroom standards.",
    },
    "Default": {
        "S": "Outstanding submission! {publisher} praised the narrative pace and overall execution.",
        "A": "Excellent manuscript. Satisfied the target requirements with strong quality.",
        "B": "Solid draft accepted by {publisher}. Good execution with minor formatting notes.",
        "C": "Accepted with edits. Word count or tone fell slightly out of optimal bounds.",
    },
}

GENRE_LEXICON: Dict[str, Set[str]] = {
    "Sci-Fi": {
        "space", "alien", "technology", "quantum", "star", "ship", "laser",
        "future", "cyber", "planet", "galaxy", "orbit", "system", "science",
    },
    "Fantasy": {
        "magic", "sword", "dragon", "king", "queen", "spell", "realm",
        "curse", "knight", "blood", "god", "myth", "darkness", "light",
    },
    "Horror": {
        "blood", "dark", "fear", "night", "dead", "shadow", "terror",
        "cold", "scream", "ghost", "creepy", "kill", "monster", "fright",
    },
    "Romance": {
        "love", "heart", "kiss", "eyes", "touch", "smile", "warm",
        "together", "passion", "feel", "hold", "sweet", "gentle", "forever",
    },
    "Mystery": {
        "clue", "detect", "murder", "secret", "hide", "find", "who",
        "shadow", "truth", "lie", "solve", "case", "investigate", "motive",
    },
    "Comedy": {
        "laugh", "joke", "funny", "smile", "crazy", "ridiculous", "silly",
        "hilarious", "stupid", "prank", "giggle", "absurd", "chuckle",
    },
    "News": {
        "report", "today", "official", "state", "announce", "public", "source",
        "event", "fact", "inform", "issue", "record", "update", "local",
    },
}