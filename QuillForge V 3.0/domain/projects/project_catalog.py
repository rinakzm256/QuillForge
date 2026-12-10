"""Headless catalog registry, state query service, and perk aggregator for projects."""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

from domain.projects.community_project import CommunityProject

__all__ = ["CommunityProject", "ProjectCatalog"]


class ProjectCatalog:
    """Loads community projects from JSON, evaluates state via SaveManager, and aggregates perks."""

    def __init__(
        self,
        save_manager: Optional[Any] = None,
        json_path: str = "data/community_projects.json",
    ) -> None:
        self.save_manager = save_manager
        self.json_path = json_path
        self._projects_by_id: Dict[str, CommunityProject] = {}
        self._ordered_ids: List[str] = []
        self._fallback_accepted_ids: Set[str] = set()
        self.reload()

    def _resolve_json_path(self) -> str:
        """Resolves ``json_path`` in PyInstaller's bundle, CWD, or the QuillForge project root."""
        if os.path.isabs(self.json_path):
            return self.json_path

        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            bundled = os.path.join(meipass, self.json_path)
            if os.path.exists(bundled):
                return bundled

        if os.path.exists(self.json_path):
            return self.json_path

        base_dir = meipass or os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        return os.path.join(base_dir, self.json_path)

    def reload(self) -> None:
        """Loads and hydrates all CommunityProject objects from JSON."""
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
                        project = CommunityProject.from_dict(entry)
                        self._projects_by_id[project.id] = project
                        self._ordered_ids.append(project.id)
        except Exception as exc:
            print(f"[ProjectCatalog Warning] Failed to load '{full_path}': {exc}")

    # ------------------------------------------------------------------
    # Catalog Lookups
    # ------------------------------------------------------------------

    def get(self, project_id: str) -> Optional[CommunityProject]:
        """Returns the CommunityProject matching ``project_id``, or None."""
        return self._projects_by_id.get(project_id)

    def all_projects(self) -> List[CommunityProject]:
        """Returns all hydrated projects in JSON declaration order."""
        return [self._projects_by_id[pid] for pid in self._ordered_ids]

    def title_lookup(self) -> Dict[str, str]:
        """Returns a ``{project_id: title}`` mapping for prerequisite formatting."""
        return {pid: proj.title for pid, proj in self._projects_by_id.items()}

    def get_projects_for_npc(
        self,
        npc_id: str,
        offered_project_ids: Optional[List[str]] = None,
    ) -> List[CommunityProject]:
        """Returns projects explicitly offered by an NPC or sponsored by ``npc_id``."""
        if offered_project_ids:
            resolved: List[CommunityProject] = []
            for pid in offered_project_ids:
                project = self._projects_by_id.get(pid)
                if project is not None:
                    resolved.append(project)
            return resolved

        return [proj for proj in self.all_projects() if proj.sponsor_npc_id == npc_id]

    # ------------------------------------------------------------------
    # Live SaveManager Progression & State Queries
    # ------------------------------------------------------------------

    def get_player_level(self) -> int:
        """Queries current writer level from SaveManager (defaults to 1)."""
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
        """Queries total published manuscript count from SaveManager."""
        if not self.save_manager:
            return 0
        if hasattr(self.save_manager, "get_published_count"):
            try:
                return max(0, int(self.save_manager.get_published_count()))
            except Exception:
                pass
        if hasattr(self.save_manager, "get_published_works"):
            try:
                works = self.save_manager.get_published_works()
                return len(works) if works is not None else 0
            except Exception:
                return 0
        return 0

    def get_invested_amount(self, project_id: str) -> int:
        """Returns coins invested in ``project_id`` from SaveManager."""
        if self.save_manager and hasattr(self.save_manager, "get_project_investment"):
            try:
                return max(0, int(self.save_manager.get_project_investment(project_id)))
            except Exception:
                return 0
        return 0

    def is_completed(self, project_id: str) -> bool:
        """Returns True if ``project_id`` has met its goal or is marked completed."""
        project = self.get(project_id)
        invested = self.get_invested_amount(project_id)
        if project and invested >= project.goal:
            return True
        if self.save_manager and hasattr(self.save_manager, "is_project_completed"):
            try:
                return bool(self.save_manager.is_project_completed(project_id))
            except Exception:
                return False
        return False

    def get_completed_ids(self) -> Set[str]:
        """Returns the set of all completed ``project_id`` strings."""
        return {pid for pid in self._ordered_ids if self.is_completed(pid)}

    def is_accepted(self, project_id: str) -> bool:
        """Returns True if ``project_id`` is completed, funded, or explicitly accepted."""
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
        """Marks an unlocked project as explicitly accepted by the player."""
        project = self.get(project_id)
        if project is None:
            return False

        status, _ = self.get_project_status(project_id)
        if status == "LOCKED":
            return False

        self._fallback_accepted_ids.add(project_id)
        if self.save_manager and hasattr(self.save_manager, "accept_project"):
            try:
                self.save_manager.accept_project(project_id)
            except Exception as exc:
                print(
                    f"[ProjectCatalog Warning] SaveManager.accept_project failed: {exc}"
                )
        return True

    def get_project_status(self, project_id: str) -> Tuple[str, str]:
        """Returns ``(status, lock_reason)`` for ``project_id``."""
        project = self.get(project_id)
        if project is None:
            return "LOCKED", "Unknown project"

        return project.resolve_status(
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
        """Returns all completed CommunityProject instances in catalog order."""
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
        """Returns additive payout multiplier from completed genre + global perks."""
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
        """Returns highest publisher difficulty tier unlocked by completed projects."""
        tier = base_max_tier
        for proj in self.get_completed_projects():
            if proj.perk_type == "unlock_publisher_tiers":
                tier = max(tier, int(round(proj.perk_value)))
        return tier