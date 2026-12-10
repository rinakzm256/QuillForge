"""SQLite persistence layer, in-memory stat cache, and EventBus state sink.

Single Responsibility:
    Manages player save slots (``data/saves/save_slot_*.db``), handling schema
    initialization and migrations, zero-latency cached stat reads, active
    contract queues, NPC special writing jobs, published manuscript records,
    achievements, and community project acceptance and investments.

Architecture & Coupling:
    - Core persistence subsystem shared by ``Main``, ``DebugManager``,
      ``TerminalOS``, ``AchievementsView``, ``NPCMenuView``, and ``BookshelfView``.
    - Maintains an in-memory write-through cache for ``coins``, ``player_level``,
      and ``player_exp`` so per-frame HUD rendering never queries SQLite on disk.
    - EventBus Subscriptions:
        * ``DEBUG_ADD_FUNDS`` -> credits debug coins to the active save slot.
        * ``DEBUG_CLEAR_PORTFOLIO`` -> wipes all rows from ``published_works``.
        * ``DEBUG_RESET_SAVE_SLOT`` -> wipes all save data for the active save slot.
        * ``SUBMISSION_APPROVED`` -> archives standard manuscripts immediately, or
          marks NPC special jobs ``READY_TO_TURN_IN`` with held rewards.
        * ``UNLOCK_ACHIEVEMENT`` -> records achievement unlocks in SQLite.
        * ``ACTIVE_CONTRACTS_UPDATED`` -> persists the active contract queue (max 3).
        * ``PROJECT_ACCEPTED`` -> marks a community project as accepted in SQLite.
        * ``SPECIAL_JOB_ACCEPTED`` -> persists an accepted NPC special job.
        * ``SPECIAL_JOB_READY_TO_TURN_IN`` -> marks a submitted special job ready
          for NPC turn-in with evaluated payout/EXP.
        * ``SPECIAL_JOB_ABANDONED`` -> clears an uncompleted special job slot.
    - EventBus Emissions:
        * ``BALANCE_UPDATED`` (``new_balance``, ``delta``) — emitted on wallet changes.
        * ``PLAYER_LEVEL_UP`` (``new_level``) — emitted when EXP crosses a level threshold.
        * ``ACHIEVEMENT_UNLOCKED`` (``achievement_id``) — emitted when an achievement
          is recorded.
        * ``SPECIAL_JOB_UPDATED`` (``job_id``, ``status``) — emitted on special job
          lifecycle transitions.
        * ``SAVE_SLOT_RESET`` (``slot_name``) — emitted after wiping a save slot.

Dependencies:
    - Standard library: ``json``, ``os``, ``sqlite3``, ``typing``
"""

from __future__ import annotations

import json
import os
import sqlite3
from typing import Any, Dict, List, Optional, Tuple


