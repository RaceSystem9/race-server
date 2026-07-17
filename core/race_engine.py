from __future__ import annotations


class RaceEngine:
    def __init__(self) -> None:
        self.state = "IDLE"

    def start(self) -> None:
        self.state = "RUNNING"

    def stop(self) -> None:
        self.state = "STOPPED"
