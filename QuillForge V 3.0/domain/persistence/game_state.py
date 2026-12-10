"""Headless player state cache, progression rules, and typed domain events."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List, Optional, Tuple

__all__ = [
    "EXP_PER_LEVEL_STEP",
    "MAX_STREAK_DAYS",
    "STREAK_STEP_BONUS",
    "BalanceUpdated",
    "PlayerLevelUp",
    "AchievementUnlocked",
    "PublishStreakUpdated",
    "SpecialJobUpdated",
    "SpecialJobCompleted",
    "ActiveContractsUpdated",
    "SaveSlotReset",
    "GameState",
]

#: Experience points multiplier per writer level (Level N requires N * 250 EXP).
EXP_PER_LEVEL_STEP: int = 250

#: Maximum consecutive days counted toward the daily publishing multiplier.
MAX_STREAK_DAYS: int = 7

#: Payout bonus added per consecutive streak day beyond Day 1 (+10%/day up to +60%).
STREAK_STEP_BONUS: float = 0.10


@dataclass(frozen=True)
class BalanceUpdated:
    """Emitted whenever the player's coin balance changes."""

    new_balance: int
    delta: int


@dataclass(frozen=True)
class PlayerLevelUp:
    """Emitted when accumulated EXP advances the player's writer level."""

    new_level: int


@dataclass(frozen=True)
class AchievementUnlocked:
    """Emitted when a new achievement ID is recorded for the active slot."""

    achievement_id: str


@dataclass(frozen=True)
class PublishStreakUpdated:
    """Emitted when a draft publication updates or refreshes the daily streak."""

    streak_days: int
    multiplier: float
    last_publish_date: str


@dataclass(frozen=True)
class SpecialJobUpdated:
    """Emitted when an NPC special writing job changes lifecycle status."""

    job_id: Optional[str]
    status: Optional[str]


@dataclass(frozen=True)
class SpecialJobCompleted:
    """Emitted after turning in a completed NPC special writing job."""

    job_id: str
    payout: int
    exp_reward: int
    grade: str
    score: int


@dataclass(frozen=True)
class ActiveContractsUpdated:
    """Emitted when the active contract queue changes."""

    contracts: List[dict]


@dataclass(frozen=True)
class SaveSlotReset:
    """Emitted after wiping all progress in a save slot."""

    slot_name: str


@dataclass
class GameState:
    """In-memory write-through cache for zero-latency HUD and rule evaluations."""

    coins: int = 0
    level: int = 1
    exp: int = 0
    publish_streak: int = 0
    last_publish_date: str = ""

    def reset(self) -> None:
        """Resets cached player statistics to starting defaults."""
        self.coins = 0
        self.level = 1
        self.exp = 0
        self.publish_streak = 0
        self.last_publish_date = ""

    def sync(
        self,
        coins: int,
        level: int,
        exp: int,
        publish_streak: int = 0,
        last_publish_date: str = "",
    ) -> None:
        """Overwrites cached stats from authoritative database values."""
        self.coins = int(coins)
        self.level = max(1, int(level))
        self.exp = max(0, int(exp))
        self.publish_streak = max(0, min(MAX_STREAK_DAYS, int(publish_streak)))
        self.last_publish_date = str(last_publish_date or "")

    def can_afford(self, cost: int) -> bool:
        """Returns True if the player holds at least ``cost`` coins."""
        return self.coins >= max(0, int(cost))

    def compute_exp_gain(self, gain: int) -> Tuple[int, int, bool]:
        """Calculates updated ``(new_level, new_exp, leveled_up)`` without mutating state."""
        new_exp = self.exp + int(gain)
        new_level = self.level
        while new_exp >= new_level * EXP_PER_LEVEL_STEP:
            new_level += 1
        return new_level, new_exp, new_level > self.level

    @staticmethod
    def streak_multiplier_for_days(streak_days: int) -> float:
        """Maps a 1..7 day streak onto a ``1.0x``..``1.6x`` payout multiplier."""
        clamped = max(1, min(MAX_STREAK_DAYS, int(streak_days)))
        return round(1.0 + (clamped - 1) * STREAK_STEP_BONUS, 2)

    def preview_publish_streak(
        self, today: Optional[date] = None
    ) -> Tuple[int, float, str]:
        """Computes ``(effective_streak_days, multiplier, today_iso)`` if published today."""
        current_day = today or date.today()
        today_iso = current_day.isoformat()

        if not self.last_publish_date:
            return 1, self.streak_multiplier_for_days(1), today_iso

        try:
            prev_day = date.fromisoformat(self.last_publish_date)
        except ValueError:
            return 1, self.streak_multiplier_for_days(1), today_iso

        delta_days = (current_day - prev_day).days
        if delta_days == 0:
            effective = max(1, min(MAX_STREAK_DAYS, self.publish_streak or 1))
        elif delta_days == 1:
            effective = min(MAX_STREAK_DAYS, max(1, self.publish_streak) + 1)
        else:
            effective = 1

        return effective, self.streak_multiplier_for_days(effective), today_iso

    def active_publish_streak(self, today: Optional[date] = None) -> int:
        """Returns the live unbroken streak count (0 if never published or expired)."""
        if self.publish_streak <= 0 or not self.last_publish_date:
            return 0
        current_day = today or date.today()
        try:
            prev_day = date.fromisoformat(self.last_publish_date)
        except ValueError:
            return 0
        if (current_day - prev_day).days <= 1:
            return min(MAX_STREAK_DAYS, self.publish_streak)
        return 0