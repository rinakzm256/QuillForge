"""SQLite repository for published manuscripts and community project funding."""

from __future__ import annotations

from typing import Dict, List, Tuple

from domain.persistence.save_schema import open_connection

__all__ = ["PortfolioRepository"]


class PortfolioRepository:
    """Manages ``published_works`` archive rows and ``funded_projects`` progress."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path

    # ------------------------------------------------------------------
    # Published Portfolio
    # ------------------------------------------------------------------

    def insert_work(
        self,
        filename: str,
        title: str,
        publisher: str,
        genre: str,
        subgenre: str,
        content: str,
        payout: int,
        score: int,
        word_count: int,
    ) -> None:
        """Inserts a published manuscript record into ``published_works``."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO published_works (
                    filename, title, publisher, genre, subgenre, content, payout, score, word_count
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    filename,
                    title,
                    publisher,
                    genre,
                    subgenre,
                    content,
                    payout,
                    score,
                    word_count,
                ),
            )
            conn.commit()

    def get_all_works(self) -> List[Tuple]:
        """Fetches all published manuscripts ordered from newest to oldest."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, filename, title, publisher, genre, subgenre, content, "
                "payout, score, word_count, pub_date "
                "FROM published_works ORDER BY id DESC"
            )
            return cursor.fetchall()

    def get_work_count(self) -> int:
        """Returns the count of published works without fetching text blobs."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM published_works")
            row = cursor.fetchone()
            return int(row[0]) if row else 0

    def clear_works(self) -> None:
        """Deletes all records from ``published_works``."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM published_works")
            conn.commit()

    # ------------------------------------------------------------------
    # Community Projects
    # ------------------------------------------------------------------

    def accept_project(self, project_id: str) -> None:
        """Marks ``project_id`` as accepted in ``funded_projects``."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO funded_projects (project_id, invested_amount, is_completed, is_accepted)
                VALUES (?, 0, 0, 1)
                ON CONFLICT(project_id) DO UPDATE SET
                    is_accepted = 1
                """,
                (project_id,),
            )
            conn.commit()

    def is_project_accepted(self, project_id: str) -> bool:
        """Returns True if ``project_id`` is accepted, funded, or completed."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT is_accepted, invested_amount, is_completed "
                "FROM funded_projects WHERE project_id = ?",
                (project_id,),
            )
            row = cursor.fetchone()
            if not row:
                return False
            return bool(row[0] or (row[1] or 0) > 0 or row[2])

    def get_accepted_projects(self) -> List[str]:
        """Returns all accepted, funded, or completed project IDs."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT project_id FROM funded_projects "
                "WHERE is_accepted = 1 OR invested_amount > 0 OR is_completed = 1"
            )
            return [str(row[0]) for row in cursor.fetchall()]

    def get_project_investment(self, project_id: str) -> int:
        """Returns cumulative coins invested in ``project_id``."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT invested_amount FROM funded_projects WHERE project_id = ?",
                (project_id,),
            )
            row = cursor.fetchone()
            return int(row[0]) if row else 0

    def get_funded_projects(self) -> Dict[str, int]:
        """Returns a mapping of all tracked project IDs to their cumulative investments."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT project_id, invested_amount FROM funded_projects")
            return {str(row[0]): int(row[1]) for row in cursor.fetchall()}

    def is_project_completed(self, project_id: str) -> bool:
        """Returns True if ``project_id`` has been marked completed."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT is_completed FROM funded_projects WHERE project_id = ?",
                (project_id,),
            )
            row = cursor.fetchone()
            return bool(row[0]) if row else False

    def record_investment(
        self, project_id: str, amount: int, mark_completed: bool
    ) -> None:
        """Upserts an investment delta and optional completion flag for ``project_id``."""
        completed_flag = int(bool(mark_completed))
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO funded_projects (project_id, invested_amount, is_completed, is_accepted)
                VALUES (?, ?, ?, 1)
                ON CONFLICT(project_id) DO UPDATE SET
                    invested_amount = invested_amount + ?,
                    is_completed = CASE WHEN ? THEN 1 ELSE is_completed END,
                    is_accepted = 1
                """,
                (
                    project_id,
                    int(amount),
                    completed_flag,
                    int(amount),
                    completed_flag,
                ),
            )
            conn.commit()