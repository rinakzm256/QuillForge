"""SQLite repository for player statistics and unlocked achievements."""

from __future__ import annotations

from typing import List, Tuple

from domain.persistence.save_schema import open_connection

__all__ = ["PlayerRepository"]


class PlayerRepository:
    """Persists wallet balance, writer level, EXP, daily streak, and achievements."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path

    def fetch_stats(self) -> Tuple[int, int, int]:
        """Reads ``(coins, player_level, player_exp)`` from ``player_stats``."""
        coins, level, exp, _, _ = self.fetch_full_stats()
        return coins, level, exp

    def fetch_full_stats(self) -> Tuple[int, int, int, int, str]:
        """Reads ``(coins, player_level, player_exp, publish_streak, last_publish_date)``."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT coins, player_level, player_exp, publish_streak, last_publish_date "
                "FROM player_stats WHERE id = 1"
            )
            row = cursor.fetchone()
            if row:
                return (
                    int(row[0]),
                    int(row[1]),
                    int(row[2]),
                    int(row[3] or 0),
                    str(row[4] or ""),
                )
            return 0, 1, 0, 0, ""

    def adjust_coins(self, delta: int) -> None:
        """Atomically increments or decrements ``coins`` by ``delta``."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE player_stats SET coins = coins + ? WHERE id = 1",
                (int(delta),),
            )
            conn.commit()

    def set_progression(self, level: int, exp: int) -> None:
        """Persists updated ``player_level`` and ``player_exp`` values."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE player_stats SET player_level = ?, player_exp = ? WHERE id = 1",
                (int(level), int(exp)),
            )
            conn.commit()

    def set_publish_streak(self, streak_days: int, last_publish_date: str) -> None:
        """Persists updated ``publish_streak`` and ``last_publish_date`` values."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE player_stats SET publish_streak = ?, last_publish_date = ? WHERE id = 1",
                (int(streak_days), str(last_publish_date)),
            )
            conn.commit()

    def record_achievement(self, achievement_id: str) -> None:
        """Inserts ``achievement_id`` if not already recorded."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT OR IGNORE INTO achievements (achievement_id) VALUES (?)",
                (achievement_id,),
            )
            conn.commit()

    def is_achievement_unlocked(self, achievement_id: str) -> bool:
        """Returns True if ``achievement_id`` exists in ``achievements``."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT 1 FROM achievements WHERE achievement_id = ?",
                (achievement_id,),
            )
            return cursor.fetchone() is not None

    def get_unlocked_achievements(self) -> List[str]:
        """Returns all unlocked achievement IDs."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT achievement_id FROM achievements")
            return [str(row[0]) for row in cursor.fetchall()]