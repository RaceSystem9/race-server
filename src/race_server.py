#!/usr/bin/env python3

import asyncio
import argparse
import json
import os
import signal
import shlex
import socket
import subprocess
import threading
import sys
import time
import shutil
import tempfile
import random

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Tuple

import websockets

import rclpy
from rclpy.node import Node
from rclpy.executors import MultiThreadedExecutor

from rclpy.qos import (
    QoSProfile,
    HistoryPolicy,
    ReliabilityPolicy,
)

from std_msgs.msg import Int32MultiArray


STATUS_FILE = Path(tempfile.gettempdir()) / "race_server_status.json"


class ConsoleManager:

    def __init__(self):

        self._lock = threading.RLock()
        self._initialized = False
        self._fixed_height = 0

    def log(self, *args, sep=" ", end="\n", flush=False):

        text = sep.join(str(arg) for arg in args) + end

        with self._lock:

            sys.stdout.write(text)

            if flush or not text.endswith("\n"):

                sys.stdout.flush()

    def render_dashboard(self, snapshot):

        width = max(shutil.get_terminal_size((120, 40)).columns, 80)
        lines = self._build_dashboard_lines(snapshot)

        with self._lock:

            if not self._initialized:

                sys.stdout.write("\x1b[2J\x1b[H")
                self._initialized = True

            for row_index, line in enumerate(lines, start=1):

                sys.stdout.write(f"\x1b[{row_index};1H{line.ljust(width)[:width]}")

            self._fixed_height = len(lines)
            sys.stdout.write(f"\x1b[{self._fixed_height + 1};1H")
            sys.stdout.flush()

    def _build_dashboard_lines(self, snapshot):

        device_lines = []
        devices = sorted(
            snapshot.get("devices", []),
            key=lambda x: (x.get("device_id", 0), x.get("sensor_id", 0)),
        )

        max_visible_devices = 4
        for dev in devices[:max_visible_devices]:

            icon = "🟢" if dev.get("connected", False) else "🔴"
            device_lines.append(
                f"  {icon} {dev.get('device_type', 'Unknown'):<16} {dev.get('device_id', '-')}-{dev.get('sensor_id', '-')}"
            )

        while len(device_lines) < max_visible_devices:

            device_lines.append("  -")

        lines = [
            "=" * 60,
            f"      RACE SERVER   {snapshot.get('timestamp', datetime.now().strftime('%Y-%m-%d %H:%M:%S'))}",
            "=" * 60,
            #"",
            #f"Time            : {snapshot.get('timestamp', datetime.now().strftime('%Y-%m-%d %H:%M:%S'))}",
            #"",
            "Running : microROS Agent, ROS2, WebSocket",
            #"",
            #f"Browser Clients : {snapshot.get('browser_clients', 0)}",
            #f"Connected Count : {snapshot.get('connected_count', 0)}",
            #"",
            "-" * 60,
            f"Connected Devices ({snapshot.get('connected_count', 0)})",
            "-" * 60,
            *device_lines,
            "",
            "-" * 60,
            "Race Status",
            "-" * 60,
            f"State           : {snapshot.get('race_state', 'READY')}",
            f"Current Team    : {snapshot.get('race_current_team', '-')}",
            f"Elapsed Time    : {snapshot.get('race_elapsed_time', '-')}",
            f"Lap 1 Time      : {snapshot.get('race_lap1_time', '-')}",
            f"Lap 2 Time      : {snapshot.get('race_lap2_time', '-')}",
            f"Lap 3 Time      : {snapshot.get('race_lap3_time', '-')}",
            f"Lap 4 Time      : {snapshot.get('race_lap4_time', '-')}",
            f"Lap 5 Time      : {snapshot.get('race_lap5_time', '-')}",
            "",
            "Logs continue below this fixed dashboard area.",
        ]

        return lines


CONSOLE = ConsoleManager()


def print(*args, sep=" ", end="\n", flush=False):

    CONSOLE.log(*args, sep=sep, end=end, flush=flush)


