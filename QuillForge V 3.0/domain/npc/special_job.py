"""Domain model for NPC special writing commissions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

__all__ = ["SPECIAL_JOB_STATUSES", "SpecialJob"]

SPECIAL_JOB_STATUSES = (
    "LOCKED",
    "AVAILABLE",
    "ACCEPTED",
    "READY_TO_TURN_IN",
    "COMPLETED",
)


@dataclass
class SpecialJob:
    """Definition of a single hand-crafted NPC special writing commission."""

    id: str
    npc_id: str
    npc_name: str
    title: str
    publisher: str
    genre: str
    prompt: str
    target_words: int = 250
    base_pay: int = 500
    exp_reward: int = 100
    boost_keywords: List[str] = field(default_factory=list)
    min_level: int = 1
    prereqs: List[str] = field(default_factory=list)
    repeatable: bool = False
    completion_dialogue_node: str = ""
    completion_flag: str = ""

    def to_contract_dict(self) -> Dict[str, Any]:
        """Builds a contract dictionary compatible with SimulatedJudge and EditorView."""
        keywords = list(self.boost_keywords)
        return {
            "id": self.id,
            "special_job_id": self.id,
            "is_special_job": True,
            "npc_id": self.npc_id,
            "npc_name": self.npc_name,
            "title": self.title,
            "topic": self.title,
            "publisher": self.publisher or self.npc_name,
            "genre": self.genre,
            "prompt": self.prompt,
            "pay": int(self.base_pay),
            "base_pay": int(self.base_pay),
            "exp_reward": int(self.exp_reward),
            "words": int(self.target_words),
            "min_words": int(self.target_words),
            "boost_keywords": keywords,
            "keywords": keywords,
            "rules": {
                "words": int(self.target_words),
                "boost_keywords": keywords,
            },
        }