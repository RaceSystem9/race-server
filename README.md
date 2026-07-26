# 🏁 RaceSystem

> **ROS2 기반 자율주행 대회 운영 시스템**
>
> RaceSystem은 Raspberry Pi, ESP32, Windows GUI를 이용하여 자율주행 대회를 운영하기 위한 통합 플랫폼입니다.

# 🏁 race-server

> **ROS2 기반 대회 운영 Core 시스템**

`race-server`는 RaceSystem의 핵심 프로그램입니다.

Raspberry Pi에서 실행되며 경기 진행, 시간 측정, 순위 계산, 장치 제어, 데이터 저장 등 모든 핵심 기능을 담당합니다.

---

## 주요 기능

* RaceEngine (상태 머신)
* TimingEngine (기록 측정)
* RankingEngine (순위 계산)
* EventBus (이벤트 처리)
* TeamManager (팀 관리)
* DatabaseManager (SQLite)
* DeviceMonitor (ESP32 상태 감시)
* BroadcastService (방송 데이터 생성)

---

## 개발 환경

* Ubuntu 22.04
* ROS2 Humble
* Python 3
* SQLite

---

## 프로젝트 구조

```text
src/
config/
database/
logs/
tests/
```

---

## 관련 Repository

* race-gui
* race-esp32
* race-docs
* race-tools

---

RaceSystem Project
