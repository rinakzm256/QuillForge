"""Headless procedural manuscript evaluation engine for QuillForge contracts."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Dict, List, Optional, Tuple

from domain.evaluation.judge_data import GENRE_FEEDBACK, GENRE_LEXICON

try:
    from domain.projects.project_catalog import ProjectCatalog
except ImportError:  # pragma: no cover - allows standalone testing before catalog loads
    ProjectCatalog = None  # type: ignore

__all__ = [
    "GENRE_FEEDBACK",
    "GENRE_LEXICON",
    "EvaluationResult",
    "SimulatedJudge",
]

WORD_PATTERN = re.compile(r"\b\w+\b")
SENTENCE_PATTERN = re.compile(r"[.!?]+")
WHITESPACE_PATTERN = re.compile(r"\s+")


@dataclass(frozen=True)
class EvaluationResult:
    """Structured outcome produced by SimulatedJudge."""

    payout: int
    grade: str
    feedback: str
    passed: bool
    raw_score: float = 0.0
    word_count: int = 0
    streak_days: int = 1
    streak_multiplier: float = 1.0


class SimulatedJudge:
    """Grades manuscripts using readability (ARI), pacing variance, genre lexicon,
    boost keywords, active community project perks, and daily publishing streaks.
    """

    def __init__(
        self,
        save_manager: Optional[Any] = None,
        project_catalog: Optional[Any] = None,
    ) -> None:
        self.save_manager: Optional[Any] = save_manager
        self.project_catalog: Optional[Any] = self._resolve_catalog(
            save_manager, project_catalog
        )

    @staticmethod
    def _resolve_catalog(
        save_manager: Optional[Any],
        project_catalog: Optional[Any],
    ) -> Optional[Any]:
        if project_catalog is not None:
            return project_catalog
        if save_manager is not None and ProjectCatalog is not None:
            return ProjectCatalog(save_manager)
        return None

    def set_save_manager(
        self,
        save_manager: Optional[Any],
        project_catalog: Optional[Any] = None,
    ) -> None:
        """Attaches or updates SaveManager / ProjectCatalog for live perk calculation."""
        self.save_manager = save_manager
        self.project_catalog = self._resolve_catalog(save_manager, project_catalog)

    def _get_streak_bonus(self) -> Tuple[int, float]:
        """Queries SaveManager for the save slot's effective publishing streak."""
        if self.save_manager is not None and hasattr(
            self.save_manager, "get_publish_streak_info"
        ):
            streak_days, streak_mult = self.save_manager.get_publish_streak_info()
            return max(1, int(streak_days)), max(1.0, float(streak_mult))
        return 1, 1.0

    def _get_active_perks(self, genre: str) -> Tuple[float, float, int, float, float]:
        """Resolves active community project bonuses for ``genre``."""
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

    def evaluate_detailed(
        self, text: str, contract: Dict[str, Any]
    ) -> EvaluationResult:
        """Grades ``text`` against ``contract`` and returns a structured EvaluationResult."""
        if not contract:
            return EvaluationResult(
                payout=0,
                grade="F",
                feedback="No active contract found for evaluation.",
                passed=False,
            )

        clean_words = WORD_PATTERN.findall(text.lower())
        word_count = len(clean_words)

        rules = contract.get("rules", contract)
        target_words = rules.get("words", rules.get("min_words", 300))
        base_pay = contract.get("pay", contract.get("base_pay", 50))
        publisher = contract.get("publisher", "The Publisher")
        genre = str(contract.get("genre", "General")).split("/")[0].strip()

        if word_count == 0:
            return EvaluationResult(
                payout=0,
                grade="F",
                feedback=f"{publisher} rejected the submission: The manuscript was completely empty.",
                passed=False,
                word_count=0,
            )

        wc_ratio = word_count / float(target_words)
        if wc_ratio < 0.5:
            return EvaluationResult(
                payout=0,
                grade="F",
                feedback=(
                    f"Rejected by {publisher}: Manuscript length ({word_count}w) "
                    f"fell far short of target ({target_words}w)."
                ),
                passed=False,
                word_count=word_count,
            )

        (
            perk_score_mult,
            perk_pay_mult,
            perk_royalty,
            perk_keyword_bonus,
            perk_wc_bonus,
        ) = self._get_active_perks(genre)

        # Structural metrics: vocabulary diversity & Automated Readability Index (ARI)
        sentences = [s.strip() for s in SENTENCE_PATTERN.split(text) if s.strip()]
        num_sentences = max(1, len(sentences))
        num_chars = len(WHITESPACE_PATTERN.sub("", text))
        unique_words = set(clean_words)
        vocab_ratio = len(unique_words) / word_count if word_count > 0 else 0.0

        score = 0.4 + (vocab_ratio * 0.4)

        boost_keywords = rules.get("boost_keywords", rules.get("keywords", []))
        matched_kw = 0
        if boost_keywords:
            matched_kw = sum(1 for kw in boost_keywords if kw.lower() in clean_words)
            kw_weight = 0.3 + perk_keyword_bonus
            score += (matched_kw / float(len(boost_keywords))) * kw_weight

        ari = (
            4.71 * (num_chars / word_count)
            + 0.5 * (word_count / num_sentences)
            - 21.43
        )
        if 6 <= ari <= 14:
            ari_multiplier = 1.15
        elif ari < 3 or ari > 20:
            ari_multiplier = 0.7
        else:
            ari_multiplier = 1.0

        # Sentence-length variance pacing multiplier
        if num_sentences > 2:
            sentence_lengths = [len(WORD_PATTERN.findall(s)) for s in sentences]
            avg_len = sum(sentence_lengths) / num_sentences
            variance = (
                sum(abs(length - avg_len) for length in sentence_lengths) / num_sentences
            )
            if variance > 4.0:
                pacing_multiplier = 1.15
            elif variance < 1.0:
                pacing_multiplier = 0.8
            else:
                pacing_multiplier = 1.0
        else:
            pacing_multiplier = 0.8

        # Thematic genre lexicon multiplier
        genre_multiplier = 1.0
        genre_words = GENRE_LEXICON.get(genre, set())
        if genre_words:
            genre_hits = sum(1 for word in clean_words if word in genre_words)
            expected_hits = max(1.0, word_count / 80.0)
            hit_ratio = genre_hits / expected_hits
            genre_multiplier = min(1.2, max(0.9, 0.9 + (hit_ratio * 0.15)))

        # Word-count target window multiplier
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

        score *= ari_multiplier
        score *= pacing_multiplier
        score *= genre_multiplier
        score *= wc_multiplier
        score *= perk_score_mult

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
            return EvaluationResult(
                payout=0,
                grade="F",
                feedback=(
                    f"Rejected by {publisher}: Manuscript failed to meet minimum "
                    f"{genre} quality standards."
                ),
                passed=False,
                raw_score=score,
                word_count=word_count,
            )

        streak_days, streak_mult = self._get_streak_bonus()
        payout = (
            int(round(base_pay * grade_pay_mult * perk_pay_mult * streak_mult))
            + perk_royalty
        )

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
            perk_notes.append(
                f"+{int(round((perk_score_mult - 1.0) * 100))}% Critique Score"
            )
        if perk_pay_mult > 1.0:
            perk_notes.append(
                f"+{int(round((perk_pay_mult - 1.0) * 100))}% Town Pay Bonus"
            )
        if perk_royalty > 0:
            perk_notes.append(f"+${perk_royalty} Syndication Royalty")

        if perk_notes:
            feedback = f"{feedback}\n[Town Perks: {', '.join(perk_notes)}]"

        if streak_days > 1 and streak_mult > 1.0:
            feedback = (
                f"{feedback}\n[Daily Streak: Day {streak_days}/7 ({streak_mult:.1f}x)]"
            )

        return EvaluationResult(
            payout=payout,
            grade=grade,
            feedback=feedback,
            passed=True,
            raw_score=score,
            word_count=word_count,
            streak_days=streak_days,
            streak_multiplier=streak_mult,
        )

    def evaluate(self, text: str, contract: Dict[str, Any]) -> Tuple[int, str, str]:
        """Grades ``text`` against ``contract`` and returns ``(payout, grade, feedback)``."""
        result = self.evaluate_detailed(text, contract)
        return result.payout, result.grade, result.feedback