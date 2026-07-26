from __future__ import annotations

import asyncio

from src.race_server import main as server_main


if __name__ == "__main__":
    asyncio.run(server_main())