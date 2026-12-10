"""SQLite schema initialization, dynamic migrations, and multi-slot utilities."""

from __future__ import annotations

import os
import sqlite3
from typing import Any, Dict, List

__all__ = [
    "ALLOWED_SLOTS",
    "resolve_saves_dir",
    "normalize_slot_name",
    "open_connection",
    "init_database",
    "wipe_database",
    "scan_available_slots",
]

ALLOWED_SLOTS = ("save_slot_1", "save_slot_2", "save_slot_3")


def resolve_saves_dir(project_root: str) -> str:
    """Ensures ``data/saves`` exists under ``project_root`` and returns its path."""
    saves_dir = os.path.join(project_root, "data", "saves")
    os.makedirs(saves_dir, exist_ok=True)
    return saves_dir


def normalize_slot_name(slot_name: str) -> str:
    """Normalizes a save slot stem, falling back safely to ``save_slot_1``."""
    if slot_name in ALLOWED_SLOTS or slot_name.startswith("save_slot_"):
        return slot_name
    return "save_slot_1"


def open_connection(db_path: str) -> sqlite3.Connection:
    """Opens a SQLite connection safe for reactive EventBus callbacks."""
    return sqlite3.connect(db_path, check_same_thread=False)


def init_database(db_path: str) -> None:
    """Creates required tables and migrates legacy save schemas in place."""
    with open_connection(db_path) as conn:
        cursor = conn.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS player_stats (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                coins INTEGER NOT NULL DEFAULT 0,
                player_level INTEGER NOT NULL DEFAULT 1,
                player_exp INTEGER NOT NULL DEFAULT 0,
                publish_streak INTEGER NOT NULL DEFAULT 0,
                last_publish_date TEXT NOT NULL DEFAULT ''
            )
        """)
        _migrate_player_stats(cursor)
        cursor.execute(
            "INSERT OR IGNORE INTO player_stats "
            "(id, coins, player_level, player_exp, publish_streak, last_publish_date) "
            "VALUES (1, 0, 1, 0, 0, '')"
        )

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS funded_projects (
                project_id TEXT PRIMARY KEY,
                invested_amount INTEGER NOT NULL DEFAULT 0,
                is_completed BOOLEAN NOT NULL DEFAULT 0,
                is_accepted BOOLEAN NOT NULL DEFAULT 0
            )
        """)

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

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS achievements (
                achievement_id TEXT PRIMARY KEY,
                unlocked_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS active_contracts (
                slot_index INTEGER PRIMARY KEY,
                contract_data TEXT NOT NULL
            )
        """)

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

        _migrate_funded_projects(cursor)
        _migrate_published_works(cursor)
        conn.commit()


def _migrate_player_stats(cursor: sqlite3.Cursor) -> None:
    """Adds daily publishing streak columns to legacy ``player_stats`` tables."""
    cursor.execute("PRAGMA table_info(player_stats)")
    columns = {row[1] for row in cursor.fetchall()}

    if "publish_streak" not in columns:
        try:
            cursor.execute(
                "ALTER TABLE player_stats ADD COLUMN publish_streak INTEGER NOT NULL DEFAULT 0"
            )
        except sqlite3.OperationalError as exc:
            print(f"[SaveSchema] Migration warning for 'publish_streak': {exc}")

    if "last_publish_date" not in columns:
        try:
            cursor.execute(
                "ALTER TABLE player_stats ADD COLUMN last_publish_date TEXT NOT NULL DEFAULT ''"
            )
        except sqlite3.OperationalError as exc:
            print(f"[SaveSchema] Migration warning for 'last_publish_date': {exc}")


def _migrate_funded_projects(cursor: sqlite3.Cursor) -> None:
    """Adds ``is_accepted`` to legacy ``funded_projects`` tables if missing."""
    cursor.execute("PRAGMA table_info(funded_projects)")
    columns = {row[1] for row in cursor.fetchall()}
    if "is_accepted" not in columns:
        try:
            cursor.execute(
                "ALTER TABLE funded_projects ADD COLUMN is_accepted BOOLEAN NOT NULL DEFAULT 0"
            )
            cursor.execute(
                "UPDATE funded_projects SET is_accepted = 1 "
                "WHERE invested_amount > 0 OR is_completed = 1"
            )
        except sqlite3.OperationalError as exc:
            print(f"[SaveSchema] Migration warning for 'is_accepted': {exc}")


def _migrate_published_works(cursor: sqlite3.Cursor) -> None:
    """Adds any newly introduced columns to legacy ``published_works`` tables."""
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
            except sqlite3.OperationalError as exc:
                print(f"[SaveSchema] Migration warning for '{col_name}': {exc}")


def wipe_database(db_path: str) -> None:
    """Resets all progression tables in ``db_path`` back to starting defaults."""
    with open_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT OR IGNORE INTO player_stats "
            "(id, coins, player_level, player_exp, publish_streak, last_publish_date) "
            "VALUES (1, 0, 1, 0, 0, '')"
        )
        cursor.execute(
            "UPDATE player_stats SET coins = 0, player_level = 1, player_exp = 0, "
            "publish_streak = 0, last_publish_date = '' WHERE id = 1"
        )
        cursor.execute("DELETE FROM funded_projects")
        cursor.execute("DELETE FROM published_works")
        cursor.execute("DELETE FROM achievements")
        cursor.execute("DELETE FROM active_contracts")
        cursor.execute("DELETE FROM special_jobs")
        try:
            cursor.execute("DELETE FROM sqlite_sequence WHERE name = 'published_works'")
        except sqlite3.OperationalError:
            pass
        conn.commit()


def scan_available_slots(project_root: str) -> List[Dict[str, Any]]:
    """Scans ``data/saves`` for canonical save slots and returns metadata summaries."""
    saves_dir = os.path.join(project_root, "data", "saves")
    if not os.path.exists(saves_dir):
        return []

    summaries: List[Dict[str, Any]] = []
    for slot in ALLOWED_SLOTS:
        db_file = os.path.join(saves_dir, f"{slot}.db")
        if os.path.exists(db_file):
            try:
                with sqlite3.connect(db_file) as conn:
                    cursor = conn.cursor()
                    cursor.execute("PRAGMA table_info(player_stats)")
                    cols = {r[1] for r in cursor.fetchall()}

                    if "publish_streak" in cols:
                        cursor.execute(
                            "SELECT coins, player_level, player_exp, publish_streak "
                            "FROM player_stats WHERE id = 1"
                        )
                    else:
                        cursor.execute(
                            "SELECT coins, player_level, player_exp, 0 "
                            "FROM player_stats WHERE id = 1"
                        )
                    row = cursor.fetchone()

                    active_count = 0
                    try:
                        cursor.execute("SELECT COUNT(*) FROM active_contracts")
                        active_count = int(cursor.fetchone()[0])
                    except sqlite3.OperationalError:
                        pass

                    if row:
                        summaries.append(
                            {
                                "slot_name": slot,
                                "exists": True,
                                "coins": int(row[0]),
                                "level": int(row[1]),
                                "exp": int(row[2]),
                                "publish_streak": int(row[3] or 0),
                                "active_contracts_count": active_count,
                            }
                        )
                        continue
            except Exception as exc:
                print(f"[SaveSchema] Slot read error for {slot}: {exc}")

        summaries.append(
            {
                "slot_name": slot,
                "exists": False,
                "coins": 0,
                "level": 1,
                "exp": 0,
                "publish_streak": 0,
                "active_contracts_count": 0,
            }
        )

    return summaries