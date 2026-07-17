from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

__all__ = ["RaceEvent", "RaceState"]


@dataclass
class RaceEvent:
    name: str
    timestamp: float = field(default_factory=time.time)
    metadata: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, object]:
        return {
            "name": self.name,
            "timestamp": self.timestamp,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, object]) -> "RaceEvent":
        return cls(
            name=str(data["name"]),
            timestamp=float(data.get("timestamp", time.time())),
            metadata={k: str(v) for k, v in data.get("metadata", {}).items()},
        )


class RaceState:
    def __init__(self, total_laps: int = 10) -> None:
        self.total_laps = total_laps
        self.current_lap = 0
        self.is_running = False
        self.events: List[RaceEvent] = []

    def start(self) -> None:
        if self.is_running:
            raise RuntimeError("Race is already running")
        self.is_running = True
        self.current_lap = 1
        self._record_event("race_started")

    def stop(self) -> None:
        if not self.is_running:
            raise RuntimeError("Race is not running")
        self.is_running = False
        self._record_event("race_stopped")

    def advance_lap(self) -> None:
        if not self.is_running:
            raise RuntimeError("Cannot advance lap when race is stopped")
        if self.current_lap >= self.total_laps:
            raise RuntimeError("Race has already completed all laps")
        self.current_lap += 1
        self._record_event("lap_advanced", {"lap": str(self.current_lap)})

    def _record_event(self, name: str, metadata: Optional[Dict[str, str]] = None) -> None:
        self.events.append(RaceEvent(name=name, metadata=metadata or {}))

    def to_dict(self) -> Dict[str, object]:
        return {
            "total_laps": self.total_laps,
            "current_lap": self.current_lap,
            "is_running": self.is_running,
            "events": [event.to_dict() for event in self.events],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, object]) -> "RaceState":
        state = cls(total_laps=int(data.get("total_laps", 10)))
        state.current_lap = int(data.get("current_lap", 0))
        state.is_running = bool(data.get("is_running", False))
        state.events = [RaceEvent.from_dict(event) for event in data.get("events", [])]
        return state

    def __repr__(self) -> str:
        return (
            f"<RaceState total_laps={self.total_laps} current_lap={self.current_lap} "
            f"is_running={self.is_running} events={len(self.events)}>"
        )


if __name__ == "__main__":
    state = RaceState(total_laps=5)
    state.start()
    state.advance_lap()
    state.advance_lap()
    state.stop()
    print(state)
    print(state.to_dict())
