"""Procedural manuscript evaluation engine for QuillForge writing contracts.

Single Responsibility:
    Grades player-submitted manuscript text against a contract's target word
    count, boost keywords, structural readability (ARI), sentence-length pacing
    variance, and thematic genre lexicon, then applies active community project
    perks from ``ProjectCatalog`` to compute final grade, payout, and editorial
    feedback.

Architecture & Coupling:
    - Stateless evaluation interface ``evaluate(text, contract) -> (payout, grade, feedback)``.
    - Optionally binds a ``SaveManager`` / ``ProjectCatalog`` instance (either at
      construction or via ``set_save_manager()``) to query live completed project
      perks without coupling directly to SQLite internals.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

try:
    from .projects import ProjectCatalog
except ImportError:  # pragma: no cover - fallback when executed with root on sys.path
    from modules.projects import ProjectCatalog  # type: ignore

__all__ = ["GENRE_FEEDBACK", "GENRE_LEXICON", "SimulatedJudge"]

# Pre-compiled Regex patterns for fast word, sentence, and whitespace extraction
WORD_PATTERN = re.compile(r"\b\w+\b")
SENTENCE_PATTERN = re.compile(r"[.!?]+")
WHITESPACE_PATTERN = re.compile(r"\s+")

# Module-level editorial feedback templates by genre and letter grade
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

# Thematic micro-dictionaries for contextual genre judging
GENRE_LEXICON: Dict[str, set[str]] = {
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


class SimulatedJudge:
    """Evaluates manuscripts procedurally using structural pacing, readability indexes,
    thematic lexicons, and active community project perks.
    """

    def __init__(
        self,
        save_manager: Optional[Any] = None,
        project_catalog: Optional[ProjectCatalog] = None,
    ) -> None:
        """Initializes the judge with optional ``SaveManager`` / ``ProjectCatalog`` perk hooks.

        Args:
            save_manager: Optional ``SaveManager`` instance used to resolve completed
                community project perks.
            project_catalog: Optional shared ``ProjectCatalog`` service instance.
        """
        self.save_manager: Optional[Any] = save_manager
        self.project_catalog: Optional[ProjectCatalog] = project_catalog or (
            ProjectCatalog(save_manager) if save_manager is not None else None
        )

    def set_save_manager(
        self,
        save_manager: Optional[Any],
        project_catalog: Optional[ProjectCatalog] = None,
    ) -> None:
        """Attaches or updates ``SaveManager`` / ``ProjectCatalog`` for live perk calculation."""
        self.save_manager = save_manager
        if project_catalog is not None:
            self.project_catalog = project_catalog
        elif save_manager is not None:
            self.project_catalog = ProjectCatalog(save_manager)
        else:
            self.project_catalog = None

    def _get_active_perks(self, genre: str) -> Tuple[float, float, int, float, float]:
        """Resolves active community project bonuses for the given contract genre.

        Args:
            genre: Primary contract genre string.

        Returns:
            Tuple ``(score_multiplier, payout_multiplier, flat_royalty_bonus,
            keyword_bonus, word_count_bonus)``.
        """
        if self.project_catalog is None:
            return 1.0, 1.0, 0, 0.0, 0.0

        raw_score_bonus = float(self.project_catalog.get_score_multiplier_bonus())
        score_mult = (
            raw_score_bonus
            if raw_score_bonus >= 1.0
            else (1.0 + max(0.0, raw_score_bonus))
        )

        raw_pay_mult = float(self.project_catalog.get_genre_pay_multiplier(genre))
        pay_mult = (
            raw_pay_mult
            if raw_pay_mult >= 1.0
            else (1.0 + max(0.0, raw_pay_mult))
        )

        royalty_bonus = max(0, int(self.project_catalog.get_royalty_bonus()))
        keyword_bonus = max(
            0.0,
            float(
                self.project_catalog.get_keyword_bonus()
                if hasattr(self.project_catalog, "get_keyword_bonus")
                else 0.0
            ),
        )
        wc_bonus = max(
            0.0,
            float(
                self.project_catalog.get_word_count_bonus()
                if hasattr(self.project_catalog, "get_word_count_bonus")
                else 0.0
            ),
        )
        return score_mult, pay_mult, royalty_bonus, keyword_bonus, wc_bonus

    def evaluate(self, text: str, contract: Dict[str, Any]) -> Tuple[int, str, str]:
        """Grades ``text`` against ``contract`` and returns ``(payout, grade, feedback)``."""
        if not contract:
            return 0, "F", "No active contract found for evaluation."

        # 1. Base Parsing
        clean_words = WORD_PATTERN.findall(text.lower())
        word_count = len(clean_words)

        rules = contract.get("rules", contract)
        target_words = rules.get("words", rules.get("min_words", 300))
        base_pay = contract.get("pay", contract.get("base_pay", 50))
        publisher = contract.get("publisher", "The Publisher")
        genre = str(contract.get("genre", "General")).split("/")[0].strip()

        if word_count == 0:
            return (
                0,
                "F",
                f"{publisher} rejected the submission: The manuscript was completely empty.",
            )

        wc_ratio = word_count / float(target_words)
        if wc_ratio < 0.5:
            return (
                0,
                "F",
                f"Rejected by {publisher}: Manuscript length ({word_count}w) fell far short of target ({target_words}w).",
            )

        # Resolve active community project perks
        (
            perk_score_mult,
            perk_pay_mult,
            perk_royalty,
            perk_keyword_bonus,
            perk_wc_bonus,
        ) = self._get_active_perks(genre)

        # 2. Structural Metrics
        sentences = [s.strip() for s in SENTENCE_PATTERN.split(text) if s.strip()]
        num_sentences = max(1, len(sentences))
        num_chars = len(WHITESPACE_PATTERN.sub("", text))
        unique_words = set(clean_words)
        vocab_ratio = len(unique_words) / word_count if word_count > 0 else 0.0

        # Base Score starts from vocabulary diversity
        score = 0.4 + (vocab_ratio * 0.4)

        # 3. Required / Boost Keywords Bonus
        boost_keywords = rules.get("boost_keywords", rules.get("keywords", []))
        matched_kw = 0
        if boost_keywords:
            matched_kw = sum(1 for kw in boost_keywords if kw.lower() in clean_words)
            kw_weight = 0.3 + perk_keyword_bonus
            score += (matched_kw / float(len(boost_keywords))) * kw_weight

        # 4. Automated Readability Index (ARI) Multiplier
        # ARI = 4.71 * (chars/words) + 0.5 * (words/sentences) - 21.43
        ari = 4.71 * (num_chars / word_count) + 0.5 * (word_count / num_sentences) - 21.43
        ari_multiplier = 1.0
        # Optimal fiction reading level sits between 6 (Middle School) and 12 (High School)
        if 6 <= ari <= 14:
            ari_multiplier = 1.15
        elif ari < 3 or ari > 20:  # Gibberish, single letter spam, or unbroken massive text walls
            ari_multiplier = 0.7

        # 5. Pacing Multiplier (Sentence Length Variance)
        # Good pacing varies sentence lengths. Monotonous writing uses exact same sentence lengths.
        pacing_multiplier = 1.0
        if num_sentences > 2:
            sentence_lengths = [len(WORD_PATTERN.findall(s)) for s in sentences]
            avg_len = sum(sentence_lengths) / num_sentences
            variance = sum(abs(l - avg_len) for l in sentence_lengths) / num_sentences

            if variance > 4.0:
                pacing_multiplier = 1.15  # Dynamic, flowing text
            elif variance < 1.0:
                pacing_multiplier = 0.8   # Robotic, monotonous text
        else:
            pacing_multiplier = 0.8  # Penalize giant unbroken paragraphs

        # 6. Thematic Genre Alignment Multiplier
        genre_multiplier = 1.0
        genre_words = GENRE_LEXICON.get(genre, set())
        if genre_words:
            genre_hits = sum(1 for w in clean_words if w in genre_words)
            expected_hits = max(1.0, word_count / 80.0)  # Expect ~1 thematic word every 80 words
            hit_ratio = genre_hits / expected_hits
            genre_multiplier = min(1.2, max(0.9, 0.9 + (hit_ratio * 0.15)))

        # 7. Word Count Target Multiplier
        wc_multiplier = 1.0
        wc_perk_applied = False
        if 0.9 <= wc_ratio <= 1.25:
            wc_multiplier = 1.2 + perk_wc_bonus
            wc_perk_applied = perk_wc_bonus > 0.0
        elif 1.25 < wc_ratio <= 1.5 and perk_wc_bonus > 0.0:
            wc_multiplier = 1.0 + (perk_wc_bonus * 0.5)
            wc_perk_applied = True
        elif wc_ratio < 0.8 or wc_ratio > 1.5:
            wc_multiplier = 0.75

        # Apply Multipliers
        score *= ari_multiplier
        score *= pacing_multiplier
        score *= genre_multiplier
        score *= wc_multiplier
        score *= perk_score_mult

        # 8. Determine Grade & Payout
        if score >= 1.35:
            grade = "S"
            grade_pay_mult = 1.5
        elif score >= 1.0:
            grade = "A"
            grade_pay_mult = 1.25
        elif score >= 0.7:
            grade = "B"
            grade_pay_mult = 1.0
        elif score >= 0.4:
            grade = "C"
            grade_pay_mult = 0.7
        else:
            return (
                0,
                "F",
                f"Rejected by {publisher}: Manuscript failed to meet minimum {genre} quality standards.",
            )

        payout = int(round(base_pay * grade_pay_mult * perk_pay_mult)) + perk_royalty

        # Fetch Genre-Specific Feedback String
        genre_dict = GENRE_FEEDBACK.get(genre, GENRE_FEEDBACK.get("Default", {}))
        default_dict = GENRE_FEEDBACK.get("Default", {})
        feedback_template = genre_dict.get(
            grade, default_dict.get(grade, "Evaluation complete.")
        )

        feedback = feedback_template.format(publisher=publisher)

        perk_notes: List[str] = []
        if perk_keyword_bonus > 0.0 and boost_keywords and matched_kw > 0:
            perk_notes.append(f"+{int(round(perk_keyword_bonus * 100))}% Keyword Bonus")
        if wc_perk_applied:
            perk_notes.append(f"+{int(round(perk_wc_bonus * 100))}% Word Count Bonus")
        if perk_score_mult > 1.0:
            perk_notes.append(f"+{int(round((perk_score_mult - 1.0) * 100))}% Critique Score")
        if perk_pay_mult > 1.0:
            perk_notes.append(f"+{int(round((perk_pay_mult - 1.0) * 100))}% Town Pay Bonus")
        if perk_royalty > 0:
            perk_notes.append(f"+${perk_royalty} Syndication Royalty")

        if perk_notes:
            feedback = f"{feedback}\n[Town Perks: {', '.join(perk_notes)}]"

        return payout, grade, feedback