def _status_snapshot(node) -> dict:
    race_status = node.race_status_snapshot()

    return {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "browser_clients": len(CONNECTED_CLIENTS),
        "connected_count": node.device_manager.get_connected_count(),
        "race_state": race_status.get("state", "READY"),
        "race_current_team": race_status.get("current_team", "-"),
        "race_elapsed_time": race_status.get("elapsed_time_text", "-"),
        "race_lap1_time": race_status.get("lap1_text", "-"),
        "race_lap2_time": race_status.get("lap2_text", "-"),
        "race_lap3_time": race_status.get("lap3_text", "-"),
        "race_lap4_time": race_status.get("lap4_text", "-"),
        "race_lap5_time": race_status.get("lap5_text", "-"),
        "devices": [
            {
                "device_id": dev.device_id,
                "sensor_id": dev.sensor_id,
                "device_type": dev.device_type,
                "connected": dev.connected,
            }
            for dev in node.device_manager.devices.values()
        ],
    }


def _write_status_snapshot(snapshot: dict) -> None:

    STATUS_FILE.write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _read_status_snapshot() -> dict:

    if not STATUS_FILE.exists():
        return {}

    try:
        return json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _dashboard_loop() -> None:

    while True:

        CONSOLE.render_dashboard(_read_status_snapshot())
        time.sleep(1)


