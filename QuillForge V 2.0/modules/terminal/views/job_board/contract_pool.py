"""Contract catalog, progression gating, deduplication, and slot-sampling logic.

Single Responsibility:
    Loads publisher records from ``data/publishers.json`` and prompt templates
    from ``data/prompts.json``, pairs prompts with genre-matched publishers,
    filters available contracts against ``ProjectCatalog`` tier/genre unlocks,
    maintains the 6 visible board slots (``available_jobs``), and guarantees
    duplicate-free rerolls and single-slot post-acceptance replacements.
"""

from __future__ import annotations

import copy
import json
import os
import random
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

try:
    from ....projects import ProjectCatalog
except ImportError:  # pragma: no cover - fallback when executed with root on sys.path
    from modules.projects import ProjectCatalog  # type: ignore

__all__ = ["ContractPool", "JobIdentity"]

# Canonical identity key used to prevent duplicate contracts across board and queue:
# (normalized_id, normalized_publisher, normalized_topic)
JobIdentity = Tuple[str, str, str]

_TIER_NAME_TO_INT: Dict[str, int] = {
    "easy": 1,
    "tier 1": 1,
    "t1": 1,
    "medium": 2,
    "tier 2": 2,
    "t2": 2,
    "hard": 3,
    "tier 3": 3,
    "t3": 3,
    "elite": 4,
    "tier 4": 4,
    "t4": 4,
}

_GENRE_ALIASES: Dict[str, str] = {
    "romance": "romance",
    "mystery": "mystery/thriller",
    "mystery/thriller": "mystery/thriller",
    "thriller": "mystery/thriller",
    "sci-fi": "science fiction",
    "scifi": "science fiction",
    "science fiction": "science fiction",
    "fantasy": "fantasy",
    "horror": "horror",
    "historical": "historical fiction",
    "historical fiction": "historical fiction",
    "action": "action/adventure",
    "action/adventure": "action/adventure",
    "adventure": "action/adventure",
    "ya": "young adult",
    "young adult": "young adult",
    "comedy": "comedy/humor",
    "comedy/humor": "comedy/humor",
    "humor": "comedy/humor",
    "literary": "literary fiction",
    "literary fiction": "literary fiction",
}


