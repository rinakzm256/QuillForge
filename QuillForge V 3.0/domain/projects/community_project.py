"""Pure domain model and lifecycle rules for QuillForge community projects."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

__all__ = ["CommunityProject"]


@dataclass
class CommunityProject:
    """Domain model representing a civic restoration or community infrastructure project."""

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

    # Declarative World Hooks (map layers, transitions, NPC spawns)
    world_effects: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: Dict[str, Any]) -> CommunityProject:
        """Hydrates a CommunityProject from modern nested or legacy flat JSON schemas."""
        req = raw.get("requirements") if isinstance(raw.get("requirements"), dict) else {}
        perk = raw.get("perk") if isinstance(raw.get("perk"), dict) else {}
        world_fx = (
            raw.get("world_effects") if isinstance(raw.get("world_effects"), dict) else {}
        )

        prereqs_raw = req.get("prereqs", raw.get("prereqs", []))
        prereqs = [str(p) for p in prereqs_raw] if isinstance(prereqs_raw, list) else []

        steps_raw = raw.get("donation_steps", [25, 100])
        steps = (
            [max(1, int(s)) for s in steps_raw if int(s) > 0]
            if isinstance(steps_raw, list)
            else [25, 100]
        )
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
            min_published=max(
                0, int(req.get("min_published", raw.get("min_published", 0)))
            ),
            perk_id=str(perk.get("id", raw.get("perk_id", ""))),
            perk_name=str(perk.get("name", raw.get("perk_name", ""))),
            perk_desc=str(perk.get("desc", raw.get("perk_desc", raw.get("perk", "")))),
            perk_type=str(perk.get("type", raw.get("perk_type", ""))),
            perk_value=float(perk.get("value", raw.get("perk_value", 0.0))),
            perk_genres=genres,
            world_effects=dict(world_fx),
        )

    def remaining_cost(self, invested_amount: int) -> int:
        """Returns non-negative coins still needed to reach ``self.goal``."""
        return max(0, self.goal - max(0, int(invested_amount)))

    def progress_ratio(self, invested_amount: int) -> float:
        """Returns normalized funding progress clamped to ``[0.0, 1.0]``."""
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
        """Evaluates prerequisite projects and writer progression gates."""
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
        """Resolves lifecycle status (COMPLETED, ACCEPTED, AVAILABLE, or LOCKED)."""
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