def _launch_dashboard_terminal(script_path: Path) -> bool:

    script_str = str(script_path)

    launchers: list[list[str]]

    if os.name == "nt":

        launchers = [["cmd", "/c", "start", "", sys.executable, str(script_path), "--dashboard"]]

    else:

        launchers = [
            ["gnome-terminal", "--title=Race Dashboard", "--", sys.executable, script_str, "--dashboard"],
            ["x-terminal-emulator", "-e", sys.executable, script_str, "--dashboard"],
            ["lxterminal", "--title=Race Dashboard", "-e", sys.executable, script_str, "--dashboard"],
            ["xterm", "-T", "Race Dashboard", "-e", sys.executable, script_str, "--dashboard"],
            ["konsole", "--new-tab", "-p", "tabtitle=Race Dashboard", "-e", sys.executable, script_str, "--dashboard"],
        ]

    for launcher in launchers:

        try:

            subprocess.Popen(launcher, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True

        except FileNotFoundError:

            continue
        except OSError:

            continue

    return False

############################################################
# Config
############################################################

ROS_DOMAIN_ID = "0"
MICROROS_PORT = "8888"
HEARTBEAT_TIMEOUT = 3.0
VERBOSE_AGENT = False
    
# =============================================================================
# [1. 프로토콜 상수 및 색상/상태 매핑] (ROS2 Communication Protocol v1.0 기준)
# =============================================================================
COLOR_MAP = {
    "RED": 0,
    "YELLOW": 1,
    "ARROW": 2,
    "GREEN": 3,
    "GREEN_ARROW": 4,
    "OFF": 100,
    "BLINK": 101,
    "ALL_OFF": 102,
    "SELF_TEST": 103,
}
REV_COLOR_MAP = {v: k for k, v in COLOR_MAP.items()}

# 웹소켓 연결된 클라이언트 관리를 위한 집합
CONNECTED_CLIENTS = set()
MAIN_EVENT_LOOP = None


# =============================================================================
# [2. ROS2 Integrated Node] 신호등 및 Gate Sensor 통합 노드
# =============================================================================
class IntegratedControlNode(Node):
    MIN_LAP_INTERVAL_MS = 5_000.0
    DEFAULT_MAX_LAPS = 3

    def __init__(self):
        super().__init__("integrated_control_node")

        self.device_manager = DeviceManager()

        self.start_time = time.monotonic()
        self._race_state_lock = threading.Lock()
        self._latest_race_state: Dict[str, Any] = {}
        self._lap_timer_lock = threading.Lock()
        self._last_race_status = "IDLE"
        self._lap_timer_active = False
        self._lap_timer_finished = False
        self._lap_run_start_ms: float | None = None
        self._max_laps = self.DEFAULT_MAX_LAPS
        self._lap_times_ms: list[float | None] = [None] * self._max_laps
        self._first_lap_traffic_command: int | None = None
        # 장치 식별자 키: (device_id, sensor_id) -> last_heartbeat_time
        self.device_heartbeats: Dict[Tuple[int, int], float] = {}

        # ---------------------------------------------------------------------
        # QoS 프로필 정의 (Protocol 6항)
        # ---------------------------------------------------------------------
        self.reliable_qos = QoSProfile(
            history=HistoryPolicy.KEEP_LAST,
            depth=10,
            reliability=ReliabilityPolicy.RELIABLE,
        )

        self.best_effort_qos = QoSProfile(
            history=HistoryPolicy.KEEP_LAST,
            depth=10,
            reliability=ReliabilityPolicy.BEST_EFFORT,
        )

        # ---------------------------------------------------------------------
        # Publishers & Subscribers (Protocol 2항)
        # ---------------------------------------------------------------------
        # Traffic Light Publisher
        self.pub_tf1_control = self.create_publisher(
            Int32MultiArray, "/tflight1/control", self.reliable_qos
        )
        
        # Traffic Light Publisher
        self.pub_tf2_control = self.create_publisher(
            Int32MultiArray, "/tflight2/control", self.reliable_qos
        )

        # Traffic Light Subscribers
        self.create_subscription(
            Int32MultiArray, "/tflight1/status", self.tf_status_callback, self.best_effort_qos
        )
        self.create_subscription(
            Int32MultiArray, "/tflight1/heartbeat", self.tf_heartbeat_callback, self.best_effort_qos
        )
        
        self.create_subscription(
            Int32MultiArray, "/tflight2/status", self.tf_status_callback, self.best_effort_qos
        )
        self.create_subscription(
            Int32MultiArray, "/tflight2/heartbeat", self.tf_heartbeat_callback, self.best_effort_qos
        )

        # Gate Sensor Subscribers
        self.create_subscription(
            Int32MultiArray, "/gate1/trigger", self.gate_trigger_callback, self.reliable_qos
        )
        self.create_subscription(
            Int32MultiArray, "/gate1/heartbeat", self.gate_heartbeat_callback, self.best_effort_qos
        )

        self.create_subscription(
            Int32MultiArray, "/gate2/trigger", self.gate_trigger_callback, self.reliable_qos
        )
        self.create_subscription(
            Int32MultiArray, "/gate2/heartbeat", self.gate_heartbeat_callback, self.best_effort_qos
        )

    def _resolve_traffic_publisher(self, device_id: int, sensor_id: int):
        # Protocol v1.0: traffic lights share Device ID 201 and are separated by Sensor ID.
        if sensor_id == 2:
            return self.pub_tf2_control
        return self.pub_tf1_control

    # -------------------------------------------------------------------------
    # Traffic Light 제어 명령 전송 (Protocol 5항)
    # -------------------------------------------------------------------------
    def send_traffic_command(self, cmd_val: int, device_id: int = 201, sensor_id: int = 1):
        elapsed = int((time.monotonic() - self.start_time) * 1000)

        msg = Int32MultiArray()
        # data format: [Value, Device ID, Sensor ID, Timestamp]
        msg.data = [cmd_val, device_id, sensor_id, elapsed]

        self._resolve_traffic_publisher(device_id, sensor_id).publish(msg)

        cmd_name = REV_COLOR_MAP.get(cmd_val, str(cmd_val))
        print(f"\n[ROS2 Send] -> Traffic Light [Dev:{device_id}, Sen:{sensor_id}] = {cmd_name}")

    # -------------------------------------------------------------------------
    # Callbacks
    # -------------------------------------------------------------------------
    def tf_status_callback(self, msg: Int32MultiArray):
        data = list(msg.data)
        if len(data) >= 4:
            val, dev_id, sen_id, ts = data[0], data[1], data[2], data[3]
            color_str = REV_COLOR_MAP.get(val, str(val))
            print(f"[ROS2 Status] Traffic Light [Dev:{dev_id}, Sen:{sen_id}] -> State: {color_str} (ts:{ts}ms)")

    def tf_heartbeat_callback(self, msg: Int32MultiArray):
        data = list(msg.data)
        if len(data) >= 4:
            dev_id, sen_id = data[1], data[2]
            #self.device_heartbeats[(dev_id, sen_id)] = time.monotonic()

            device_type = "Unknown"

            if dev_id >= 200:
                device_type = "Traffic Light"

            elif dev_id >= 100:
                device_type = "Gate Sensor"

            self.device_manager.update(
                dev_id,
                sen_id,
                device_type
            )

    def gate_trigger_callback(self, msg: Int32MultiArray):
        data = list(msg.data)
        if len(data) >= 4:
            val, dev_id, sen_id, ts = data[0], data[1], data[2], data[3]
            event_type = "DETECTED" if val == 1 else "NO_DETECTION"
            print(f"\n[ROS2 Event] Gate Sensor [Dev:{dev_id}, Sen:{sen_id}] -> {event_type} (ts:{ts}ms)")

            lap_payload: Dict[str, Any] = {}
            if val == 1:
                lap_payload = self._register_lap_trigger(ts) or {}

            # 웹소켓 연결 클라이언트들에게 이벤트 실시간 브로드캐스트
            broadcast_msg = json.dumps({
                "type": "gate_trigger",
                "payload": {
                    "device_id": dev_id,
                    "sensor_id": sen_id,
                    "detected": bool(val == 1),
                    "value": val,
                    "timestamp": ts,
                    **lap_payload,
                }
            })
            asyncio.run_coroutine_threadsafe(
                broadcast_to_clients(broadcast_msg),
                MAIN_EVENT_LOOP
            )

    def gate_heartbeat_callback(self, msg: Int32MultiArray):
        data = list(msg.data)
        if len(data) >= 4:
            dev_id, sen_id = data[1], data[2]
            #self.device_heartbeats[(dev_id, sen_id)] = time.monotonic()

            device_type = "Unknown"

            if dev_id >= 200:
                device_type = "Traffic Light"

            elif dev_id >= 100:
                device_type = "Gate Sensor"

            self.device_manager.update(
                dev_id,
                sen_id,
                device_type
            )

    def update_race_state(self, payload: Dict[str, Any]) -> None:
        if not isinstance(payload, dict):
            return

        status = str(payload.get("status", "")).upper()
        try:
            max_laps = int(payload.get("max_laps", self.DEFAULT_MAX_LAPS))
        except (TypeError, ValueError):
            max_laps = self.DEFAULT_MAX_LAPS
        if max_laps < 1:
            max_laps = self.DEFAULT_MAX_LAPS
        now_ms = (time.monotonic() - self.start_time) * 1000.0
        self._update_lap_timer_state(status, now_ms, max_laps)

        with self._race_state_lock:
            self._latest_race_state = dict(payload)

    def _update_lap_timer_state(self, status: str, now_ms: float, max_laps: int) -> None:
        with self._lap_timer_lock:
            previous = self._last_race_status
            self._last_race_status = status or previous
            self._max_laps = max_laps

            if status == "RUNNING" and previous != "RUNNING":
                self._lap_timer_active = True
                self._lap_timer_finished = False
                self._lap_run_start_ms = now_ms
                self._lap_times_ms = [None] * self._max_laps
                self._first_lap_traffic_command = None
                return

            if status in {"IDLE", "READY", "COUNTDOWN", "EMERGENCY"} and previous != status:
                self._lap_timer_active = False
                self._lap_timer_finished = False
                self._lap_run_start_ms = None
                self._lap_times_ms = [None] * self._max_laps
                self._first_lap_traffic_command = None

    def _register_lap_trigger(self, _trigger_ms: Any) -> Dict[str, Any] | None:
        with self._lap_timer_lock:
            if not self._lap_timer_active or self._lap_timer_finished:
                return None

            if self._lap_run_start_ms is None:
                return None

            next_index = -1
            for idx, value in enumerate(self._lap_times_ms):
                if value is None:
                    next_index = idx
                    break

            if next_index < 0:
                self._lap_timer_finished = True
                self._lap_timer_active = False
                return None

            now_ms = (time.monotonic() - self.start_time) * 1000.0
            elapsed = max(0.0, now_ms - self._lap_run_start_ms)

            # Ignore noisy/duplicate triggers that occur too soon after the last accepted lap.
            if next_index > 0:
                previous_elapsed = self._lap_times_ms[next_index - 1]
                if previous_elapsed is not None and (elapsed - previous_elapsed) < self.MIN_LAP_INTERVAL_MS:
                    return None

            self._lap_times_ms[next_index] = elapsed
            elapsed_seconds = round(elapsed / 1000.0, 2)
            lap_index = next_index + 1
            lap_finished = next_index >= self._max_laps - 1

            if lap_index == 1:
                self._first_lap_traffic_command = random.choice(
                    (COLOR_MAP["GREEN"], COLOR_MAP["GREEN_ARROW"])
                )
                if self._first_lap_traffic_command == COLOR_MAP["GREEN_ARROW"]:
                    self.send_traffic_command(self._first_lap_traffic_command)
            elif lap_index == 2 and self._first_lap_traffic_command is not None:
                next_traffic_command = (
                    COLOR_MAP["GREEN_ARROW"]
                    if self._first_lap_traffic_command == COLOR_MAP["GREEN"]
                    else COLOR_MAP["GREEN"]
                )
                self.send_traffic_command(next_traffic_command)

            if lap_finished:
                self._lap_timer_finished = True
                self._lap_timer_active = False

            return {
                "lap_index": lap_index,
                "lap_elapsed_time": elapsed_seconds,
                "lap_elapsed_ms": int(round(elapsed)),
                "lap_finished": lap_finished,
            }

    def race_status_snapshot(self) -> Dict[str, Any]:
        with self._race_state_lock:
            state = dict(self._latest_race_state)

        with self._lap_timer_lock:
            lap_times_ms = list(self._lap_times_ms)
            lap_active = bool(self._lap_timer_active)
            lap_finished = bool(self._lap_timer_finished)
            lap_start_ms = self._lap_run_start_ms

        lap_texts: list[str] = []
        for value in lap_times_ms:
            if value is None:
                lap_texts.append("-")
            else:
                lap_texts.append(f"{(value / 1000.0):06.2f}s")
        lap_texts.extend(["-"] * max(0, 5 - len(lap_texts)))

        current_team = state.get("current_team", {})
        if not isinstance(current_team, dict):
            current_team = {}

        official_elapsed = state.get("official_elapsed_time")
        elapsed = state.get("elapsed_time")
        elapsed_value = official_elapsed if official_elapsed is not None else elapsed

        if lap_active and lap_start_ms is not None:
            now_ms = (time.monotonic() - self.start_time) * 1000.0
            elapsed_value = max(0.0, (now_ms - lap_start_ms) / 1000.0)
        elif lap_finished:
            last_value = lap_times_ms[-1]
            if last_value is not None:
                elapsed_value = max(0.0, last_value / 1000.0)

        elapsed_text = "-"
        if elapsed_value is not None:
            try:
                elapsed_text = f"{float(elapsed_value):06.2f}s"
            except (TypeError, ValueError):
                elapsed_text = "-"

        return {
            "state": str(state.get("status", "READY")),
            "current_team": str(current_team.get("team_name", "-")),
            "elapsed_time_text": elapsed_text,
            "lap1_text": lap_texts[0],
            "lap2_text": lap_texts[1],
            "lap3_text": lap_texts[2],
            "lap4_text": lap_texts[3],
            "lap5_text": lap_texts[4],
        }

def heartbeat_monitor(node: IntegratedControlNode):
    """등록된 모든 장치의 생존 상태 모니터링 스레드"""
    while rclpy.ok():
        #now = time.monotonic()
        #for (dev_id, sen_id), last_time in list(node.device_heartbeats.items()):
        #    if now - last_time > 3.0:
        #        print(f"\n[WARNING] HEARTBEAT TIMEOUT -> Device ID: {dev_id}, Sensor ID: {sen_id}")
        #        node.device_heartbeats[(dev_id, sen_id)] = now  # 경고 중복 출력 방지용 갱신
        
        node.device_manager.check_timeout()
       
        time.sleep(1)


# =============================================================================
# [3. WebSocket Server & Client Handler]
# =============================================================================

############################################################
# Agent Manager
############################################################

class AgentManager:

    def __init__(self):

        self.process = None
        self.stdout_thread = None

    def start(self):

        print()
        print("==================================================")
        print("Starting micro-ROS Agent...")
        print("==================================================")

        cmd = [
            "bash",
            "-c",
            f"""
            source ~/microros_ws/install/local_setup.bash
            export ROS_DOMAIN_ID={ROS_DOMAIN_ID}
            ros2 run micro_ros_agent micro_ros_agent udp4 --port {MICROROS_PORT}
            """
        ]

        self.process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1
        )

        self.stdout_thread = threading.Thread(
            target=self._read_stdout,
            daemon=True
        )

        self.stdout_thread.start()

        print("[ OK ] micro-ROS Agent Started.")
        print()

    def _read_stdout(self):

        while self.process.poll() is None:

            line = self.process.stdout.readline()

            if not line:
                continue

            line = line.rstrip()

            if VERBOSE_AGENT:
                print(f"[Agent] {line}")

    def stop(self):

        if self.process is None:
            return

        print()

        print("Stopping micro-ROS Agent...")

        self.process.terminate()

        try:
            self.process.wait(timeout=5)

        except subprocess.TimeoutExpired:

            print("Force Kill")

            self.process.kill()

        print("micro-ROS Agent Stopped.")

