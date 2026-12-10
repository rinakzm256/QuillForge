"""Domain models and catalog service for NPC Special Writing Jobs.

Single Responsibility:
    Loads hand-crafted NPC writing commissions from ``data/special_jobs.json``,
    evaluates unlock prerequisites against ``SaveManager`` progression state,
    tracks job lifecycle statuses (``LOCKED``, ``AVAILABLE``, ``ACCEPTED``,
    ``READY_TO_TURN_IN``, ``COMPLETED``), and converts jobs into contract
    dictionaries compatible with ``SimulatedJudge`` and ``EditorView``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from typing import Any, Dict, List, Optional, Set, Tuple

__all__ = [
    "SPECIAL_JOB_STATUSES",
    "SpecialJob",
    "SpecialJobCatalog",
]

SPECIAL_JOB_STATUSES = (
    "LOCKED",
    "AVAILABLE",
    "ACCEPTED",
    "READY_TO_TURN_IN",
    "COMPLETED",
)


@dataclass
class SpecialJob:
    """Immutable-style definition of a single NPC special writing commission."""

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
        """Builds a contract dictionary compatible with ``SimulatedJudge`` and ``EditorView``."""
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


class SpecialJobCatalog:
    """Loads, queries, and resolves progression states for NPC special writing jobs."""

    def __init__(
        self,
        save_manager: Optional[Any] = None,
        json_path: str = "data/special_jobs.json",
    ) -> None:
        self.save_manager: Optional[Any] = save_manager
        self.json_path: str = json_path
        self._jobs_by_id: Dict[str, SpecialJob] = {}
        self._ordered_jobs: List[SpecialJob] = []
        self.reload()

    def _resolve_json_path(self) -> str:
        if os.path.isabs(self.json_path) and os.path.exists(self.json_path):
            return self.json_path
        if os.path.exists(self.json_path):
            return self.json_path
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return os.path.join(base_dir, self.json_path)

    def reload(self) -> None:
        """Reloads all special job definitions from disk."""
        self._jobs_by_id.clear()
        self._ordered_jobs.clear()

        resolved = self._resolve_json_path()
        if not os.path.isfile(resolved):
            return

        try:
            with open(resolved, "r", encoding="utf-8") as handle:
                raw_data = json.load(handle)
        except Exception as exc:
            print(f"[SpecialJobCatalog Warning] Failed loading '{resolved}': {exc}")
            return

        entries = raw_data.get("special_jobs", []) if isinstance(raw_data, dict) else raw_data
        if not isinstance(entries, list):
            return

        for item in entries:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            job_id = str(item["id"]).strip()
            npc_name = str(item.get("npc_name", item.get("npc_id", "Client")))
            job = SpecialJob(
                id=job_id,
                npc_id=str(item.get("npc_id", "")).strip(),
                npc_name=npc_name,
                title=str(item.get("title", job_id)),
                publisher=str(item.get("publisher", npc_name)),
                genre=str(item.get("genre", "General")),
                prompt=str(item.get("prompt", "")),
                target_words=max(25, int(item.get("target_words", item.get("words", 250)))),
                base_pay=max(0, int(item.get("base_pay", item.get("pay", 500)))),
                exp_reward=max(0, int(item.get("exp_reward", 100))),
                boost_keywords=[str(kw) for kw in item.get("boost_keywords", []) if kw],
                min_level=max(1, int(item.get("min_level", 1))),
                prereqs=[str(p) for p in item.get("prereqs", []) if p],
                repeatable=bool(item.get("repeatable", False)),
                completion_dialogue_node=str(item.get("completion_dialogue_node", "")),
                completion_flag=str(item.get("completion_flag", "")),
            )
            self._jobs_by_id[job.id] = job
            self._ordered_jobs.append(job)

    def get(self, job_id: str) -> Optional[SpecialJob]:
        """Returns the ``SpecialJob`` matching ``job_id``, or None."""
        return self._jobs_by_id.get(job_id)

    def all_jobs(self) -> List[SpecialJob]:
        """Returns all defined special jobs in catalog order."""
        return list(self._ordered_jobs)

    def get_jobs_for_npc(self, npc_id: str, offered_ids: Optional[List[str]] = None) -> List[SpecialJob]:
        """Resolves special jobs offered by ``npc_id`` (explicit IDs first, plus matching npc_id)."""
        result: List[SpecialJob] = []
        seen: Set[str] = set()

        if offered_ids:
            for jid in offered_ids:
                job = self._jobs_by_id.get(jid)
                if job is not None and job.id not in seen:
                    result.append(job)
                    seen.add(job.id)

        if npc_id:
            for job in self._ordered_jobs:
                if job.npc_id == npc_id and job.id not in seen:
                    result.append(job)
                    seen.add(job.id)

        return result

    def _get_player_level(self) -> int:
        if self.save_manager is None:
            return 1
        if hasattr(self.save_manager, "get_level"):
            try:
                return max(1, int(self.save_manager.get_level()))
            except Exception:
                return 1
        if hasattr(self.save_manager, "get_player_stats"):
            try:
                stats = self.save_manager.get_player_stats() or {}
                return max(1, int(stats.get("level", 1)))
            except Exception:
                return 1
        return 1

    def _get_saved_job_record(self, job_id: str) -> Optional[Dict[str, Any]]:
        if self.save_manager is None:
            return None
        if hasattr(self.save_manager, "get_special_job_state"):
            try:
                return self.save_manager.get_special_job_state(job_id)
            except Exception:
                return None
        return None

    def get_active_special_job(self) -> Optional[SpecialJob]:
        """Returns the player's currently active (``ACCEPTED`` or ``READY_TO_TURN_IN``) special job."""
        if self.save_manager is None or not hasattr(self.save_manager, "get_active_special_job_id"):
            return None
        try:
            active_id = self.save_manager.get_active_special_job_id()
        except Exception:
            return None
        if not active_id:
            return None
        return self._jobs_by_id.get(str(active_id))

    def get_job_status(self, job_id: str) -> Tuple[str, str]:
        """Evaluates ``(status, reason)`` for ``job_id``.

        Statuses:
            - ``LOCKED``: Level or prerequisite unmet.
            - ``AVAILABLE``: Unlocked and ready to accept.
            - ``ACCEPTED``: Currently in the player's dedicated Special Job slot.
            - ``READY_TO_TURN_IN``: Submitted on PC; waiting to be turned in to the NPC.
            - ``COMPLETED``: Turned in and paid out (non-repeatable).
        """
        job = self._jobs_by_id.get(job_id)
        if job is None:
            return "LOCKED", "Unknown special job."

        record = self._get_saved_job_record(job_id)
        if record:
            raw_status = str(record.get("status", "")).upper()
            if raw_status == "READY_TO_TURN_IN":
                return "READY_TO_TURN_IN", "Ready to turn in for reward."
            if raw_status == "ACCEPTED":
                return "ACCEPTED", "In progress on your terminal."
            if raw_status == "COMPLETED" and not job.repeatable:
                return "COMPLETED", "Completed."

        player_level = self._get_player_level()
        if player_level < job.min_level:
            return "LOCKED", f"Requires Level {job.min_level}."

        for prereq_id in job.prereqs:
            prereq_rec = self._get_saved_job_record(prereq_id)
            prereq_done = bool(
                prereq_rec and str(prereq_rec.get("status", "")).upper() == "COMPLETED"
            )
            if not prereq_done and self.save_manager and hasattr(self.save_manager, "is_project_completed"):
                prereq_done = bool(self.save_manager.is_project_completed(prereq_id))
            if not prereq_done:
                prereq_job = self._jobs_by_id.get(prereq_id)
                prereq_name = prereq_job.title if prereq_job else prereq_id
                return "LOCKED", f"Requires: {prereq_name}"

        return "AVAILABLE", f"Reward: ${job.base_pay:,}"