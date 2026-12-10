"""Headless contract pool managing tier gating, board slots, and queue synchronization."""

from __future__ import annotations

import random
from typing import Any, Dict, Iterable, List, Optional, Set

from domain.contracts.catalog_loader import (
    canonical_genre as _canonical_genre,
    load_publishers,
    load_raw_contracts,
    normalize_tier as _normalize_tier,
)
from domain.contracts.deduplication import (
    JobIdentity,
    build_exclusion_sets,
    clone_job as _clone_job,
    deduplicate_jobs as _deduplicate_jobs,
    is_job_excluded,
    job_identity as _job_identity,
)

try:
    from domain.projects import ProjectCatalog
except ImportError:  # pragma: no cover - allows standalone loading before projects package
    ProjectCatalog = None  # type: ignore

__all__ = ["ContractPool", "JobIdentity"]


class ContractPool:
    """Manages publisher definitions, prompt pools, tier gating, and visible board slots."""

    def __init__(
        self,
        slot_count: int = 6,
        save_manager: Optional[Any] = None,
        project_catalog: Optional[Any] = None,
    ) -> None:
        self.slot_count: int = max(1, int(slot_count))
        self.save_manager: Optional[Any] = save_manager
        self.project_catalog: Optional[Any] = self._resolve_catalog(
            save_manager, project_catalog
        )

        self.publishers: List[Dict[str, Any]] = []
        self.all_prompts: List[Dict[str, Any]] = []
        self.available_jobs: List[Dict[str, Any]] = []
        self._queued_contracts: List[Dict[str, Any]] = []
        self._pending_accept_slot: Optional[int] = None

        self._load_catalogs()
        self.reroll()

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

    def _load_catalogs(self) -> None:
        """Loads publishers and prompt templates into the deduplicated master pool."""
        self.publishers = load_publishers()
        raw_contracts = load_raw_contracts(self.publishers)
        self.all_prompts = self.deduplicate_jobs(raw_contracts)

    def set_save_manager(
        self,
        save_manager: Optional[Any],
        project_catalog: Optional[Any] = None,
    ) -> None:
        """Attaches or updates SaveManager / ProjectCatalog and refreshes tier-gated jobs."""
        self.save_manager = save_manager
        self.project_catalog = self._resolve_catalog(save_manager, project_catalog)
        self.reroll()

    @property
    def pending_accept_slot(self) -> Optional[int]:
        """Index of the board slot awaiting confirmation from ConfirmAbandonModal."""
        return self._pending_accept_slot

    @pending_accept_slot.setter
    def pending_accept_slot(self, slot_index: Optional[int]) -> None:
        self._pending_accept_slot = slot_index

    def clear_pending_slot(self) -> None:
        """Clears pending slot tracking (e.g., on modal dismissal or debug reroll)."""
        self._pending_accept_slot = None

    # ------------------------------------------------------------------
    # Static Normalization & Identity Delegators (Backward-Compatible)
    # ------------------------------------------------------------------

    @staticmethod
    def normalize_tier(raw_tier: Any) -> int:
        return _normalize_tier(raw_tier)

    @staticmethod
    def canonical_genre(raw_genre: Any) -> str:
        return _canonical_genre(raw_genre)

    @staticmethod
    def job_identity(job: Dict[str, Any]) -> JobIdentity:
        return _job_identity(job)

    @staticmethod
    def clone_job(job: Dict[str, Any]) -> Dict[str, Any]:
        return _clone_job(job)

    @classmethod
    def deduplicate_jobs(cls, jobs: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return _deduplicate_jobs(jobs)

    # ------------------------------------------------------------------
    # Progression Tier Filtering & Board Slot Sampling
    # ------------------------------------------------------------------

    def get_unlocked_tiers(self) -> Optional[Set[int]]:
        """Returns the set of unlocked publisher tiers, or None if ungated."""
        if self.project_catalog is None:
            return None

        if hasattr(self.project_catalog, "get_max_unlocked_publisher_tier"):
            max_tier = self.project_catalog.get_max_unlocked_publisher_tier()
            clamped = max(1, min(4, int(max_tier)))
            return set(range(1, clamped + 1))

        if hasattr(self.project_catalog, "get_unlocked_publisher_tiers"):
            raw_tiers = self.project_catalog.get_unlocked_publisher_tiers()
            if isinstance(raw_tiers, int):
                return set(range(1, max(1, min(4, raw_tiers)) + 1))
            if isinstance(raw_tiers, Iterable):
                tiers = {self.normalize_tier(t) for t in raw_tiers}
                return tiers or {1}

        return {1}

    def get_tier_eligible_pool(self) -> List[Dict[str, Any]]:
        """Returns all deduplicated contracts belonging to unlocked publisher tiers."""
        unlocked_tiers = self.get_unlocked_tiers()
        if unlocked_tiers is None:
            return list(self.all_prompts)

        filtered = [
            prompt
            for prompt in self.all_prompts
            if self.normalize_tier(prompt.get("tier", 1)) in unlocked_tiers
        ]

        if self.project_catalog is not None and hasattr(
            self.project_catalog, "is_genre_unlocked"
        ):
            genre_filtered = [
                prompt
                for prompt in filtered
                if self.project_catalog.is_genre_unlocked(str(prompt.get("genre", "")))
            ]
            if genre_filtered:
                filtered = genre_filtered

        return filtered if filtered else list(self.all_prompts)

    def _pick_unique_replacement(
        self,
        slot_index: int,
        accepted_job: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Selects a random unlocked prompt not currently on the board or active queue."""
        tier_pool = self.get_tier_eligible_pool()

        tier1_excluded: List[Dict[str, Any]] = (
            list(self.available_jobs) + list(self._queued_contracts)
        )
        if accepted_job is not None:
            tier1_excluded.append(accepted_job)

        ex_ids, ex_sigs, ex_topics = build_exclusion_sets(tier1_excluded)
        candidates = [
            prompt
            for prompt in tier_pool
            if not is_job_excluded(prompt, ex_ids, ex_sigs, ex_topics)
        ]

        if not candidates:
            candidates = [
                prompt
                for prompt in tier_pool
                if not is_job_excluded(prompt, ex_ids, ex_sigs, None)
            ]

        if not candidates:
            other_board_jobs = [
                job for idx, job in enumerate(self.available_jobs) if idx != slot_index
            ]
            ex_ids, ex_sigs, _ = build_exclusion_sets(
                other_board_jobs + list(self._queued_contracts)
            )
            candidates = [
                prompt
                for prompt in tier_pool
                if not is_job_excluded(prompt, ex_ids, ex_sigs, None)
            ]

        if not candidates:
            other_board_jobs = [
                job for idx, job in enumerate(self.available_jobs) if idx != slot_index
            ]
            ex_ids, ex_sigs, _ = build_exclusion_sets(other_board_jobs)
            candidates = [
                prompt
                for prompt in tier_pool
                if not is_job_excluded(prompt, ex_ids, ex_sigs, None)
            ]

        if not candidates:
            return None

        return self.clone_job(random.choice(candidates))

    def replace_slot(
        self,
        slot_index: int,
        accepted_job: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Replaces the contract at ``slot_index`` with a distinct unqueued contract."""
        if not (0 <= slot_index < len(self.available_jobs)):
            return False

        replacement = self._pick_unique_replacement(slot_index, accepted_job=accepted_job)
        if replacement is None:
            return False

        self.available_jobs[slot_index] = replacement
        return True

    def handle_contract_accepted(
        self, accepted_contract: Optional[Dict[str, Any]] = None
    ) -> bool:
        """Resolves the board slot matching ``accepted_contract`` and shuffles it."""
        target_slot: Optional[int] = None
        if (
            self._pending_accept_slot is not None
            and 0 <= self._pending_accept_slot < len(self.available_jobs)
        ):
            if accepted_contract is None or (
                self.job_identity(self.available_jobs[self._pending_accept_slot])
                == self.job_identity(accepted_contract)
            ):
                target_slot = self._pending_accept_slot

        if target_slot is None and isinstance(accepted_contract, dict):
            accepted_identity = self.job_identity(accepted_contract)
            for idx, board_job in enumerate(self.available_jobs):
                if self.job_identity(board_job) == accepted_identity:
                    target_slot = idx
                    break

        self._pending_accept_slot = None
        if target_slot is not None:
            return self.replace_slot(target_slot, accepted_job=accepted_contract)
        return False

    def sync_queued_contracts(self, contracts: Iterable[Dict[str, Any]]) -> None:
        """Updates cached queued contracts and shuffles away any board collisions."""
        self._queued_contracts = self.deduplicate_jobs(contracts)
        if not self._queued_contracts or not self.available_jobs:
            return

        queued_ids, queued_sigs, _ = build_exclusion_sets(self._queued_contracts)

        if (
            self._pending_accept_slot is not None
            and 0 <= self._pending_accept_slot < len(self.available_jobs)
        ):
            pending_idx = self._pending_accept_slot
            pending_job = self.available_jobs[pending_idx]
            if is_job_excluded(pending_job, queued_ids, queued_sigs, None):
                self._pending_accept_slot = None
                self.replace_slot(pending_idx, accepted_job=pending_job)

        for idx in range(len(self.available_jobs)):
            board_job = self.available_jobs[idx]
            if is_job_excluded(board_job, queued_ids, queued_sigs, None):
                self.replace_slot(idx, accepted_job=board_job)

    def set_contracts(self, contracts: List[Dict[str, Any]]) -> None:
        """Sets visible board contracts directly without duplicates."""
        if contracts:
            self.available_jobs = self.deduplicate_jobs(contracts)[: self.slot_count]

    def reroll(self) -> None:
        """Randomly samples up to ``slot_count`` unique unlocked jobs with distinct topics."""
        tier_pool = self.get_tier_eligible_pool()
        queued_ids, queued_sigs, queued_topics = build_exclusion_sets(
            self._queued_contracts
        )

        eligible = [
            prompt
            for prompt in tier_pool
            if not is_job_excluded(prompt, queued_ids, queued_sigs, queued_topics)
        ]

        shuffled = list(eligible)
        random.shuffle(shuffled)
        chosen: List[Dict[str, Any]] = []
        seen_topics: Set[str] = set()

        for job in shuffled:
            _, _, topic = self.job_identity(job)
            if topic and topic in seen_topics:
                continue
            if topic:
                seen_topics.add(topic)
            chosen.append(self.clone_job(job))
            if len(chosen) >= self.slot_count:
                self.available_jobs = chosen
                return

        chosen_ids, chosen_sigs, _ = build_exclusion_sets(chosen)
        overflow_pool = [
            prompt
            for prompt in tier_pool
            if not is_job_excluded(prompt, chosen_ids, chosen_sigs, None)
        ]
        needed = min(self.slot_count - len(chosen), len(overflow_pool))
        if needed > 0:
            chosen.extend(
                self.clone_job(job) for job in random.sample(overflow_pool, needed)
            )

        self.available_jobs = chosen