############################################################
# Device Manager
############################################################

class DeviceInfo:

    def __init__(self, device_id: int, sensor_id: int, device_type: str):

        self.device_id = device_id
        self.sensor_id = sensor_id
        self.device_type = device_type

        self.connected = False
        self.first_seen = 0.0
        self.last_seen = 0.0


class DeviceManager:

    def __init__(self):

        self.devices = {}

    def update(self, device_id: int, sensor_id: int, device_type: str):

        key = (device_id, sensor_id)
        now = time.monotonic()

        if key not in self.devices:

            info = DeviceInfo(device_id, sensor_id, device_type)
            info.connected = True
            info.first_seen = now
            info.last_seen = now

            self.devices[key] = info

            print()
            print("==================================================")
            print("DEVICE CONNECTED")
            print("==================================================")
            print(f"Type      : {device_type}")
            print(f"Device ID : {device_id}")
            print(f"Sensor ID : {sensor_id}")
            print()

        else:

            info = self.devices[key]

            if not info.connected:

                info.connected = True

                print()
                print("==================================================")
                print("DEVICE RECONNECTED")
                print("==================================================")
                print(f"Type      : {device_type}")
                print(f"Device ID : {device_id}")
                print(f"Sensor ID : {sensor_id}")
                print()

            info.last_seen = now

    def check_timeout(self):

        now = time.monotonic()

        for info in self.devices.values():

            if info.connected:

                if now - info.last_seen > HEARTBEAT_TIMEOUT:

                    info.connected = False

                    print()
                    print("==================================================")
                    print("DEVICE DISCONNECTED")
                    print("==================================================")
                    print(f"Type      : {info.device_type}")
                    print(f"Device ID : {info.device_id}")
                    print(f"Sensor ID : {info.sensor_id}")
                    print()

    def get_connected_count(self):

        return sum(
            1
            for d in self.devices.values()
            if d.connected
        )

    def snapshot(self) -> list[dict]:
        items: list[dict] = []
        for info in self.devices.values():
            items.append(
                {
                    "device_id": int(info.device_id),
                    "sensor_id": int(info.sensor_id),
                    "device_type": str(info.device_type),
                    "connected": bool(info.connected),
                }
            )
        return items

