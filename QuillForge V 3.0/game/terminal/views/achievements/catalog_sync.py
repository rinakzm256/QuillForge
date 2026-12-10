"""Project catalog hydration, SaveManager state synchronization, and card view-models."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set, Tuple, Union

from domain.projects import CommunityProject, ProjectCatalog

__all__ = [
    "FALLBACK_PROJECTS",
    "ProjectDisplayData",
    "ProjectProgressTracker",
]

#: Canonical fallback definitions used only if data/community_projects.json is missing.
FALLBACK_PROJECTS: List[Dict[str, Any]] = [
    {
        "id": "proj_library",
        "tier": 1,
        "title": "Town Library Renovation",
        "desc": "Fund the restoration and expansion of the community book archive.",
        "goal": 500,
        "perk_name": "Archival Research Access",
        "perk_desc": "+15% Pay bonus on Cozy, Historical, and Mystery assignments.",
    },
    {
        "id": "proj_cafe",
        "tier": 1,
        "title": "Writers' Coffee House",
        "desc": "Establish a late-night hub with strong espresso for sci-fi & tech writers.",
        "goal": 750,
        "perk_name": "Late-Night Espresso Blend",
        "perk_desc": "+15% Pay bonus on Sci-Fi, Cyberpunk, and Tech assignments.",
    },
    {
        "id": "proj_newspaper",
        "tier": 1,
        "title": "Local Gazette Revival",
        "desc": "Save the town newspaper to give local writers regular syndication work.",
        "goal": 1000,
        "perk_name": "Town Syndicate Column",
        "perk_desc": "+$25 flat syndication royalty per approved submission.",
    },
    {
        "id": "proj_press",
        "tier": 2,
        "title": "Indie Co-op Printing Press",
        "desc": "Establish a local co-op press for independent zines and manuscripts.",
        "goal": 1800,
        "prereqs": ["proj_library", "proj_newspaper"],
        "min_level": 2,
        "perk_name": "Publisher Guild Accreditation",
        "perk_desc": "Unlocks Tier 3 & Tier 4 publishers on the Job Board.",
    },
    {
        "id": "proj_workshop",
        "tier": 2,
        "title": "Youth Writers Guild",
        "desc": "Sponsor writing workshops, critique circles, and supplies for young authors.",
        "goal": 2500,
        "prereqs": ["proj_library", "proj_cafe"],
        "min_level": 3,
        "perk_name": "Editorial Craft Mastery",
        "perk_desc": "+0.15x Multiplier to manuscript evaluation scores.",
    },
    {
        "id": "proj_sanctuary",
        "tier": 3,
        "title": "Mountain Writers' Sanctuary",
        "desc": "Build a quiet alpine retreat center for deep focus and long-form works.",
        "goal": 5000,
        "prereqs": ["proj_press", "proj_workshop"],
        "min_level": 4,
        "perk_name": "Alpine Retreat Fellowship",
        "perk_desc": "+20% Global pay bonus and +200 Max Words cap on all contracts.",
    },
]


@dataclass(frozen=True)
class ProjectDisplayData:
    """Normalized lifecycle state and funding metrics for a single project card."""

    id: str
    title: str
    desc: str
    perk_name: str
    perk: str
    tier: int
    goal: int
    invested: int
    status: str
    lock_reason: str
    is_completed: bool
    is_accepted: bool
    is_locked: bool


class ProjectProgressTracker:
    """Dirty-flagged state cache synchronizing ``ProjectCatalog`` with ``SaveManager``."""

    def __init__(
        self,
        save_manager: Optional[Any] = None,
        json_path: str = "data/community_projects.json",
        project_catalog: Optional[ProjectCatalog] = None,
    ) -> None:
        self.save_manager = save_manager
        self.json_path = json_path
        self.project_catalog: ProjectCatalog = (
            project_catalog
            if project_catalog is not None
            else ProjectCatalog(
                save_manager=save_manager,
                json_path=self.resolve_json_path(),
            )
        )

        self.projects: List[CommunityProject] = []
        self.all_achievements: List[Dict[str, Any]] = []
        self.completed_project_ids: Set[str] = set()
        self.accepted_project_ids: Set[str] = set()
        self.project_investments: Dict[str, int] = {}
        self.project_states: Dict[str, Tuple[str, str]] = {}

        self.dirty: bool = True
        self._last_save_manager_id: int = id(save_manager)

    def mark_dirty(self) -> None:
        """Flags cached project progress stale so the next draw refreshes once."""
        self.dirty = True

    def needs_refresh(self, active_save_manager: Optional[Any]) -> bool:
        """Returns True if dirty or if ``save_manager`` instance changed."""
        return self.dirty or (id(active_save_manager) != self._last_save_manager_id)

    def resolve_project_root(self) -> str:
        """Locates the repository root directory containing ``data/``."""
        here = os.path.abspath(__file__)
        for levels_up in (5, 4, 3):
            candidate = here
            for _ in range(levels_up):
                candidate = os.path.dirname(candidate)
            if os.path.isdir(os.path.join(candidate, "data")):
                return candidate
        return os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(here))))
        )

    def resolve_json_path(self) -> str:
        """Resolves the first existing community projects JSON file path."""
        base_dir = self.resolve_project_root()
        candidates = [
            (
                self.json_path
                if os.path.isabs(self.json_path)
                else os.path.join(base_dir, self.json_path)
            ),
            os.path.join(base_dir, "data", "community_projects.json"),
            os.path.join(base_dir, "data", "achievements.json"),
        ]
        for path in candidates:
            if os.path.exists(path):
                return path
        return candidates[0]

    def load_projects(self) -> None:
        """Loads ``CommunityProject`` objects via ``ProjectCatalog`` or built-in defaults."""
        self.project_catalog.json_path = self.resolve_json_path()
        self.project_catalog.save_manager = self.save_manager
        self.project_catalog.reload()

        loaded_projects = self.project_catalog.all_projects()
        if not loaded_projects:
            loaded_projects = [
                CommunityProject.from_dict(entry) for entry in FALLBACK_PROJECTS
            ]

        self.projects = loaded_projects
        self.all_achievements = [
            {
                "id": proj.id,
                "tier": proj.tier,
                "title": proj.title,
                "desc": proj.desc,
                "goal": proj.goal,
                "perk_name": proj.perk_name,
                "perk_desc": proj.perk_desc,
                "prereqs": list(proj.prereqs),
                "min_level": proj.min_level,
            }
            for proj in self.projects
        ]
        self.dirty = True

    def refresh(self) -> None:
        """Synchronizes acceptance, lock status, investment, and completion in one O(N) pass."""
        self.completed_project_ids.clear()
        self.accepted_project_ids.clear()
        self.project_investments.clear()
        self.project_states.clear()

        self.project_catalog.save_manager = self.save_manager

        if hasattr(self.project_catalog, "get_all_project_statuses"):
            snapshot = self.project_catalog.get_all_project_statuses()
            for proj in self.projects:
                if not proj.id:
                    continue
                invested, status, lock_reason = snapshot.get(
                    proj.id, (0, "AVAILABLE", "")
                )
                if invested >= proj.goal:
                    status = "COMPLETED"
                    lock_reason = ""

                self.project_investments[proj.id] = invested
                self.project_states[proj.id] = (status, lock_reason)

                if status == "COMPLETED":
                    self.completed_project_ids.add(proj.id)
                    self.accepted_project_ids.add(proj.id)
                elif status == "ACCEPTED":
                    self.accepted_project_ids.add(proj.id)
        else:
            completed_ids = self.project_catalog.get_completed_ids()
            player_level = self.project_catalog.get_player_level()
            published_count = self.project_catalog.get_published_count()
            title_lookup = self.project_catalog.title_lookup()

            for proj in self.projects:
                if not proj.id:
                    continue
                invested = self.project_catalog.get_invested_amount(proj.id)
                is_completed = (proj.id in completed_ids) or (invested >= proj.goal)
                is_accepted = is_completed or self.project_catalog.is_accepted(proj.id)
                status, lock_reason = proj.resolve_status(
                    is_accepted=is_accepted,
                    invested_amount=invested,
                    is_completed=is_completed,
                    completed_ids=completed_ids,
                    player_level=player_level,
                    published_count=published_count,
                    title_lookup=title_lookup,
                )

                self.project_investments[proj.id] = invested
                self.project_states[proj.id] = (status, lock_reason)

                if status == "COMPLETED":
                    self.completed_project_ids.add(proj.id)
                    self.accepted_project_ids.add(proj.id)
                elif status == "ACCEPTED":
                    self.accepted_project_ids.add(proj.id)

        self.dirty = False
        self._last_save_manager_id = id(self.save_manager)

    def build_display_data(
        self, entry: Union[CommunityProject, Dict[str, Any]]
    ) -> ProjectDisplayData:
        """Normalizes lifecycle state and live investment data for a project card."""
        if isinstance(entry, CommunityProject):
            proj_id = entry.id
            title = entry.title
            desc = entry.desc
            perk_name = entry.perk_name
            perk = entry.perk_desc
            tier = entry.tier
            goal = max(1, entry.goal)
            invested = self.project_investments.get(proj_id, 0)
            status, lock_reason = self.project_states.get(proj_id, ("AVAILABLE", ""))
        else:
            proj_id = str(entry.get("id", ""))
            title = str(entry.get("title", entry.get("name", "Community Project")))
            desc = str(
                entry.get("desc", entry.get("description", "No description available."))
            )
            perk_name = str(entry.get("perk_name", ""))
            perk = str(entry.get("perk_desc", entry.get("perk", "")))
            tier = int(entry.get("tier", 1))
            goal = max(
                1,
                int(entry.get("goal", entry.get("target", entry.get("target_amount", 500)))),
            )
            invested = self.project_investments.get(
                proj_id, int(entry.get("invested", 0))
            )
            if proj_id in self.project_states:
                status, lock_reason = self.project_states[proj_id]
            elif (
                entry.get("completed", False)
                or entry.get("unlocked", False)
                or (proj_id in self.completed_project_ids)
                or (invested >= goal)
            ):
                status, lock_reason = "COMPLETED", ""
            elif proj_id in self.accepted_project_ids or invested > 0:
                status, lock_reason = "ACCEPTED", ""
            else:
                status, lock_reason = "AVAILABLE", ""

        if invested >= goal:
            status = "COMPLETED"
            lock_reason = ""

        return ProjectDisplayData(
            id=proj_id,
            title=title,
            desc=desc,
            perk_name=perk_name,
            perk=perk,
            tier=tier,
            goal=goal,
            invested=invested,
            status=status,
            lock_reason=lock_reason,
            is_completed=(status == "COMPLETED"),
            is_accepted=(status in ("ACCEPTED", "COMPLETED")),
            is_locked=(status == "LOCKED"),
        )