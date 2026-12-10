"""SQLite repository for active writing contracts and NPC special jobs."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from domain.persistence.save_schema import open_connection

__all__ = ["ContractsRepository"]


class ContractsRepository:
    """Manages the 3-slot ``active_contracts`` queue and ``special_jobs`` table."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path

    # ------------------------------------------------------------------
    # Active Contracts Queue (max 3)
    # ------------------------------------------------------------------

    def save_active_contracts(self, contracts: List[Dict[str, Any]]) -> None:
        """Replaces stored active contracts (capped at 3 slots)."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM active_contracts")

            rows = []
            for idx, contract in enumerate(contracts[:3]):
                try:
                    rows.append((idx, json.dumps(contract)))
                except (TypeError, ValueError) as exc:
                    print(f"[ContractsRepo] Failed to serialize contract: {exc}")

            if rows:
                cursor.executemany(
                    "INSERT INTO active_contracts (slot_index, contract_data) VALUES (?, ?)",
                    rows,
                )
            conn.commit()

    def get_active_contracts(self) -> List[Dict[str, Any]]:
        """Loads and deserializes all stored active contracts ordered by slot index."""
        contracts: List[Dict[str, Any]] = []
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT contract_data FROM active_contracts ORDER BY slot_index ASC"
            )
            for row in cursor.fetchall():
                try:
                    parsed = json.loads(row[0])
                    if isinstance(parsed, dict):
                        contracts.append(parsed)
                except Exception as exc:
                    print(f"[ContractsRepo] Failed to parse contract JSON: {exc}")
        return contracts

    # ------------------------------------------------------------------
    # NPC Special Writing Jobs
    # ------------------------------------------------------------------

    def accept_special_job(self, job_id: str) -> None:
        """Upserts ``job_id`` into ``special_jobs`` with status ``ACCEPTED``."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO special_jobs (
                    job_id, status, grade, best_score, pending_payout, pending_exp,
                    submitted_title, submitted_content, updated_at
                )
                VALUES (?, 'ACCEPTED', '', 0, 0, 0, '', '', CURRENT_TIMESTAMP)
                ON CONFLICT(job_id) DO UPDATE SET
                    status = 'ACCEPTED',
                    pending_payout = 0,
                    pending_exp = 0,
                    submitted_title = '',
                    submitted_content = '',
                    updated_at = CURRENT_TIMESTAMP
                """,
                (job_id,),
            )
            conn.commit()

    def abandon_special_job(self, job_id: str) -> None:
        """Deletes ``job_id`` unless it has already been completed."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "DELETE FROM special_jobs WHERE job_id = ? AND status != 'COMPLETED'",
                (job_id,),
            )
            conn.commit()

    def mark_special_job_ready(
        self,
        job_id: str,
        payout: int,
        exp_reward: int,
        score: int,
        grade: str,
        title: str,
        content: str,
    ) -> None:
        """Marks ``job_id`` as ``READY_TO_TURN_IN`` and stores pending rewards."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO special_jobs (
                    job_id, status, grade, best_score, pending_payout, pending_exp,
                    submitted_title, submitted_content, updated_at
                )
                VALUES (?, 'READY_TO_TURN_IN', ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(job_id) DO UPDATE SET
                    status = 'READY_TO_TURN_IN',
                    grade = ?,
                    best_score = MAX(best_score, ?),
                    pending_payout = ?,
                    pending_exp = ?,
                    submitted_title = ?,
                    submitted_content = ?,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    job_id,
                    grade,
                    int(score),
                    int(payout),
                    int(exp_reward),
                    title,
                    content,
                    grade,
                    int(score),
                    int(payout),
                    int(exp_reward),
                    title,
                    content,
                ),
            )
            conn.commit()

    def mark_special_job_completed(self, job_id: str) -> None:
        """Transitions ``job_id`` to ``COMPLETED`` and clears pending reward columns."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE special_jobs
                SET status = 'COMPLETED',
                    pending_payout = 0,
                    pending_exp = 0,
                    updated_at = CURRENT_TIMESTAMP
                WHERE job_id = ?
                """,
                (job_id,),
            )
            conn.commit()

    def get_special_job_state(self, job_id: str) -> Optional[Dict[str, Any]]:
        """Fetches the full state row for ``job_id``, or None if untouched."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT job_id, status, grade, best_score, pending_payout, pending_exp,
                       submitted_title, submitted_content
                FROM special_jobs
                WHERE job_id = ?
                """,
                (job_id,),
            )
            row = cursor.fetchone()
            if not row:
                return None
            return {
                "job_id": row[0],
                "status": row[1],
                "grade": row[2],
                "best_score": int(row[3] or 0),
                "pending_payout": int(row[4] or 0),
                "pending_exp": int(row[5] or 0),
                "submitted_title": row[6] or "",
                "submitted_content": row[7] or "",
            }

    def get_active_special_job_id(self) -> Optional[str]:
        """Returns the ``job_id`` of the active (``ACCEPTED`` or ``READY_TO_TURN_IN``) job."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT job_id FROM special_jobs
                WHERE status IN ('ACCEPTED', 'READY_TO_TURN_IN')
                ORDER BY updated_at DESC
                LIMIT 1
                """
            )
            row = cursor.fetchone()
            return str(row[0]) if row else None

    def get_completed_special_jobs(self) -> List[str]:
        """Returns all completed special job IDs."""
        with open_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT job_id FROM special_jobs WHERE status = 'COMPLETED'")
            return [str(row[0]) for row in cursor.fetchall()]