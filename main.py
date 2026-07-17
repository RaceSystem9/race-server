from __future__ import annotations

from pathlib import Path


def main() -> None:
    print("RaceServer placeholder started")
    print(f"Config dir: {Path(__file__).resolve().parent / 'config'}")


if __name__ == "__main__":
    main()
