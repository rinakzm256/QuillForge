"""Headless procedural manuscript evaluation engine and genre feedback catalogs."""

from domain.evaluation.judge import EvaluationResult, SimulatedJudge
from domain.evaluation.judge_data import GENRE_FEEDBACK, GENRE_LEXICON

__all__ = [
    "GENRE_FEEDBACK",
    "GENRE_LEXICON",
    "EvaluationResult",
    "SimulatedJudge",
]