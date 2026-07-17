from __future__ import annotations

from pathlib import Path


class SQLiteManager:
    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = Path(db_path or "race_server.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def init_db(self) -> None:
        print(f"Database initialized at {self.db_path}")