async def broadcast_to_clients(message: str):
    """접속된 모든 웹소켓 클라이언트에 메시지 송신 (Gate Sensor 감지 등)"""
    if CONNECTED_CLIENTS:
        await asyncio.gather(*[client.send(message) for client in CONNECTED_CLIENTS], return_exceptions=True)


async def handle_client(
    websocket: websockets.WebSocketServerProtocol,
    ros_node: IntegratedControlNode,
) -> None:
    CONNECTED_CLIENTS.add(websocket)
    print(f"WebSocket client connected. Total clients: {len(CONNECTED_CLIENTS)}")
    try:
        async for raw_message in websocket:
            try:
                message = json.loads(raw_message)
            except json.JSONDecodeError:
                print(f"Invalid JSON: {raw_message}")
                continue

            message_type = str(message.get("type", "unknown"))

            if message_type == "set_traffic_light":
                payload = message.get("payload", {})

                # 색상 파싱
                color_str = str(payload.get("color", payload.get("traffic_light", "UNKNOWN"))).upper()

                # 다중 장치를 위한 ID 파싱 (기본값: Traffic Light #1 -> Dev:201, Sen:1)
                device_id = int(payload.get("device_id", 201))
                sensor_id = int(payload.get("sensor_id", 1))

                if color_str in COLOR_MAP:
                    cmd_val = COLOR_MAP[color_str]
                    ros_node.send_traffic_command(cmd_val, device_id=device_id, sensor_id=sensor_id)
                    status_result = "ok"
                else:
                    print(f"Unknown traffic light color requested: {color_str}")
                    status_result = "fail"

                # ACK 회신
                await websocket.send(
                    json.dumps({
                        "type": "ack",
                        "payload": {
                            "message_type": message_type,
                            "device_id": device_id,
                            "sensor_id": sensor_id,
                            "traffic_light": color_str,
                            "status": status_result,
                        },
                    })
                )
            elif message_type == "state_update":
                # GUI에서 주기적으로 보내는 상태 동기화 메시지는 LED 명령으로 처리하지 않는다.
                payload = message.get("payload", {})
                if isinstance(payload, dict):
                    ros_node.update_race_state(payload)
            elif message_type == "status_request":
                await websocket.send(
                    json.dumps(
                        {
                            "type": "status_response",
                            "payload": {
                                "connected_count": int(ros_node.device_manager.get_connected_count()),
                                "devices": ros_node.device_manager.snapshot(),
                                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            },
                        },
                        ensure_ascii=False,
                    )
                )
            else:
                print(f"[WebSocket Recv] Other message => {message}")

    except websockets.ConnectionClosed:
        pass
    finally:
        CONNECTED_CLIENTS.discard(websocket)
        print(f"WebSocket client disconnected. Total clients: {len(CONNECTED_CLIENTS)}")


