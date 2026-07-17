from __future__ import annotations

from datetime import datetime


class Logger:
    def log(self, message: str) -> None:
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}")
