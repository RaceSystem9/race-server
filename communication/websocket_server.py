from __future__ import annotations


class WebSocketServer:
    def __init__(self, host: str = "0.0.0.0", port: int = 8765) -> None:
        self.host = host
        self.port = port

    def start(self) -> None:
        print(f"WebSocket server would start on {self.host}:{self.port}")