def _discover_local_ipv4() -> list[str]:
    discovered: list[str] = []
    host_name = socket.gethostname()
    candidates = set()

    try:
        for info in socket.getaddrinfo(host_name, None, family=socket.AF_INET):
            candidates.add(info[4][0])
    except socket.gaierror:
        pass

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("8.8.8.8", 80))
            candidates.add(probe.getsockname()[0])
    except OSError:
        pass

    for ip in sorted(candidates):
        if not ip.startswith("127."):
            discovered.append(ip)

    return discovered


# =============================================================================
# [4. Main Entry Point]
# =============================================================================
def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="WebSocket Server integrated with ROS 2 (Traffic Lights & Gate Sensors)"
    )
    parser.add_argument("--host", default=os.getenv("WS_HOST", "0.0.0.0"), help="Bind host")
    parser.add_argument("--port", default=int(os.getenv("WS_PORT", "8765")), type=int, help="Bind port")
    parser.add_argument("--dashboard", action="store_true", help="Run the fixed dashboard in a separate terminal")
    return parser.parse_args()


def _status_writer_thread(node):

    while rclpy.ok():

        _write_status_snapshot(_status_snapshot(node))
        time.sleep(1)


def _run_dashboard_mode() -> None:

    print("Dashboard terminal started.")
    print(f"Reading status from: {STATUS_FILE}")

    try:
        _dashboard_loop()
    except KeyboardInterrupt:
        print("Dashboard terminal stopped.")