class ContractPool:
    """Manages publisher definitions, prompt pools, tier gating, and visible board slots.

    Attributes:
        slot_count (int): Number of visible index card slots on the job board (`6`).
        save_manager (Optional[Any]): Active ``SaveManager`` used for progression lookups.
        project_catalog (Optional[ProjectCatalog]): Progression service gating tiers/genres.
        publishers (List[Dict[str, Any]]): Loaded publisher records from ``publishers.json``.
        all_prompts (List[Dict[str, Any]]): Deduplicated master pool of contract templates.
        available_jobs (List[Dict[str, Any]]): Active unique contracts displayed on the board.
    """

    # ==========================================================================
    # INITIALIZATION & PROGRESSION SERVICE WIRING
    # ==========================================================================

    def __init__(
        self,
        slot_count: int = 6,
        save_manager: Optional[Any] = None,
        project_catalog: Optional[ProjectCatalog] = None,
    ) -> None:
        """Loads publisher and prompt catalogs and populates initial board contracts.

        Args:
            slot_count: Maximum number of simultaneous contracts on the board.
            save_manager: Optional ``SaveManager`` instance for progression queries.
            project_catalog: Optional shared ``ProjectCatalog`` service instance.
        """
        self.slot_count: int = max(1, int(slot_count))
        self.save_manager: Optional[Any] = save_manager
        self.project_catalog: Optional[ProjectCatalog] = project_catalog or (
            ProjectCatalog(save_manager) if save_manager is not None else None
        )

        self.publishers: List[Dict[str, Any]] = []
        self.all_prompts: List[Dict[str, Any]] = []
        self.available_jobs: List[Dict[str, Any]] = []
        self._queued_contracts: List[Dict[str, Any]] = []
        self._pending_accept_slot: Optional[int] = None

        self._load_publishers()
        self._load_jobs()
        self.reroll()

    def set_save_manager(
        self,
        save_manager: Optional[Any],
        project_catalog: Optional[ProjectCatalog] = None,
    ) -> None:
        """Attaches or updates ``SaveManager`` / ``ProjectCatalog`` and refreshes tier-gated jobs."""
        self.save_manager = save_manager
        if project_catalog is not None:
            self.project_catalog = project_catalog
        elif save_manager is not None:
            self.project_catalog = ProjectCatalog(save_manager)
        else:
            self.project_catalog = None
        self.reroll()

    @property
    def pending_accept_slot(self) -> Optional[int]:
        """Index of the board slot awaiting confirmation from ``ConfirmAbandonModal``."""
        return self._pending_accept_slot

    @pending_accept_slot.setter
    def pending_accept_slot(self, slot_index: Optional[int]) -> None:
        """Sets or clears the pending acceptance slot index."""
        self._pending_accept_slot = slot_index

    def clear_pending_slot(self) -> None:
        """Clears pending slot tracking (e.g., on modal dismissal or debug reroll)."""
        self._pending_accept_slot = None

    # ==========================================================================
    # DISK DATA LOADING & CONTRACT NORMALIZATION
    # ==========================================================================

    def _resolve_data_path(self, filename: str) -> str:
        """Locates ``data/<filename>`` relative to the project root."""
        here = os.path.abspath(__file__)
        # This file lives at modules/terminal/views/job_board/contract_pool.py (5 levels below root)
        for levels_up in (5, 4, 3):
            candidate = here
            for _ in range(levels_up):
                candidate = os.path.dirname(candidate)
            target_path = os.path.join(candidate, "data", filename)
            if os.path.exists(target_path):
                return target_path

        root_dir = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(here))))
        )
        return os.path.join(root_dir, "data", filename)

    @staticmethod
    def normalize_tier(raw_tier: Any) -> int:
        """Normalizes numeric or labeled publisher difficulty tiers into ``1..4``."""
        if isinstance(raw_tier, int):
            return max(1, min(4, raw_tier))
        text = str(raw_tier or "").strip().lower()
        if text.isdigit():
            return max(1, min(4, int(text)))
        return _TIER_NAME_TO_INT.get(text, 1)

    @staticmethod
    def canonical_genre(raw_genre: Any) -> str:
        """Normalizes genre labels so ``prompts.json`` and ``publishers.json`` match reliably."""
        cleaned = str(raw_genre or "").strip().lower()
        if cleaned in _GENRE_ALIASES:
            return _GENRE_ALIASES[cleaned]
        primary = cleaned.split("/")[0].strip()
        return _GENRE_ALIASES.get(primary, cleaned)

    def _load_publishers(self) -> None:
        """Loads the publisher catalog from ``data/publishers.json``."""
        publishers_path = self._resolve_data_path("publishers.json")
        loaded: List[Dict[str, Any]] = []

        if os.path.exists(publishers_path):
            try:
                with open(publishers_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    pub_list = (
                        data.get("publishers", data) if isinstance(data, dict) else data
                    )
                    if isinstance(pub_list, list):
                        for idx, pub in enumerate(pub_list):
                            if not isinstance(pub, dict):
                                continue
                            name = str(pub.get("name", "")).strip()
                            if not name:
                                continue
                            specialties = pub.get("specialties", [])
                            if isinstance(specialties, str):
                                specialties = [specialties]
                            loaded.append(
                                {
                                    "id": str(pub.get("id", f"pub_{idx + 1:02d}")),
                                    "name": name,
                                    "tier": self.normalize_tier(pub.get("tier", 1)),
                                    "tier_label": str(pub.get("tier", "Easy")),
                                    "specialties": [
                                        str(s).strip() for s in specialties if str(s).strip()
                                    ],
                                    "pay_multiplier": float(pub.get("pay_multiplier", 1.0)),
                                    "strictness": float(pub.get("strictness", 1.0)),
                                    "min_words": int(pub.get("min_words", 300)),
                                    "max_words": int(pub.get("max_words", 1000)),
                                    "custom_note": str(pub.get("custom_note", "")).strip(),
                                }
                            )
            except Exception as exc:
                print(f"[ContractPool Warning] Could not parse publishers.json: {exc}")

        self.publishers = loaded

    def _match_publishers_for_genre(self, genre: str) -> List[Dict[str, Any]]:
        """Returns all publishers in ``self.publishers`` specializing in ``genre``."""
        if not self.publishers:
            return []

        target = self.canonical_genre(genre)
        matched = [
            pub
            for pub in self.publishers
            if any(
                self.canonical_genre(spec) == target
                for spec in pub.get("specialties", [])
            )
        ]
        return matched if matched else list(self.publishers)

    def _build_contract_entry(
        self,
        raw_prompt: Dict[str, Any],
        index: int,
        publisher_info: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Builds a normalized contract dictionary from a prompt and optional publisher record."""
        rules = raw_prompt.get("rules", {})
        if not isinstance(rules, dict):
            rules = {}

        keywords = raw_prompt.get(
            "keywords",
            raw_prompt.get("boost_keywords", rules.get("boost_keywords", [])),
        )

        pub_name = (
            publisher_info["name"]
            if publisher_info is not None
            else str(raw_prompt.get("publisher") or "Daily Quill")
        )
        raw_tier = (
            publisher_info["tier"]
            if publisher_info is not None
            else raw_prompt.get("tier", raw_prompt.get("difficulty", rules.get("tier", 1)))
        )
        tier = self.normalize_tier(raw_tier)

        pay_mult = (
            float(publisher_info.get("pay_multiplier", 1.0))
            if publisher_info is not None
            else float(raw_prompt.get("pay_multiplier", 1.0))
        )
        base_pay = int(raw_prompt.get("pay", raw_prompt.get("base_pay", 50)))
        scaled_pay = (
            base_pay
            if ("pay" in raw_prompt and publisher_info is None)
            else max(10, int(round(base_pay * pay_mult)))
        )

        default_words = (
            int(publisher_info.get("min_words", 300))
            if publisher_info is not None
            else 300
        )
        words = int(
            raw_prompt.get(
                "min_words",
                raw_prompt.get("words", rules.get("min_words", rules.get("words", default_words))),
            )
        )

        base_id = str(raw_prompt.get("id", f"job_{index + 1}"))
        contract_id = (
            f"{base_id}_{publisher_info['id']}"
            if publisher_info is not None and publisher_info.get("id")
            else base_id
        )

        entry: Dict[str, Any] = {
            "id": contract_id,
            "prompt_id": base_id,
            "publisher": pub_name,
            "tier": tier,
            "genre": raw_prompt.get("genre", "Mystery"),
            "subgenre": raw_prompt.get("subgenre", ""),
            "title": raw_prompt.get(
                "title", raw_prompt.get("topic", raw_prompt.get("prompt", "The Missing Keycard"))
            ),
            "words": words,
            "pay": scaled_pay,
            "pay_multiplier": pay_mult,
            "strictness": (
                float(publisher_info.get("strictness", 1.0))
                if publisher_info is not None
                else float(raw_prompt.get("strictness", 1.0))
            ),
            "topic": raw_prompt.get(
                "topic", raw_prompt.get("prompt", "A mystery unfolds at midnight.")
            ),
            "rules": copy.deepcopy(rules),
            "keywords": list(keywords) if isinstance(keywords, list) else [],
        }

        if publisher_info is not None:
            entry["publisher_id"] = publisher_info.get("id", "")
            if publisher_info.get("custom_note"):
                entry["custom_note"] = publisher_info["custom_note"]

        max_words = raw_prompt.get(
            "max_words",
            rules.get(
                "max_words",
                publisher_info.get("max_words") if publisher_info is not None else None,
            ),
        )
        if max_words is not None:
            entry["max_words"] = max_words

        return entry

    def _load_jobs(self) -> None:
        """Loads prompt templates from ``data/prompts.json`` and pairs them with ``publishers.json``."""
        prompts_path = self._resolve_data_path("prompts.json")
        pub_by_name: Dict[str, Dict[str, Any]] = {
            pub["name"].strip().lower(): pub for pub in self.publishers
        }

        raw_contracts: List[Dict[str, Any]] = []
        if os.path.exists(prompts_path):
            try:
                with open(prompts_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    prompts_list = (
                        data.get("prompts", data) if isinstance(data, dict) else data
                    )
                    for i, p in enumerate(prompts_list):
                        if not isinstance(p, dict):
                            continue

                        explicit_pub = str(p.get("publisher", "")).strip()
                        if explicit_pub:
                            matched_pub = pub_by_name.get(explicit_pub.lower())
                            raw_contracts.append(
                                self._build_contract_entry(p, i, publisher_info=matched_pub)
                            )
                            continue

                        genre_pubs = self._match_publishers_for_genre(
                            str(p.get("genre", "Mystery"))
                        )
                        if genre_pubs:
                            for pub_info in genre_pubs:
                                raw_contracts.append(
                                    self._build_contract_entry(p, i, publisher_info=pub_info)
                                )
                        else:
                            raw_contracts.append(
                                self._build_contract_entry(p, i, publisher_info=None)
                            )
            except Exception as exc:
                print(f"[ContractPool Warning] Could not parse prompts.json: {exc}")

        if not raw_contracts:
            raw_contracts = [
                {
                    "id": "job_1",
                    "publisher": "Hearthside Heartbreaks",
                    "tier": 1,
                    "genre": "Romance",
                    "subgenre": "Contemporary",
                    "words": 300,
                    "pay": 50,
                    "topic": "Two rival bakers share a single kitchen during the town festival.",
                    "keywords": ["bakery", "festival"],
                },
                {
                    "id": "job_2",
                    "publisher": "Pulp Planet Digest",
                    "tier": 1,
                    "genre": "Science Fiction",
                    "subgenre": "Space Opera",
                    "words": 300,
                    "pay": 50,
                    "topic": "A salvage crew discovers an unmapped beacon at the edge of the sector.",
                    "keywords": ["beacon", "ship"],
                },
            ]

        self.all_prompts = self.deduplicate_jobs(raw_contracts)

    # ==========================================================================
    # PROGRESSION TIER FILTERING, DEDUPLICATION & SAMPLING
    # ==========================================================================

    def get_unlocked_tiers(self) -> Optional[Set[int]]:
        """Returns the set of unlocked publisher tiers, or ``None`` if ungated."""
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
        """Returns all deduplicated contracts belonging to unlocked publisher tiers and genres."""
        unlocked_tiers = self.get_unlocked_tiers()
        if unlocked_tiers is None:
            return list(self.all_prompts)

        filtered = [
            p
            for p in self.all_prompts
            if self.normalize_tier(p.get("tier", 1)) in unlocked_tiers
        ]

        if self.project_catalog is not None and hasattr(
            self.project_catalog, "is_genre_unlocked"
        ):
            genre_filtered = [
                p
                for p in filtered
                if self.project_catalog.is_genre_unlocked(str(p.get("genre", "")))
            ]
            if genre_filtered:
                filtered = genre_filtered

        return filtered if filtered else list(self.all_prompts)

    @staticmethod
    def job_identity(job: Dict[str, Any]) -> JobIdentity:
        """Computes a canonical identity tuple for duplicate comparison across contracts.

        Args:
            job: Contract dictionary containing ``id``, ``publisher``, and ``topic``/``title``.

        Returns:
            Normalized 3-tuple ``(job_id, publisher, topic)``.
        """
        job_id = str(job.get("id", "")).strip().lower()
        publisher = str(job.get("publisher", "")).strip().lower()
        topic = str(job.get("topic", job.get("title", ""))).strip().lower()
        return (job_id, publisher, topic)

    @staticmethod
    def clone_job(job: Dict[str, Any]) -> Dict[str, Any]:
        """Returns a deep copy of a contract template so board/editor mutations stay isolated."""
        return copy.deepcopy(job)

    @classmethod
    def deduplicate_jobs(cls, jobs: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Filters an iterable of contract dictionaries to preserve only unique entries.

        Args:
            jobs: Source sequence of contract dictionaries.

        Returns:
            Order-preserving list of cloned unique contract dictionaries.
        """
        seen_ids: Set[str] = set()
        seen_signatures: Set[Tuple[str, str]] = set()
        unique: List[Dict[str, Any]] = []

        for job in jobs:
            if not isinstance(job, dict):
                continue
            job_id, publisher, topic = cls.job_identity(job)
            sig = (publisher, topic)
            if (job_id and job_id in seen_ids) or (topic and sig in seen_signatures):
                continue
            if job_id:
                seen_ids.add(job_id)
            if topic:
                seen_signatures.add(sig)
            unique.append(cls.clone_job(job))

        return unique

    @classmethod
    def _build_exclusion_sets(
        cls, jobs: Iterable[Dict[str, Any]]
    ) -> Tuple[Set[str], Set[Tuple[str, str]], Set[str]]:
        """Builds lookup sets of IDs, ``(publisher, topic)`` pairs, and topics to exclude."""
        excluded_ids: Set[str] = set()
        excluded_sigs: Set[Tuple[str, str]] = set()
        excluded_topics: Set[str] = set()
        for job in jobs:
            if not isinstance(job, dict):
                continue
            job_id, publisher, topic = cls.job_identity(job)
            if job_id:
                excluded_ids.add(job_id)
            if topic:
                excluded_sigs.add((publisher, topic))
                excluded_topics.add(topic)
        return excluded_ids, excluded_sigs, excluded_topics

    @classmethod
    def _is_job_excluded(
        cls,
        candidate: Dict[str, Any],
        excluded_ids: Set[str],
        excluded_signatures: Set[Tuple[str, str]],
        excluded_topics: Optional[Set[str]] = None,
    ) -> bool:
        """Returns ``True`` if ``candidate`` matches an excluded ID, signature, or topic."""
        job_id, publisher, topic = cls.job_identity(candidate)
        if job_id and job_id in excluded_ids:
            return True
        if topic and (publisher, topic) in excluded_signatures:
            return True
        if excluded_topics and topic and topic in excluded_topics:
            return True
        return False

    def _pick_unique_replacement(
        self,
        slot_index: int,
        accepted_job: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Selects a random unlocked prompt not currently on the board or in the active queue.

        Args:
            slot_index: Board slot index (`0..5`) being replaced.
            accepted_job: Optional contract payload that was just accepted from ``slot_index``.

        Returns:
            A cloned unique contract dictionary, or ``None`` if no distinct alternative exists.
        """
        tier_pool = self.get_tier_eligible_pool()

        # Tier 1: Exclude all visible board slots, all active queued contracts, and accepted_job
        tier1_excluded: List[Dict[str, Any]] = (
            list(self.available_jobs) + list(self._queued_contracts)
        )
        if accepted_job is not None:
            tier1_excluded.append(accepted_job)

        ex_ids, ex_sigs, ex_topics = self._build_exclusion_sets(tier1_excluded)
        candidates = [
            p
            for p in tier_pool
            if not self._is_job_excluded(p, ex_ids, ex_sigs, ex_topics)
        ]

        # Tier 2 fallback: Allow same topic under a different publisher if distinct topics ran out
        if not candidates:
            candidates = [
                p
                for p in tier_pool
                if not self._is_job_excluded(p, ex_ids, ex_sigs, None)
            ]

        # Tier 3 fallback (tiny pools <= 9): Exclude the other 5 board slots + queued contracts
        if not candidates:
            other_board_jobs = [
                j for idx, j in enumerate(self.available_jobs) if idx != slot_index
            ]
            ex_ids, ex_sigs, _ = self._build_exclusion_sets(
                other_board_jobs + list(self._queued_contracts)
            )
            candidates = [
                p for p in tier_pool if not self._is_job_excluded(p, ex_ids, ex_sigs, None)
            ]

        # Tier 4 fallback (extreme pools <= 6): Exclude only the other 5 visible board slots
        if not candidates:
            other_board_jobs = [
                j for idx, j in enumerate(self.available_jobs) if idx != slot_index
            ]
            ex_ids, ex_sigs, _ = self._build_exclusion_sets(other_board_jobs)
            candidates = [
                p for p in tier_pool if not self._is_job_excluded(p, ex_ids, ex_sigs, None)
            ]

        if not candidates:
            return None

        return self.clone_job(random.choice(candidates))

    def replace_slot(
        self,
        slot_index: int,
        accepted_job: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Replaces the contract at ``slot_index`` with a new non-duplicate, unqueued contract.

        Args:
            slot_index: Target index inside ``self.available_jobs`` (`0..5`).
            accepted_job: Optional contract that was just accepted from this slot.

        Returns:
            ``True`` if the slot was updated with a distinct contract, ``False`` otherwise.
        """
        if not (0 <= slot_index < len(self.available_jobs)):
            return False

        replacement = self._pick_unique_replacement(slot_index, accepted_job=accepted_job)
        if replacement is None:
            return False

        self.available_jobs[slot_index] = replacement
        return True

    def handle_contract_accepted(self, accepted_contract: Optional[Dict[str, Any]] = None) -> bool:
        """Resolves the board slot corresponding to ``accepted_contract`` and shuffles it."""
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
        """Updates the cached list of queued contracts and shuffles away any board collisions.

        Args:
            contracts: Active contracts currently held in ``EditorView`` / ``ContractQueue``.
        """
        self._queued_contracts = self.deduplicate_jobs(contracts)
        if not self._queued_contracts or not self.available_jobs:
            return

        queued_ids, queued_sigs, _ = self._build_exclusion_sets(self._queued_contracts)

        # If a pending accept slot now matches a queued contract, replace that slot first
        if (
            self._pending_accept_slot is not None
            and 0 <= self._pending_accept_slot < len(self.available_jobs)
        ):
            pending_idx = self._pending_accept_slot
            pending_job = self.available_jobs[pending_idx]
            if self._is_job_excluded(pending_job, queued_ids, queued_sigs, None):
                self._pending_accept_slot = None
                self.replace_slot(pending_idx, accepted_job=pending_job)

        # Guarantee no remaining board slot duplicates any contract in the active queue
        for idx in range(len(self.available_jobs)):
            board_job = self.available_jobs[idx]
            if self._is_job_excluded(board_job, queued_ids, queued_sigs, None):
                self.replace_slot(idx, accepted_job=board_job)

    def set_contracts(self, contracts: List[Dict[str, Any]]) -> None:
        """Sets visible board contracts directly without duplicates (capped at ``slot_count``)."""
        if contracts:
            self.available_jobs = self.deduplicate_jobs(contracts)[: self.slot_count]

    def reroll(self) -> None:
        """Randomly samples up to ``slot_count`` unique unlocked jobs with distinct topics."""
        tier_pool = self.get_tier_eligible_pool()
        queued_ids, queued_sigs, queued_topics = self._build_exclusion_sets(
            self._queued_contracts
        )

        eligible = [
            p
            for p in tier_pool
            if not self._is_job_excluded(p, queued_ids, queued_sigs, queued_topics)
        ]

        # Sample up to 6 contracts with unique topics on the board at once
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

        # Backfill if distinct unqueued topics < slot_count (tiny pools)
        chosen_ids, chosen_sigs, _ = self._build_exclusion_sets(chosen)
        overflow_pool = [
            p
            for p in tier_pool
            if not self._is_job_excluded(p, chosen_ids, chosen_sigs, None)
        ]
        needed = min(self.slot_count - len(chosen), len(overflow_pool))
        if needed > 0:
            chosen.extend(
                self.clone_job(job) for job in random.sample(overflow_pool, needed)
            )

        self.available_jobs = chosen