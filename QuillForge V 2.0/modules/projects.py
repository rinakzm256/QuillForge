"""Domain models and shared catalog service for QuillForge community projects.

Single Responsibility:
    Defines the `CommunityProject` data model and `ProjectCatalog` registry/query
    service responsible for hydrating `data/community_projects.json`, evaluating
    project lifecycle states (`LOCKED`, `AVAILABLE`, `ACCEPTED`, `COMPLETED`),
    tracking acceptance/investment progress through `SaveManager`, and aggregating
    active gameplay perks for completed projects.

Architecture & Coupling:
    - Shared domain/service module consumed by `AchievementsView`, `NPCMenuView`,
      `JobBoardView`, `SimulatedJudge`, and `WorldEngine`.
    - Reads live progression and funding records from `SaveManager` via duck-typed
      query methods (`get_player_progression`, `get_published_works`,
      `get_project_investment`, `is_project_completed`, `is_project_accepted`,
      `accept_project`) with safe defaults when running detached or in tests.
    - Does not emit or subscribe to `EventBus` events directly; state mutations are
      persisted through `SaveManager` and queried on demand.

Dependencies:
    - Standard library: `dataclasses`, `json`, `os`, `typing`
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from typing import Any, Dict, List, Optional, Set, Tuple


# ==========================================================================
# DOMAIN MODEL
# ==========================================================================


@dataclass
class CommunityProject:
    """Reusable OOP domain model representing a community restoration/civic project.

    Attributes:
        id: Unique project identifier matching `data/community_projects.json` and
            SQLite `funded_projects.project_id`.
        tier: Progression tier (`1` = grassroots through `3+` = landmark).
        category: Thematic grouping key (e.g., `"civic_archive"`, `"local_media"`).
        location: World map area or landmark key associated with the project.
        sponsor_npc_id: Identifier of the NPC who pitches and accepts donations for
            this project.
        title: Human-readable display title shown in UI cards and dialogue.
        tagline: Short one-line summary used in compact UI headers.
        desc: Full narrative description of the restoration project.
        goal: Total coin contribution required to complete the project.
        donation_steps: Preset coin increment buttons offered during donation flows.
        prereqs: List of prerequisite `project_id` strings that must be completed first.
        min_level: Minimum writer level required to unlock the project.
        min_published: Minimum archived manuscripts required to unlock the project.
        perk_id: Unique identifier for the passive reward unlocked on completion.
        perk_name: Display name of the unlocked passive reward.
        perk_desc: Player-facing description of the passive reward effect.
        perk_type: System rule key evaluated by `ProjectCatalog` perk aggregators
            (e.g., `"keyword_bonus"`, `"word_count_bonus"`,
            `"genre_pay_multiplier"`, `"global_pay_multiplier"`,
            `"flat_royalty_bonus"`, `"score_multiplier_bonus"`,
            `"unlock_publisher_tiers"`).
        perk_value: Numeric magnitude associated with `perk_type`.
        perk_genres: Optional genre whitelist when `perk_type == "genre_pay_multiplier"`.
        world_effects: Declarative map/world hooks (map layer toggles, unlocked
            transitions, NPC spawns, dialogue flags) triggered upon completion.
    """

    id: str
    tier: int = 1
    category: str = "civic"
    location: str = ""
    sponsor_npc_id: str = ""
    title: str = "Community Project"
    tagline: str = ""
    desc: str = ""
    goal: int = 500
    donation_steps: List[int] = field(default_factory=lambda: [25, 100])

    # Progression & Prerequisite Gates
    prereqs: List[str] = field(default_factory=list)
    min_level: int = 1
    min_published: int = 0

    # Reward / Perk Metadata
    perk_id: str = ""
    perk_name: str = ""
    perk_desc: str = ""
    perk_type: str = ""
    perk_value: float = 0.0
    perk_genres: List[str] = field(default_factory=list)

    # Declarative World Hooks (Map layers, transitions, NPC spawns)
    world_effects: Dict[str, Any] = field(default_factory=dict)

    # ------------------------------------------------------------------
    # Schema Hydration
    # ------------------------------------------------------------------

    @classmethod
    def from_dict(cls, raw: Dict[str, Any]) -> CommunityProject:
        """Hydrates a `CommunityProject` from modern nested or legacy flat JSON schemas.

        Args:
            raw: Raw dictionary parsed from a project entry in `community_projects.json`.

        Returns:
            A validated `CommunityProject` instance with normalized types and bounds.
        """
        req = raw.get("requirements") if isinstance(raw.get("requirements"), dict) else {}
        perk = raw.get("perk") if isinstance(raw.get("perk"), dict) else {}
        world_fx = raw.get("world_effects") if isinstance(raw.get("world_effects"), dict) else {}

        prereqs_raw = req.get("prereqs", raw.get("prereqs", []))
        prereqs = [str(p) for p in prereqs_raw] if isinstance(prereqs_raw, list) else []

        # Sanitize donation step presets so UI buttons never receive <= 0 values
        steps_raw = raw.get("donation_steps", [25, 100])
        steps = [max(1, int(s)) for s in steps_raw if int(s) > 0] if isinstance(steps_raw, list) else [25, 100]
        if not steps:
            steps = [25, 100]

        genres_raw = perk.get("genres", raw.get("perk_genres", []))
        genres = [str(g) for g in genres_raw] if isinstance(genres_raw, list) else []

        return cls(
            id=str(raw.get("id", "")),
            tier=max(1, int(raw.get("tier", 1))),
            category=str(raw.get("category", "civic")),
            location=str(raw.get("location", "")),
            sponsor_npc_id=str(raw.get("sponsor_npc_id", "")),
            title=str(raw.get("title", raw.get("name", "Community Project"))),
            tagline=str(raw.get("tagline", "")),
            desc=str(raw.get("desc", raw.get("description", ""))),
            goal=max(1, int(raw.get("goal", raw.get("target", raw.get("cost", 500))))),
            donation_steps=steps,
            prereqs=prereqs,
            min_level=max(1, int(req.get("min_level", raw.get("min_level", 1)))),
            min_published=max(0, int(req.get("min_published", raw.get("min_published", 0)))),
            perk_id=str(perk.get("id", raw.get("perk_id", ""))),
            perk_name=str(perk.get("name", raw.get("perk_name", ""))),
            perk_desc=str(perk.get("desc", raw.get("perk_desc", raw.get("perk", "")))),
            perk_type=str(perk.get("type", raw.get("perk_type", ""))),
            perk_value=float(perk.get("value", raw.get("perk_value", 0.0))),
            perk_genres=genres,
            world_effects=dict(world_fx),
        )

    # ------------------------------------------------------------------
    # Funding & Lifecycle Evaluation
    # ------------------------------------------------------------------

    def remaining_cost(self, invested_amount: int) -> int:
        """Computes coins still needed to reach the project's funding goal.

        Args:
            invested_amount: Coins contributed toward this project so far.

        Returns:
            Non-negative remaining coin balance (`0` once fully funded).
        """
        return max(0, self.goal - max(0, int(invested_amount)))

    def progress_ratio(self, invested_amount: int) -> float:
        """Computes normalized funding progress in `[0.0, 1.0]`.

        Args:
            invested_amount: Coins contributed toward this project so far.

        Returns:
            Clamped progress ratio between `0.0` and `1.0`.
        """
        if self.goal <= 0:
            return 1.0
        return min(1.0, max(0.0, int(invested_amount) / float(self.goal)))

    def check_unlocked(
        self,
        completed_ids: Set[str],
        player_level: int = 1,
        published_count: int = 0,
        title_lookup: Optional[Dict[str, str]] = None,
    ) -> Tuple[bool, str]:
        """Evaluates prerequisite projects and writer progression gates.

        Args:
            completed_ids: Set of project IDs already marked completed.
            player_level: Current writer level from `SaveManager`.
            published_count: Total published manuscripts in the player's portfolio.
            title_lookup: Optional `project_id -> title` map for human-readable
                prerequisite lock labels.

        Returns:
            Tuple of `(is_unlocked, lock_reason)` where `lock_reason` is `""` when
            unlocked or a formatted `"Requires: ..."` string when locked.
        """
        missing_reasons: List[str] = []

        missing_prereqs = [pid for pid in self.prereqs if pid not in completed_ids]
        if missing_prereqs:
            names = [
                (title_lookup[pid] if title_lookup and pid in title_lookup else pid)
                for pid in missing_prereqs
            ]
            missing_reasons.append("Complete " + " & ".join(names))

        if player_level < self.min_level:
            missing_reasons.append(f"Writer Lv. {self.min_level}")

        if published_count < self.min_published:
            missing_reasons.append(f"{self.min_published} Published Works")

        if missing_reasons:
            return False, "Requires: " + ", ".join(missing_reasons)
        return True, ""

    def resolve_status(
        self,
        is_accepted: bool,
        invested_amount: int,
        is_completed: bool,
        completed_ids: Set[str],
        player_level: int = 1,
        published_count: int = 0,
        title_lookup: Optional[Dict[str, str]] = None,
    ) -> Tuple[str, str]:
        """Resolves canonical lifecycle state for UI cards and NPC menus.

        States:
            - `COMPLETED`: Goal funded or explicitly marked completed.
            - `ACCEPTED`: Unlocked and accepted by the player (or already funded > 0).
            - `AVAILABLE`: Unlocked and ready to be accepted from its sponsor NPC.
            - `LOCKED`: Gated behind prerequisite projects or writer progression.

        Args:
            is_accepted: Whether the player has accepted this project.
            invested_amount: Current coin investment recorded for this project.
            is_completed: Explicit completion flag from `SaveManager`.
            completed_ids: Set of all completed project IDs.
            player_level: Current writer level.
            published_count: Total published works count.
            title_lookup: Optional `project_id -> title` map for lock tooltips.

        Returns:
            Tuple of `(status, lock_reason)`.
        """
        if is_completed or invested_amount >= self.goal:
            return "COMPLETED", ""

        unlocked, lock_reason = self.check_unlocked(
            completed_ids=completed_ids,
            player_level=player_level,
            published_count=published_count,
            title_lookup=title_lookup,
        )
        if not unlocked:
            return "LOCKED", lock_reason

        if is_accepted or invested_amount > 0:
            return "ACCEPTED", ""

        return "AVAILABLE", ""


# ==========================================================================
# SHARED REGISTRY & PERK QUERY SERVICE
# ==========================================================================


class ProjectCatalog:
    """Shared registry & query service for `CommunityProject` objects, state, and active perks.

    Attributes:
        save_manager: Optional `SaveManager` reference used for live progression,
            acceptance, and funding lookups.
        json_path: Relative or absolute filesystem path to `community_projects.json`.
    """

    def __init__(
        self,
        save_manager: Optional[Any] = None,
        json_path: str = "data/community_projects.json",
    ) -> None:
        """Initializes the catalog and loads project definitions from disk.

        Args:
            save_manager: Active `SaveManager` instance (can be swapped on slot load).
            json_path: Path to the JSON catalog file.
        """
        self.save_manager = save_manager
        self.json_path = json_path
        self._projects_by_id: Dict[str, CommunityProject] = {}
        self._ordered_ids: List[str] = []
        # Session fallback for acceptance when SaveManager hasn't persisted `is_accepted` yet
        self._fallback_accepted_ids: Set[str] = set()
        self.reload()

    def _resolve_json_path(self) -> str:
        """Resolves `json_path` relative to CWD or the QuillForge project root."""
        if os.path.isabs(self.json_path) or os.path.exists(self.json_path):
            return self.json_path
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return os.path.join(base_dir, self.json_path)

    def reload(self) -> None:
        """Loads and hydrates all `CommunityProject` objects from JSON."""
        self._projects_by_id.clear()
        self._ordered_ids.clear()

        full_path = self._resolve_json_path()
        if not os.path.isfile(full_path):
            return

        try:
            with open(full_path, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
            items = raw.get("projects", raw) if isinstance(raw, dict) else raw
            if isinstance(items, list):
                for entry in items:
                    if isinstance(entry, dict) and entry.get("id"):
                        proj = CommunityProject.from_dict(entry)
                        self._projects_by_id[proj.id] = proj
                        self._ordered_ids.append(proj.id)
        except Exception as exc:
            print(f"[ProjectCatalog Warning] Failed to load '{full_path}': {exc}")

    # ------------------------------------------------------------------
    # Catalog Lookups
    # ------------------------------------------------------------------

    def get(self, project_id: str) -> Optional[CommunityProject]:
        """Returns the `CommunityProject` matching `project_id`, or `None`."""
        return self._projects_by_id.get(project_id)

    def all_projects(self) -> List[CommunityProject]:
        """Returns all hydrated projects in their JSON declaration order."""
        return [self._projects_by_id[pid] for pid in self._ordered_ids]

    def title_lookup(self) -> Dict[str, str]:
        """Returns a `{project_id: title}` dictionary for prerequisite formatting."""
        return {pid: proj.title for pid, proj in self._projects_by_id.items()}

    def get_projects_for_npc(
        self,
        npc_id: str,
        offered_project_ids: Optional[List[str]] = None,
    ) -> List[CommunityProject]:
        """Returns projects explicitly offered by an NPC or sponsored by `npc_id`.

        Args:
            npc_id: Identifier of the interacting NPC.
            offered_project_ids: Optional explicit ID whitelist from the NPC's JSON.
                When provided, preserves the NPC's specified ordering.

        Returns:
            Ordered list of `CommunityProject` objects associated with the NPC.
        """
        if offered_project_ids:
            resolved: List[CommunityProject] = []
            for pid in offered_project_ids:
                proj = self._projects_by_id.get(pid)
                if proj is not None:
                    resolved.append(proj)
            return resolved

        return [
            proj for proj in self.all_projects() if proj.sponsor_npc_id == npc_id
        ]

    # ------------------------------------------------------------------
    # Live SaveManager Progression & State Queries
    # ------------------------------------------------------------------

    def get_player_level(self) -> int:
        """Queries current writer level from `SaveManager` (defaults to `1`)."""
        if not self.save_manager:
            return 1
        if hasattr(self.save_manager, "get_player_progression"):
            try:
                lvl, _ = self.save_manager.get_player_progression()
                return max(1, int(lvl))
            except Exception:
                pass
        for attr in ("player_level", "level", "_cached_level"):
            if hasattr(self.save_manager, attr):
                try:
                    return max(1, int(getattr(self.save_manager, attr)))
                except Exception:
                    pass
        return 1

    def get_published_count(self) -> int:
        """Queries total published manuscript count from `SaveManager`."""
        if not self.save_manager:
            return 0
        if hasattr(self.save_manager, "get_published_works"):
            try:
                works = self.save_manager.get_published_works()
                return len(works) if works is not None else 0
            except Exception:
                return 0
        return 0

    def get_invested_amount(self, project_id: str) -> int:
        """Returns coins invested in `project_id` from `SaveManager`."""
        if self.save_manager and hasattr(self.save_manager, "get_project_investment"):
            try:
                return max(0, int(self.save_manager.get_project_investment(project_id)))
            except Exception:
                return 0
        return 0

    def is_completed(self, project_id: str) -> bool:
        """Returns `True` if `project_id` has met its goal or is flagged completed."""
        proj = self.get(project_id)
        invested = self.get_invested_amount(project_id)
        if proj and invested >= proj.goal:
            return True
        if self.save_manager and hasattr(self.save_manager, "is_project_completed"):
            try:
                return bool(self.save_manager.is_project_completed(project_id))
            except Exception:
                return False
        return False

    def get_completed_ids(self) -> Set[str]:
        """Returns the set of all completed `project_id` strings."""
        return {pid for pid in self._ordered_ids if self.is_completed(pid)}

    def is_accepted(self, project_id: str) -> bool:
        """Returns `True` if `project_id` is completed, funded, or explicitly accepted."""
        if self.is_completed(project_id) or self.get_invested_amount(project_id) > 0:
            return True
        if self.save_manager and hasattr(self.save_manager, "is_project_accepted"):
            try:
                if bool(self.save_manager.is_project_accepted(project_id)):
                    return True
            except Exception:
                pass
        return project_id in self._fallback_accepted_ids

    def accept_project(self, project_id: str) -> bool:
        """Marks an unlocked project as explicitly accepted by the player.

        Args:
            project_id: Target project identifier.

        Returns:
            `True` if the project exists, is unlocked, and was marked accepted;
            `False` otherwise.
        """
        proj = self.get(project_id)
        if proj is None:
            return False

        status, _ = self.get_project_status(project_id)
        if status == "LOCKED":
            return False

        self._fallback_accepted_ids.add(project_id)
        if self.save_manager and hasattr(self.save_manager, "accept_project"):
            try:
                self.save_manager.accept_project(project_id)
            except Exception as exc:
                print(f"[ProjectCatalog Warning] SaveManager.accept_project failed: {exc}")
        return True

    def get_project_status(self, project_id: str) -> Tuple[str, str]:
        """Returns `(status, lock_reason)` for `project_id`."""
        proj = self.get(project_id)
        if proj is None:
            return "LOCKED", "Unknown project"

        return proj.resolve_status(
            is_accepted=self.is_accepted(project_id),
            invested_amount=self.get_invested_amount(project_id),
            is_completed=self.is_completed(project_id),
            completed_ids=self.get_completed_ids(),
            player_level=self.get_player_level(),
            published_count=self.get_published_count(),
            title_lookup=self.title_lookup(),
        )

    # ------------------------------------------------------------------
    # Active Perk Evaluation API (Consumed by Judge, JobBoard, World)
    # ------------------------------------------------------------------

    def get_completed_projects(self) -> List[CommunityProject]:
        """Returns all completed `CommunityProject` instances in catalog order."""
        return [proj for proj in self.all_projects() if self.is_completed(proj.id)]

    def get_keyword_bonus(self) -> float:
        """Returns additive evaluation score weight from completed keyword perks."""
        bonus = 0.0
        for proj in self.get_completed_projects():
            if proj.perk_type == "keyword_bonus":
                bonus += proj.perk_value
        return bonus

    def get_word_count_bonus(self) -> float:
        """Returns additive word-count multiplier bonus from completed projects."""
        bonus = 0.0
        for proj in self.get_completed_projects():
            if proj.perk_type == "word_count_bonus":
                bonus += proj.perk_value
        return bonus

    def get_genre_pay_multiplier(self, genre: str) -> float:
        """Returns additive payout multiplier from all completed genre + global perks.

        Args:
            genre: Contract genre string (case-insensitive).

        Returns:
            Sum of matching `genre_pay_multiplier` and `global_pay_multiplier` values.
        """
        bonus = 0.0
        target = (genre or "").strip().lower()
        for proj in self.get_completed_projects():
            if proj.perk_type == "global_pay_multiplier":
                bonus += proj.perk_value
            elif proj.perk_type == "genre_pay_multiplier":
                allowed = {g.strip().lower() for g in proj.perk_genres}
                if not allowed or target in allowed:
                    bonus += proj.perk_value
        return bonus

    def get_royalty_bonus(self) -> int:
        """Returns total flat royalty coins added per approved submission."""
        total = 0
        for proj in self.get_completed_projects():
            if proj.perk_type == "flat_royalty_bonus":
                total += int(round(proj.perk_value))
        return total

    def get_score_multiplier_bonus(self) -> float:
        """Returns additive evaluation score multiplier from completed projects."""
        bonus = 0.0
        for proj in self.get_completed_projects():
            if proj.perk_type == "score_multiplier_bonus":
                bonus += proj.perk_value
        return bonus

    def get_max_unlocked_publisher_tier(self, base_max_tier: int = 2) -> int:
        """Returns highest publisher difficulty tier unlocked by completed projects.

        Args:
            base_max_tier: Default maximum tier available before any unlock perks.

        Returns:
            Highest unlocked integer publisher tier (e.g., `2` by default, `4` once
            `unlock_publisher_tiers` completes).
        """
        tier = base_max_tier
        for proj in self.get_completed_projects():
            if proj.perk_type == "unlock_publisher_tiers":
                tier = max(tier, int(round(proj.perk_value)))
        return tier