async def main():
    args = _parse_args()

    if args.dashboard:

        _run_dashboard_mode()
        return

    global MAIN_EVENT_LOOP
    MAIN_EVENT_LOOP = asyncio.get_running_loop()

    # 1. ROS 2 초기화
    rclpy.init()

    ros_node = IntegratedControlNode()

    _write_status_snapshot(_status_snapshot(ros_node))

    dashboard_started = _launch_dashboard_terminal(Path(__file__).resolve())
    if dashboard_started:
        print("Dashboard terminal launched.")
    else:
        print("Dashboard terminal could not be launched automatically.")
        print("Run this in another terminal: python main.py --dashboard")

    agent = AgentManager()
    agent.start()

    executor = MultiThreadedExecutor()
    executor.add_node(ros_node)

    threading.Thread(target=_status_writer_thread, args=(ros_node,), daemon=True).start()

    # 2. ROS 2 Spin & Heartbeat Monitor 스레드 실행
    threading.Thread(target=executor.spin, daemon=True).start()
    threading.Thread(target=heartbeat_monitor, args=(ros_node,), daemon=True).start()

    # 3. WebSocket 서버 실행
    async def client_handler(ws: websockets.WebSocketServerProtocol) -> None:
        await handle_client(ws, ros_node)

    async with websockets.serve(client_handler, args.host, args.port, ping_interval=10, ping_timeout=10):
        print(f"WebSocket server listening on ws://{args.host}:{args.port}/race")
        local_ips = _discover_local_ipv4()
        if local_ips:
            print("Available local endpoints: " + ", ".join(f"ws://{ip}:{args.port}/race" for ip in local_ips))

        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            pass
        finally:
            print()
            print("Stopping Race Server...")
            executor.shutdown()
            ros_node.destroy_node()
            rclpy.shutdown()
            agent.stop()
            print("Bye.")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nServer shutting down...")