class SaveManager:
    """Production Save Engine.

    Manages persistent SQLite save slots with in-memory caching for zero frame-rate
    overhead, unified property aliases, multi-slot management, active contract persistence,
    NPC special job tracking, automatic schema migration, and automatic EventBus listening.

    Attributes:
        ALLOWED_SLOTS (Tuple[str, ...]): Canonical save slot identifiers scanned
            by the title screen slot selector.
        slot_name (str): Active database filename stem (e.g., ``"save_slot_1"``).
        event_bus (Optional[Any]): Central pub/sub broker for inbound state updates
            and outbound progression notifications.
        base_dir (str): Resolved project root directory path.
        data_dir (str): Directory storing SQLite ``.db`` save files (``data/saves``).
        db_path (str): Full filesystem path to the active slot's SQLite database.
    """

    ALLOWED_SLOTS = ("save_slot_1", "save_slot_2", "save_slot_3")

    # ==========================================================================
    # INITIALIZATION, SCHEMA SETUP & EVENTBUS WIRING
    # ==========================================================================

    def __init__(
        self, slot_name: str = "save_slot_1", event_bus: Optional[Any] = None
    ) -> None:
        """Initializes the save slot database, warms the stat cache, and wires EventBus.

        Args:
            slot_name: Target save slot identifier. Non-standard names that do not
                begin with ``"save_slot_"`` fall back safely to ``"save_slot_1"``.
            event_bus: Optional ``EventBus`` instance for reactive persistence.
        """
        if slot_name not in self.ALLOWED_SLOTS:
            self.slot_name = (
                slot_name if slot_name.startswith("save_slot_") else "save_slot_1"
            )
        else:
            self.slot_name = slot_name

        self.event_bus = event_bus

        # Traverse up two levels (core/save_manager.py -> core/ -> project root)
        self.base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.data_dir = os.path.join(self.base_dir, "data", "saves")
        os.makedirs(self.data_dir, exist_ok=True)

        self.db_path = os.path.join(self.data_dir, f"{self.slot_name}.db")

        # In-Memory Cache for 0-latency frame reads during UI rendering
        self._cached_coins: int = 0
        self._cached_level: int = 1
        self._cached_exp: int = 0

        self._init_db()
        self._refresh_cache()
        self._register_event_listeners()

    def _get_connection(self) -> sqlite3.Connection:
        """Creates and returns a SQLite connection handle for the active slot.

        Returns:
            An open ``sqlite3.Connection`` configured with ``check_same_thread=False``
            for safe access across async/event callbacks.
        """
        return sqlite3.connect(self.db_path, check_same_thread=False)

    def _init_db(self) -> None:
        """Creates required SQLite tables and migrates legacy database schemas.

        Ensures backward compatibility with older save files by inspecting
        ``PRAGMA table_info(...)`` and dynamically issuing ``ALTER TABLE``
        statements for any newly introduced columns.
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()

            # Core Player Stats Table (singleton row enforced via CHECK (id = 1))
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS player_stats (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    coins INTEGER NOT NULL DEFAULT 0,
                    player_level INTEGER NOT NULL DEFAULT 1,
                    player_exp INTEGER NOT NULL DEFAULT 0
                )
            """)
            cursor.execute(
                "INSERT OR IGNORE INTO player_stats (id, coins, player_level, player_exp) VALUES (1, 0, 1, 0)"
            )

            # Community Projects Table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS funded_projects (
                    project_id TEXT PRIMARY KEY,
                    invested_amount INTEGER NOT NULL DEFAULT 0,
                    is_completed BOOLEAN NOT NULL DEFAULT 0,
                    is_accepted BOOLEAN NOT NULL DEFAULT 0
                )
            """)

            # Published Portfolio Table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS published_works (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT DEFAULT '',
                    title TEXT DEFAULT '',
                    publisher TEXT DEFAULT '',
                    genre TEXT DEFAULT '',
                    subgenre TEXT DEFAULT '',
                    content TEXT DEFAULT '',
                    payout INTEGER DEFAULT 0,
                    score INTEGER DEFAULT 0,
                    word_count INTEGER DEFAULT 0,
                    pub_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Achievements Table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS achievements (
                    achievement_id TEXT PRIMARY KEY,
                    unlocked_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Active Accepted Contracts Queue Table (indexed 0..2)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS active_contracts (
                    slot_index INTEGER PRIMARY KEY,
                    contract_data TEXT NOT NULL
                )
            """)

            # NPC Special Writing Jobs Table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS special_jobs (
                    job_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL DEFAULT 'ACCEPTED',
                    grade TEXT DEFAULT '',
                    best_score INTEGER NOT NULL DEFAULT 0,
                    pending_payout INTEGER NOT NULL DEFAULT 0,
                    pending_exp INTEGER NOT NULL DEFAULT 0,
                    submitted_title TEXT DEFAULT '',
                    submitted_content TEXT DEFAULT '',
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Dynamic Schema Migration: Ensure funded_projects has is_accepted
            cursor.execute("PRAGMA table_info(funded_projects)")
            funded_cols = {row[1] for row in cursor.fetchall()}
            if "is_accepted" not in funded_cols:
                try:
                    cursor.execute(
                        "ALTER TABLE funded_projects ADD COLUMN is_accepted BOOLEAN NOT NULL DEFAULT 0"
                    )
                    # Backfill existing invested/completed projects as accepted
                    cursor.execute(
                        "UPDATE funded_projects SET is_accepted = 1 WHERE invested_amount > 0 OR is_completed = 1"
                    )
                except sqlite3.OperationalError as e:
                    print(
                        f"[SaveManager Warning] Column migration error for 'is_accepted': {e}"
                    )

            # Dynamic Schema Migration: Ensure existing published_works tables have newly added columns
            cursor.execute("PRAGMA table_info(published_works)")
            existing_cols = {row[1] for row in cursor.fetchall()}

            required_cols = {
                "filename": "TEXT DEFAULT ''",
                "title": "TEXT DEFAULT ''",
                "publisher": "TEXT DEFAULT ''",
                "genre": "TEXT DEFAULT ''",
                "subgenre": "TEXT DEFAULT ''",
                "content": "TEXT DEFAULT ''",
                "payout": "INTEGER DEFAULT 0",
                "score": "INTEGER DEFAULT 0",
                "word_count": "INTEGER DEFAULT 0",
                "pub_date": "TIMESTAMP DEFAULT CURRENT_TIMESTAMP",
            }

            for col_name, col_def in required_cols.items():
                if col_name not in existing_cols:
                    try:
                        cursor.execute(
                            f"ALTER TABLE published_works ADD COLUMN {col_name} {col_def}"
                        )
                    except sqlite3.OperationalError as e:
                        print(
                            f"[SaveManager Warning] Column migration error for '{col_name}': {e}"
                        )

            conn.commit()

    def _refresh_cache(self) -> None:
        """Synchronizes in-memory coin, level, and EXP caches from SQLite."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT coins, player_level, player_exp FROM player_stats WHERE id = 1"
            )
            row = cursor.fetchone()
            if row:
                self._cached_coins, self._cached_level, self._cached_exp = row

    def _register_event_listeners(self) -> None:
        """Subscribes internal persistence handlers to domain events on ``event_bus``."""
        if not self.event_bus or not hasattr(self.event_bus, "subscribe"):
            return

        self.event_bus.subscribe("DEBUG_ADD_FUNDS", self._on_event_add_funds)
        self.event_bus.subscribe(
            "DEBUG_CLEAR_PORTFOLIO", self._on_event_clear_portfolio
        )
        self.event_bus.subscribe(
            "DEBUG_RESET_SAVE_SLOT", self._on_event_reset_save_slot
        )
        self.event_bus.subscribe("SUBMISSION_APPROVED", self._on_submission_approved)
        self.event_bus.subscribe("UNLOCK_ACHIEVEMENT", self._on_unlock_achievement)
        self.event_bus.subscribe(
            "ACTIVE_CONTRACTS_UPDATED", self._on_active_contracts_updated
        )
        self.event_bus.subscribe("PROJECT_ACCEPTED", self._on_project_accepted)
        self.event_bus.subscribe("SPECIAL_JOB_ACCEPTED", self._on_special_job_accepted)
        self.event_bus.subscribe(
            "SPECIAL_JOB_READY_TO_TURN_IN", self._on_special_job_ready_to_turn_in
        )
        self.event_bus.subscribe(
            "SPECIAL_JOB_ABANDONED", self._on_special_job_abandoned
        )

    # ==========================================================================
    # EVENTBUS SUBSCRIBER ADAPTERS (**kwargs COMPLIANT)
    # ==========================================================================

    def _on_event_add_funds(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Handles ``DEBUG_ADD_FUNDS`` by crediting ``amount`` (default 1000) coins."""
        data = payload if isinstance(payload, dict) else kwargs
        amount = int(data.get("amount", 1000))
        self.add_funds(amount)

    def _on_event_clear_portfolio(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Handles ``DEBUG_CLEAR_PORTFOLIO`` by deleting all published portfolio rows."""
        self.clear_portfolio()

    def _on_event_reset_save_slot(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Handles ``DEBUG_RESET_SAVE_SLOT`` by wiping all progress for the target slot."""
        data = payload if isinstance(payload, dict) else kwargs
        target_slot = data.get("slot_name")
        if not target_slot or str(target_slot) == self.slot_name:
            self.reset_current_slot()
        else:
            self.reset_slot(str(target_slot))

    def _on_active_contracts_updated(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Handles ``ACTIVE_CONTRACTS_UPDATED`` by persisting the updated contract list."""
        data = payload if isinstance(payload, dict) else kwargs
        contracts = data.get("contracts", [])
        if isinstance(contracts, list):
            self.save_active_contracts(contracts)

    def _on_submission_approved(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Handles ``SUBMISSION_APPROVED`` by archiving work, paying coins, and granting EXP.

        If the submission belongs to an NPC Special Writing Job, holds payout and EXP
        and marks the job ``READY_TO_TURN_IN`` so the player collects rewards from the NPC.
        """
        data = payload if isinstance(payload, dict) else kwargs
        filename = data.get("filename", "untitled")
        publisher = data.get("publisher", "Pulp")
        genre = data.get("genre", "General")
        subgenre = data.get("subgenre", "")
        content = data.get("content", "")
        payout = int(data.get("payout", 0))
        grade = str(data.get("grade", ""))

        # Normalize float scores (e.g., 0.85 -> 85) to integer percentage scale
        raw_score = data.get("score", 0)
        if isinstance(raw_score, float) and 0.0 <= raw_score <= 1.0:
            score = int(round(raw_score * 100))
        else:
            score = int(raw_score)

        word_count = int(
            data.get("word_count", len(content.split()) if content else 0)
        )
        exp_gained = int(
            data.get("exp_reward", max(10, (payout // 2) + (word_count // 10)))
        )

        # Route NPC Special Jobs to READY_TO_TURN_IN instead of immediate payout
        special_job_id = data.get("special_job_id")
        if data.get("is_special_job") or special_job_id:
            job_id = str(special_job_id or data.get("contract_id") or "")
            if job_id:
                self.mark_special_job_ready_to_turn_in(
                    job_id=job_id,
                    payout=payout,
                    exp_reward=exp_gained,
                    score=score,
                    grade=grade,
                    title=str(data.get("title", filename)),
                    content=content,
                )
            return

        self.save_published_work(
            filename=filename,
            title=filename,
            publisher=publisher,
            genre=genre,
            subgenre=subgenre,
            content=content,
            payout=payout,
            score=score,
            word_count=word_count,
        )

        self.add_exp(exp_gained)

    def _on_unlock_achievement(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Handles ``UNLOCK_ACHIEVEMENT`` by persisting ``achievement_id`` to SQLite."""
        data = payload if isinstance(payload, dict) else kwargs
        achievement_id = data.get("achievement_id")
        if achievement_id:
            self.unlock_achievement(str(achievement_id))

    def _on_project_accepted(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Handles ``PROJECT_ACCEPTED`` by persisting ``project_id`` acceptance to SQLite."""
        data = payload if isinstance(payload, dict) else kwargs
        project_id = data.get("project_id")
        if project_id:
            self.accept_project(str(project_id))

    def _on_special_job_accepted(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Handles ``SPECIAL_JOB_ACCEPTED`` by recording the active special job in SQLite."""
        data = payload if isinstance(payload, dict) else kwargs
        job_id = data.get("job_id")
        if job_id:
            self.accept_special_job(str(job_id))

    def _on_special_job_ready_to_turn_in(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Handles ``SPECIAL_JOB_READY_TO_TURN_IN`` by latching turn-in readiness and rewards."""
        data = payload if isinstance(payload, dict) else kwargs
        job_id = data.get("job_id")
        if job_id:
            self.mark_special_job_ready_to_turn_in(
                job_id=str(job_id),
                payout=int(data.get("payout", 0)),
                exp_reward=int(data.get("exp_reward", 0)),
                score=int(data.get("score", 0)),
                grade=str(data.get("grade", "")),
                title=str(data.get("title", "")),
                content=str(data.get("content", "")),
            )

    def _on_special_job_abandoned(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Handles ``SPECIAL_JOB_ABANDONED`` by clearing the uncompleted special job slot."""
        data = payload if isinstance(payload, dict) else kwargs
        job_id = data.get("job_id")
        if job_id:
            self.abandon_special_job(str(job_id))

    # ==========================================================================
    # SAVE SLOT RESET & MULTI-SLOT UTILITIES
    # ==========================================================================

    def reset_current_slot(self) -> None:
        """Resets all persistent progression data for the active save slot only.

        Clears ``funded_projects``, ``published_works``, ``achievements``,
        ``active_contracts``, and ``special_jobs``, resets ``player_stats`` back to
        ``(coins=0, player_level=1, player_exp=0)``, refreshes the in-memory cache,
        and broadcasts state reset notifications without touching other save slots.
        """
        prev_coins = self._cached_coins

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT OR IGNORE INTO player_stats (id, coins, player_level, player_exp) VALUES (1, 0, 1, 0)"
            )
            cursor.execute(
                "UPDATE player_stats SET coins = 0, player_level = 1, player_exp = 0 WHERE id = 1"
            )
            cursor.execute("DELETE FROM funded_projects")
            cursor.execute("DELETE FROM published_works")
            cursor.execute("DELETE FROM achievements")
            cursor.execute("DELETE FROM active_contracts")
            cursor.execute("DELETE FROM special_jobs")
            try:
                cursor.execute(
                    "DELETE FROM sqlite_sequence WHERE name = 'published_works'"
                )
            except sqlite3.OperationalError:
                pass
            conn.commit()

        self._cached_coins = 0
        self._cached_level = 1
        self._cached_exp = 0

        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit(
                "BALANCE_UPDATED",
                new_balance=0,
                delta=-prev_coins,
            )
            self.event_bus.emit("ACTIVE_CONTRACTS_UPDATED", contracts=[])
            self.event_bus.emit("SPECIAL_JOB_UPDATED", job_id=None, status=None)
            self.event_bus.emit("SAVE_SLOT_RESET", slot_name=self.slot_name)

    @classmethod
    def reset_slot(cls, slot_name: str) -> bool:
        """Wipes or removes a specific save slot database on disk by slot identifier.

        Args:
            slot_name: Target slot identifier (e.g., ``"save_slot_1"``).

        Returns:
            ``True`` if the slot was valid and reset, ``False`` otherwise.
        """
        if slot_name not in cls.ALLOWED_SLOTS and not slot_name.startswith("save_slot_"):
            return False

        temp_manager = cls(slot_name=slot_name, event_bus=None)
        temp_manager.reset_current_slot()
        return True

    @classmethod
    def get_available_slots(cls) -> List[Dict[str, Any]]:
        """Scans ``data/saves`` for existing slot databases and returns metadata summaries.

        Returns:
            List of 3 dictionaries (one per ``ALLOWED_SLOTS`` entry) containing
            ``slot_name``, ``exists``, ``coins``, ``level``, ``exp``, and
            ``active_contracts_count``. Missing or unreadable slots return default
            empty metadata with ``exists=False``.
        """
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        data_dir = os.path.join(base_dir, "data", "saves")
        if not os.path.exists(data_dir):
            return []

        slot_summaries = []
        for slot in cls.ALLOWED_SLOTS:
            db_file = os.path.join(data_dir, f"{slot}.db")
            if os.path.exists(db_file):
                try:
                    with sqlite3.connect(db_file) as conn:
                        cursor = conn.cursor()
                        cursor.execute(
                            "SELECT coins, player_level, player_exp FROM player_stats WHERE id = 1"
                        )
                        row = cursor.fetchone()

                        active_count = 0
                        try:
                            cursor.execute("SELECT COUNT(*) FROM active_contracts")
                            active_count = cursor.fetchone()[0]
                        except sqlite3.OperationalError:
                            pass

                        if row:
                            slot_summaries.append(
                                {
                                    "slot_name": slot,
                                    "exists": True,
                                    "coins": row[0],
                                    "level": row[1],
                                    "exp": row[2],
                                    "active_contracts_count": active_count,
                                }
                            )
                            continue
                except Exception as e:
                    print(f"[SaveManager Warning] Slot read error for {slot}: {e}")

            slot_summaries.append(
                {
                    "slot_name": slot,
                    "exists": False,
                    "coins": 0,
                    "level": 1,
                    "exp": 0,
                    "active_contracts_count": 0,
                }
            )

        return slot_summaries

    # ==========================================================================
    # ACTIVE CONTRACTS PERSISTENCE API
    # ==========================================================================

    def save_active_contracts(self, contracts: List[Dict[str, Any]]) -> None:
        """Replaces the stored active contracts queue (capped at 3 slots) in SQLite."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM active_contracts")

            insert_data = []
            for idx, contract in enumerate(contracts[:3]):
                try:
                    insert_data.append((idx, json.dumps(contract)))
                except (TypeError, ValueError) as e:
                    print(
                        f"[SaveManager Warning] Failed to serialize active contract: {e}"
                    )

            if insert_data:
                cursor.executemany(
                    "INSERT INTO active_contracts (slot_index, contract_data) VALUES (?, ?)",
                    insert_data,
                )
            conn.commit()

    def get_active_contracts(self) -> List[Dict[str, Any]]:
        """Loads and deserializes the player's active contracts queue from SQLite."""
        contracts = []
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT contract_data FROM active_contracts ORDER BY slot_index ASC"
            )
            rows = cursor.fetchall()
            for row in rows:
                try:
                    contract = json.loads(row[0])
                    if isinstance(contract, dict):
                        contracts.append(contract)
                except Exception as e:
                    print(
                        f"[SaveManager Warning] Failed to parse stored contract JSON: {e}"
                    )
        return contracts

    # ==========================================================================
    # NPC SPECIAL WRITING JOBS API
    # ==========================================================================

    def accept_special_job(self, job_id: str) -> bool:
        """Accepts an NPC special job into the player's dedicated special job slot.

        Returns False if a different special job is already active (``ACCEPTED`` or
        ``READY_TO_TURN_IN``), enforcing the single dedicated special job slot.
        """
        existing_active = self.get_active_special_job_id()
        if existing_active and existing_active != job_id:
            return False

        with self._get_connection() as conn:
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

        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit(
                "SPECIAL_JOB_UPDATED",
                job_id=job_id,
                status="ACCEPTED",
            )
        return True

    def abandon_special_job(self, job_id: str) -> None:
        """Abandons an uncompleted special job, freeing the player's dedicated slot."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "DELETE FROM special_jobs WHERE job_id = ? AND status != 'COMPLETED'",
                (job_id,),
            )
            conn.commit()

        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit(
                "SPECIAL_JOB_UPDATED",
                job_id=job_id,
                status=None,
            )

    def mark_special_job_ready_to_turn_in(
        self,
        job_id: str,
        payout: int = 0,
        exp_reward: int = 0,
        score: int = 0,
        grade: str = "",
        title: str = "",
        content: str = "",
    ) -> None:
        """Marks an accepted special job as ``READY_TO_TURN_IN`` and holds rewards."""
        with self._get_connection() as conn:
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

        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit(
                "SPECIAL_JOB_UPDATED",
                job_id=job_id,
                status="READY_TO_TURN_IN",
            )

    def complete_special_job(
        self,
        job_id: str,
        fallback_payout: int = 0,
        fallback_exp: int = 0,
        publisher: str = "Client",
        genre: str = "General",
    ) -> Dict[str, Any]:
        """Turns in a ``READY_TO_TURN_IN`` special job to the NPC and pays out rewards."""
        record = self.get_special_job_state(job_id)
        if not record or record.get("status") != "READY_TO_TURN_IN":
            return {"completed": False}

        payout = int(record.get("pending_payout") or fallback_payout)
        exp_reward = int(record.get("pending_exp") or fallback_exp)
        score = int(record.get("best_score") or 0)
        grade = str(record.get("grade") or "")
        submitted_title = str(record.get("submitted_title") or job_id)
        submitted_content = str(record.get("submitted_content") or "")

        with self._get_connection() as conn:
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

        if submitted_content:
            word_count = len(submitted_content.split())
            self.save_published_work(
                filename=submitted_title,
                title=submitted_title,
                publisher=publisher,
                genre=genre,
                subgenre="Special Commission",
                content=submitted_content,
                payout=payout,
                score=score,
                word_count=word_count,
            )
        elif payout > 0:
            self.add_funds(payout)

        if exp_reward > 0:
            self.add_exp(exp_reward)

        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit(
                "SPECIAL_JOB_UPDATED",
                job_id=job_id,
                status="COMPLETED",
            )
            self.event_bus.emit(
                "SPECIAL_JOB_COMPLETED",
                job_id=job_id,
                payout=payout,
                exp_reward=exp_reward,
                grade=grade,
                score=score,
            )

        return {
            "completed": True,
            "job_id": job_id,
            "payout": payout,
            "exp_reward": exp_reward,
            "grade": grade,
            "score": score,
        }

    def get_special_job_state(self, job_id: str) -> Optional[Dict[str, Any]]:
        """Returns persisted state dictionary for ``job_id``, or None if untouched."""
        with self._get_connection() as conn:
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
        with self._get_connection() as conn:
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

    def get_active_special_job_record(self) -> Optional[Dict[str, Any]]:
        """Returns full state dictionary for the player's currently active special job."""
        active_id = self.get_active_special_job_id()
        if not active_id:
            return None
        return self.get_special_job_state(active_id)

    def get_completed_special_jobs(self) -> List[str]:
        """Returns all completed special job IDs for the active save slot."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT job_id FROM special_jobs WHERE status = 'COMPLETED'"
            )
            return [row[0] for row in cursor.fetchall()]

    # ==========================================================================
    # UNIFIED PROPERTY ALIASES (ZERO-LATENCY CACHE ACCESSORS)
    # ==========================================================================

    @property
    def balance(self) -> int:
        """int: Cached coin balance alias."""
        return self._cached_coins

    @property
    def coins(self) -> int:
        """int: Cached coin balance alias."""
        return self._cached_coins

    @property
    def funds(self) -> int:
        """int: Cached coin balance alias."""
        return self._cached_coins

    @property
    def level(self) -> int:
        """int: Cached writer level."""
        return self._cached_level

    @property
    def exp(self) -> int:
        """int: Cached cumulative experience points."""
        return self._cached_exp

    # ==========================================================================
    # WALLET & CURRENCY API
    # ==========================================================================

    def get_balance(self) -> int:
        """Returns cached wallet balance without hitting disk."""
        return self._cached_coins

    def update_funds(self, amount: int) -> bool:
        """Atomically adjusts the player's coin balance in SQLite and memory cache."""
        delta = int(amount)
        if delta < 0 and self._cached_coins < abs(delta):
            return False

        if delta == 0:
            return True

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE player_stats SET coins = coins + ? WHERE id = 1",
                (delta,),
            )
            conn.commit()

        self._cached_coins += delta

        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit(
                "BALANCE_UPDATED",
                new_balance=self._cached_coins,
                delta=delta,
            )
        return True

    def add_funds(self, amount: int) -> bool:
        """Credits ``amount`` coins to the player's wallet."""
        return self.update_funds(amount)

    def deduct_funds(self, amount: int) -> bool:
        """Debits ``abs(amount)`` coins from the player's wallet if funds allow."""
        return self.update_funds(-abs(amount))

    # ==========================================================================
    # PROGRESSION & EXPERIENCE API
    # ==========================================================================

    def get_player_progression(self) -> Tuple[int, int]:
        """Returns the player's current level and cumulative EXP from memory cache."""
        return self._cached_level, self._cached_exp

    def add_exp(self, exp_amount: int) -> bool:
        """Awards experience points and processes multi-level rank-ups."""
        gain = int(exp_amount)
        if gain <= 0:
            return False

        new_exp = self._cached_exp + gain
        new_level = self._cached_level

        # Level N threshold: N * 250 EXP
        while new_exp >= new_level * 250:
            new_level += 1

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE player_stats SET player_level = ?, player_exp = ? WHERE id = 1",
                (new_level, new_exp),
            )
            conn.commit()

        leveled_up = new_level > self._cached_level
        self._cached_level = new_level
        self._cached_exp = new_exp

        if self._cached_level >= 2 and not self.is_achievement_unlocked("rising_star"):
            self.unlock_achievement("rising_star")

        if leveled_up and self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit("PLAYER_LEVEL_UP", new_level=self._cached_level)

        return leveled_up

    # ==========================================================================
    # ACHIEVEMENTS API
    # ==========================================================================

    def unlock_achievement(self, achievement_id: str) -> None:
        """Records an unlocked achievement in SQLite and broadcasts ``ACHIEVEMENT_UNLOCKED``."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT OR IGNORE INTO achievements (achievement_id) VALUES (?)",
                (achievement_id,),
            )
            conn.commit()

        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit(
                "ACHIEVEMENT_UNLOCKED", achievement_id=achievement_id
            )

    def is_achievement_unlocked(self, achievement_id: str) -> bool:
        """Checks whether a specific achievement has already been unlocked."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT 1 FROM achievements WHERE achievement_id = ?",
                (achievement_id,),
            )
            return cursor.fetchone() is not None

    def get_unlocked_achievements(self) -> List[str]:
        """Retrieves all unlocked achievement IDs for the active save slot."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT achievement_id FROM achievements")
            return [row[0] for row in cursor.fetchall()]

    # ==========================================================================
    # PUBLISHED PORTFOLIO API
    # ==========================================================================

    def save_published_work(
        self,
        filename: str = "",
        title: str = "",
        publisher: str = "Pulp",
        genre: str = "General",
        subgenre: str = "",
        content: str = "",
        payout: int = 0,
        score: int = 0,
        word_count: int = 0,
        **kwargs: Any,
    ) -> None:
        """Inserts an accepted manuscript into ``published_works`` and credits payout coins."""
        display_title = title or filename or "Untitled Manuscript"
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO published_works (filename, title, publisher, genre, subgenre, content, payout, score, word_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    filename,
                    display_title,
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

        if payout > 0:
            self.add_funds(payout)

    def get_published_works(self) -> List[Tuple]:
        """Fetches all published manuscripts ordered from newest to oldest."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, filename, title, publisher, genre, subgenre, content, payout, score, word_count, pub_date FROM published_works ORDER BY id DESC"
            )
            return cursor.fetchall()

    def get_published_count(self) -> int:
        """Returns total number of published manuscripts without loading text blobs."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM published_works")
            row = cursor.fetchone()
            return int(row[0]) if row else 0

    def clear_portfolio(self) -> None:
        """Deletes all records from the ``published_works`` table."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM published_works")
            conn.commit()

    # ==========================================================================
    # COMMUNITY PROJECT ACCEPTANCE & FUNDING API
    # ==========================================================================

    def accept_project(self, project_id: str) -> None:
        """Marks a community project as explicitly accepted by the player."""
        with self._get_connection() as conn:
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
        """Checks whether a community project has been accepted (or funded/completed)."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT is_accepted, invested_amount, is_completed FROM funded_projects WHERE project_id = ?",
                (project_id,),
            )
            row = cursor.fetchone()
            if not row:
                return False
            return bool(row[0] or (row[1] or 0) > 0 or row[2])

    def get_accepted_projects(self) -> List[str]:
        """Retrieves all accepted (including funded or completed) community project IDs."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT project_id FROM funded_projects WHERE is_accepted = 1 OR invested_amount > 0 OR is_completed = 1"
            )
            return [row[0] for row in cursor.fetchall()]

    def get_project_investment(self, project_id: str) -> int:
        """Returns total coins invested so far in a specific community project."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT invested_amount FROM funded_projects WHERE project_id = ?",
                (project_id,),
            )
            row = cursor.fetchone()
            return int(row[0]) if row else 0

    def get_funded_projects(self) -> Dict[str, int]:
        """Returns a mapping of all tracked project IDs to their cumulative investments."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT project_id, invested_amount FROM funded_projects")
            return {row[0]: int(row[1]) for row in cursor.fetchall()}

    def is_project_completed(self, project_id: str) -> bool:
        """Checks whether a community project has reached its completion state."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT is_completed FROM funded_projects WHERE project_id = ?",
                (project_id,),
            )
            row = cursor.fetchone()
            return bool(row[0]) if row else False

    def invest_in_project(
        self, project_id: str, amount: int, mark_completed: bool = False
    ) -> bool:
        """Debits coins from the player's wallet and upserts progress on a community project."""
        invest_amount = int(amount)
        if invest_amount <= 0:
            return False

        if not self.deduct_funds(invest_amount):
            return False

        completed_flag = int(bool(mark_completed))
        with self._get_connection() as conn:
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
                    invest_amount,
                    completed_flag,
                    invest_amount,
                    completed_flag,
                ),
            )
            conn.commit()
        return True