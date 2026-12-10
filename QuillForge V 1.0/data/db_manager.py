import sqlite3
import os

class DatabaseManager:
    def __init__(self, db_name="quillforge.db"):
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.db_path = os.path.join(base_dir, "data", db_name)
        self.init_db()

    def get_connection(self):
        return sqlite3.connect(self.db_path)

    def init_db(self):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Wallet & Player Progress Table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS wallet (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    balance INTEGER NOT NULL DEFAULT 0,
                    library_level INTEGER NOT NULL DEFAULT 1
                )
            """)
            cursor.execute("INSERT OR IGNORE INTO wallet (id, balance, library_level) VALUES (1, 0, 1)")
            
            # History Log Table for Completed Submissions
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS submission_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    publisher_name TEXT,
                    topic TEXT,
                    payout INTEGER,
                    multiplier REAL,
                    feedback TEXT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Community Investments Table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS community_investments (
                    project_id TEXT PRIMARY KEY,
                    invested_amount INTEGER NOT NULL DEFAULT 0
                )
            """)
            conn.commit()

    def get_player_data(self) -> tuple[int, int]:
        """Returns (balance, library_level) tuple expected by main.py."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT balance, library_level FROM wallet WHERE id = 1")
            row = cursor.fetchone()
            return (row[0], row[1]) if row else (0, 1)

    def get_wallet_balance(self) -> int:
        balance, _ = self.get_player_data()
        return balance

    def update_wallet(self, amount: int) -> int:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE wallet SET balance = balance + ? WHERE id = 1", (amount,))
            conn.commit()
        return self.get_wallet_balance()

    def upgrade_library(self, cost: int) -> bool:
        """Deducts cost and increments library level if player has sufficient funds."""
        balance, level = self.get_player_data()
        if balance < cost:
            return False

        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE wallet 
                SET balance = balance - ?, library_level = library_level + 1 
                WHERE id = 1
            """, (cost,))
            conn.commit()
        return True

    def log_submission(self, publisher_name: str, topic: str, payout: int, multiplier: float, feedback: str):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO submission_history (publisher_name, topic, payout, multiplier, feedback)
                VALUES (?, ?, ?, ?, ?)
            """, (publisher_name, topic, payout, multiplier, feedback))
            conn.commit()

    def get_submission_history(self):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT publisher_name, topic, payout, multiplier, feedback, timestamp 
                FROM submission_history 
                ORDER BY timestamp DESC
            """)
            return cursor.fetchall()

    def get_project_investment(self, project_id: str) -> int:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT invested_amount FROM community_investments WHERE project_id = ?", (project_id,))
            row = cursor.fetchone()
            return row[0] if row else 0

    def invest_in_project(self, project_id: str, amount: int) -> bool:
        """Deducts balance and adds to project investment if player has enough coins."""
        current_balance = self.get_wallet_balance()
        if current_balance < amount:
            return False

        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE wallet SET balance = balance - ? WHERE id = 1", (amount,))
            cursor.execute("""
                INSERT INTO community_investments (project_id, invested_amount)
                VALUES (?, ?)
                ON CONFLICT(project_id) DO UPDATE SET invested_amount = invested_amount + ?
            """, (project_id, amount, amount))
            conn.commit()
        return True