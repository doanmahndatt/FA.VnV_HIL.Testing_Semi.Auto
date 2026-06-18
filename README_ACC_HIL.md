# ACC Mini-HIL — Tài liệu vận hành

**Phiên bản:** HIL Pipeline v2  
**DUT:** STM32F103C8T6 (Blue Pill) — firmware ACC v10g  
**Simulator:** CARLA 0.9.16 + ScenarioRunner  
**CAN:** PCAN-USB @ 500 kbps  
**Tổng test case:** 110 cases — 22 KPI — 5 nhóm  

---

## Mục lục

1. [Kiến trúc hệ thống](#1-kiến-trúc-hệ-thống)
2. [Cấu trúc thư mục](#2-cấu-trúc-thư-mục)
3. [Danh sách KPI](#3-danh-sách-kpi)
4. [Test Suite — 110 cases](#4-test-suite--110-cases)
5. [Cài đặt môi trường](#5-cài-đặt-môi-trường)
6. [Cách vận hành hệ thống](#6-cách-vận-hành-hệ-thống)
7. [Signal Injection Layer](#7-signal-injection-layer)
8. [CAN Frame Reference](#8-can-frame-reference)
9. [Đọc kết quả báo cáo](#9-đọc-kết-quả-báo-cáo)
10. [Troubleshooting](#10-troubleshooting)

---

## 1. Kiến trúc hệ thống

```
┌─────────────────────────────────────────────────────────────────────┐
│                        HARDWARE LAYER                               │
│                                                                     │
│  STM32F103C8T6  ──CAN──  TJA1050  ──CANH/CANL──  PCAN-USB ──USB── PC│
│  (Blue Pill)              (transceiver)            (adapter)        │
└──────────────────────────────┬──────────────────────────────────────┘
                               │ python-can (socketcan/pcan)
┌──────────────────────────────▼──────────────────────────────────────┐
│                        SOFTWARE LAYER (PC)                          │
│                                                                     │
│  ┌─────────────────────┐    ┌──────────────────────────────────┐   │
│  │  CARLA 0.9.16       │    │  ScenarioRunner                  │   │
│  │  (CarlaUE4.exe/sh)  │◄───│  acc_scs_NNN.xosc               │   │
│  │                     │    │  → spawn TV, cut-in/out maneuver │   │
│  └──────────┬──────────┘    └──────────────────────────────────┘   │
│             │                                                       │
│  ┌──────────▼──────────┐    ┌──────────────────────────────────┐   │
│  │ carla_can_bridge.py │    │  signal_injector.py              │   │
│  │ - spawn EV          │    │  - auto-send CAN 0x300 (buttons) │   │
│  │ - get EV/TV state   │    │  - auto-send CAN 0x301 (fault)   │   │
│  │ - send 0x101/0x102  │    │  - timing: t=1s ACC ON, t=1.5s   │   │
│  │ - recv 0x200/0x201  │    │    set_speed, t=2s set_gap, ...  │   │
│  │ - apply_control(EV) │    └──────────────────────────────────┘   │
│  │ - log RT/Fault      │                                            │
│  └──────────┬──────────┘    ┌──────────────────────────────────┐   │
│             │               │  hud.py                          │   │
│             │               │  - pygame HUD realtime           │   │
│  ┌──────────▼──────────┐    │  - speed, dist, TTC, ACC state   │   │
│  │   STM32 ECU         │    │  - camera: 10m above EV, -25°    │   │
│  │  acc_controller.c   │    └──────────────────────────────────┘   │
│  │  - ACC logic        │                                            │
│  │  - P-controller     │    ┌──────────────────────────────────┐   │
│  │  - gap 1-4          │    │  test_runner_ws.py               │   │
│  │  - camera fault     │    │  - WebSocket server :9765        │   │
│  └─────────────────────┘    │  - orchestrate 110 cases         │   │
│                             │  - run injector per case         │   │
│                             │  - call report_gen after each    │   │
│                             └──────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────┘
                               │ WebSocket ws://localhost:9765
┌──────────────────────────────▼──────────────────────────────────────┐
│                        GUI LAYER                                    │
│                                                                     │
│  acc_hil_launcher.html  (open in browser)                           │
│  - Select Cases: filter by KPI group, select/deselect               │
│  - Start / Stop button                                              │
│  - Results tab: pass/fail per case                                  │
│  - KPI Stats tab: fail rate per KPI                                 │
│  - Log tab: realtime terminal                                       │
└─────────────────────────────────────────────────────────────────────┘
                               │
┌──────────────────────────────▼──────────────────────────────────────┐
│                        ANALYSIS LAYER                               │
│                                                                     │
│  signal_logger.py  → parse bridge.log → signals.csv                │
│  kpi_engine.py     → evaluate 7 KPI groups → CaseVerdict           │
│  report_gen.py     → HTML + Excel + signal plots → report/          │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 2. Cấu trúc thư mục

```
hil_v2_runner/                      ← Thư mục gốc dự án
│
├── acc_hil_launcher.html            ← GUI (mở bằng browser)
├── test_runner_ws.py                ← WebSocket server + orchestrator
├── signal_injector.py               ← Signal injection layer
├── carla_can_bridge.py              ← CARLA ↔ CAN bridge + EV spawn
├── hud.py                           ← Pygame HUD realtime
├── kpi_engine.py                    ← KPI evaluation (7 KPI groups)
├── signal_logger.py                 ← Parse bridge.log → signals.csv
├── report_gen.py                    ← HTML + Excel report generator
├── test_suite.json                  ← 110 test case definitions
│
├── hil_v2_scenarios/                ← 110 xosc scenario files
│   ├── acc_scs_001.xosc
│   ├── acc_scs_002.xosc
│   └── ... (110 files)
│
├── logs/                            ← Tự tạo khi chạy test
│   ├── batch_20260601_143000.txt    ← Summary text
│   ├── case_acc_scs_001/
│   │   ├── bridge.log               ← TRACE, APPLY, FAULT logs
│   │   ├── rt_fault.log             ← JSON: RT stats + fault events
│   │   ├── scenario.log             ← ScenarioRunner output
│   │   ├── signals.csv              ← Time-series (auto-generated)
│   │   └── signals.png              ← Signal plot (auto-generated)
│   └── case_acc_scs_002/
│       └── ...
│
└── report/                          ← Tự tạo sau mỗi case
    ├── index.html                   ← Dashboard tổng hợp
    ├── acc_hil_report.xlsx          ← Excel 4 sheet
    ├── verdicts.json                ← Machine-readable
    └── cases/
        ├── case_acc_scs_001.html    ← Chi tiết + signal plot
        └── ...
```

---

## 3. Danh sách KPI

### Nhóm T — Real-Time Performance
> Xác minh latency xử lý, timing constraints, scheduling behavior

| KPI | Tên | Pass Condition | Chuẩn |
|-----|-----|----------------|-------|
| T-01 | CAN E2E latency mean | Mean latency < **100 ms** | ISO 11898 |
| T-02 | CAN E2E latency max | Max latency < **200 ms**; P95 < 150 ms | ISO 11898 |
| T-03 | Bridge loop period | Mean < **12 ms**; max < 20 ms; overruns ≤ 5/run | AUTOSAR |
| T-04 | ECU control cycle | STM32 loop T3 < **20 ms** (từ CAN 0x201) | AUTOSAR CP |

### Nhóm A — Actuation & I/O
> Xác minh actuator output, signal range, update rate, saturation

| KPI | Tên | Pass Condition | Chuẩn |
|-----|-----|----------------|-------|
| A-01 | Min following distance | Bumper-to-bumper ≥ **3.0 m** khi has_lead=1 | ISO 15622 |
| A-02 | Cut-in reaction time | Brake response sau cut-in < **500 ms** | UNECE R152 |
| A-03 | Speed tracking error | \|ego_spd − set_spd\| < **1.0 km/h** (no lead, sau 5s settling) | ISO 15622 §6.3 |
| A-04 | Throttle/brake stability | Thr/Brk reversals ≤ **3/s** khi following | Internal |
| A-05 | Cut-out resume time | Thời gian về set_speed ±1 km/h sau TV cut-out < **5.0 s** | ISO 15622 |
| A-06 | Gap level mapping | Steady-state dist = GAP_DIST[level] ± **0.5 m** | System spec |

### Nhóm E — Fault Handling & Safety
> Xác minh fault detection, fallback, fail-safe behavior

| KPI | Tên | Pass Condition | Chuẩn |
|-----|-----|----------------|-------|
| E-01 | CARLA actuator rejection | CARLA_CTRL_REJECTED events ≤ **3** per run | ISO 26262 ASIL |
| E-03 | Safe state at ACC-off | Max brake trong 500ms sau ACC disable ≤ **0.8** | ISO 26262 §10 |
| E-04 | Cut-out speed fallback | EV speed ≤ set_spd + **5 km/h** sau TV cut-out | ISO 15622 |
| E-05 | CAN loss fallback | ECU giữ last control ≤ 500ms → throttle=0 brake=0 | ISO 26262 §10 |

### Nhóm B — Boundary Confirmation
> Xác nhận boundary-critical behaviors dưới điều kiện phần cứng thật

| KPI | Tên | Pass Condition | Chuẩn |
|-----|-----|----------------|-------|
| B-01 | Min speed operation | ACC stable khi ego_spd < **5 km/h** | ISO 15622 §5.1 |
| B-02 | Max speed operation | Speed tracking error < 1.0 km/h tại set_spd = **130 km/h** | ISO 15622 §5.1 |
| B-03 | Gap level boundary | Không overshoot/undershoot > **0.5 m** khi switch gap 1↔4 | System spec |
| B-04 | Very close cut-in | A-01 vẫn pass khi TV cut-in tại < **5 m** | UNECE R152 §5 |

### Nhóm I — System Integration Robustness
> Xác minh arbitration, priority handling, multi-unit interaction

| KPI | Tên | Pass Condition | Chuẩn |
|-----|-----|----------------|-------|
| I-01 | Control priority | Bridge apply_control wins > **95%** frames (match_thr=OK) | System design |
| I-02 | Multi-vehicle detection | Chọn đúng TV (same lane, nearest) khi có 2+ vehicles | System spec |
| I-03 | Button input arbitration | 5 buttons respond ≤ **500 ms** debounce; no phantom press | HW spec |
| I-04 | HUD data consistency | \|HUD_spd − CAN_spd\| < **0.5 km/h**; \|HUD_dist − CAN_dist\| < **0.3 m** | System spec |

---

## 4. Test Suite — 110 cases

### Phân bố theo nhóm KPI

| Nhóm | Case ID | Số lượng | Nội dung |
|------|---------|----------|----------|
| **A + T** | acc_scs_001 – 030 | 30 | Cut-in/out: 5 env × 2 speed × 3 vehicle |
| **A** | acc_scs_031 – 035 | 5 | Free-speed: speed tracking không có TV |
| **A** | acc_scs_036 – 040 | 5 | Gap level mapping: gap 1–4 steady state |
| **E** | acc_scs_041 – 045 | 5 | CARLA control rejection detection |
| **E** | acc_scs_046 – 050 | 5 | ACC disable safe state (t=10–20s) |
| **E** | acc_scs_051 – 055 | 5 | Cut-out speed fallback |
| **E** | acc_scs_056 – 060 | 5 | CAN loss fallback (200–600ms) |
| **E** | acc_scs_061 – 065 | 5 | Camera fault → ACC auto-disable |
| **B** | acc_scs_071 – 075 | 5 | Low speed (5–15 km/h) |
| **B** | acc_scs_076 – 080 | 5 | High speed (80–130 km/h) |
| **B** | acc_scs_081 – 085 | 5 | Gap switch 1↔4 no overshoot |
| **B** | acc_scs_086 – 090 | 5 | Close cut-in < 5 m |
| **T** | acc_scs_091 – 095 | 5 | ECU cycle time monitoring |
| **I** | acc_scs_096 – 100 | 5 | Bridge control priority |
| **I** | acc_scs_101 – 105 | 5 | Multi-vehicle detection |
| **I** | acc_scs_106 – 108 | 3 | Button sequence automation |
| **I** | acc_scs_109 – 110 | 2 | HUD data consistency |
| **Tổng** | | **110** | |

### Coverage tối thiểu mỗi KPI: ≥ 5 cases

| KPI | Cases |
|-----|-------|
| T-01, T-02 | 30 |
| T-03, T-04 | 35 |
| A-01 | 40 |
| A-02 | 35 |
| A-03 | 10 |
| A-04, A-05 | 30 |
| A-06 | 10 |
| E-01, E-03, E-04 | 5–10 |
| E-05 | 5 |
| B-01 – B-04 | 5 mỗi KPI |
| I-01 – I-04 | 5 mỗi KPI |

### Điều kiện môi trường (30 case nhóm A+T)

| Env | Light | TV Speed | TV Type | Cases |
|-----|-------|----------|---------|-------|
| Sunny | Day | 3, 6 m/s | car, truck, bus | 6 |
| Rain | Day | 3, 6 m/s | car, truck, bus | 6 |
| Rain | Night | 3, 6 m/s | car, truck, bus | 6 |
| Fog | Day | 3, 6 m/s | car, truck, bus | 6 |
| Fog | Night | 3, 6 m/s | car, truck, bus | 6 |
> Sunny-night bị loại (không hợp lý thực tế)

---

## 5. Cài đặt môi trường

### Linux (Ubuntu 20.04+)

```bash
# 1. Python packages
pip install carla==0.9.16 pygame python-can openpyxl matplotlib websockets

# 2. PCAN-USB driver
sudo modprobe peak_usb
sudo ip link set can0 up type can bitrate 500000 restart-ms 100

# 3. Fix ScenarioRunner (bắt buộc)
cp scenario_manager_fixed.py \
   ~/work/scenario_runner/srunner/scenariomanager/scenario_manager.py

# 4. PYTHONPATH
export PYTHONPATH=~/work/CARLA_0.9.16/PythonAPI/carla:\
~/work/CARLA_0.9.16/PythonAPI:$PYTHONPATH
```

### Windows 11

```powershell
pip install carla==0.9.16 pygame python-can openpyxl matplotlib websockets

# Cài PCAN-USB driver từ: peak-system.com/PCAN-Basic.305.0.html
# Sửa test_runner_ws.py:
#   CAN_CHANNEL_WIN = 'PCAN_USBBUS1'
```

---

## 6. Cách vận hành hệ thống

### 6.1 Thứ tự khởi động (bắt buộc đúng thứ tự)

```
Terminal 1      Terminal 2          Browser
─────────       ──────────          ───────
CARLA  →   test_runner_ws.py  →  acc_hil_launcher.html
           (sau 3s)
```

**Terminal 1 — Khởi động CARLA:**
```bash
cd ~/work/CARLA_0.9.16
./CarlaUE4.sh -quality-level=Low -fps=20
# Chờ đến khi cửa sổ CARLA hiện ra (~30s)
```

**Terminal 2 — Khởi động WebSocket server:**
```bash
cd ~/work/Mini-HIL/Test/Run/hil_v2_runner
export PYTHONPATH=~/work/CARLA_0.9.16/PythonAPI/carla:~/work/CARLA_0.9.16/PythonAPI:$PYTHONPATH
python3 test_runner_ws.py
```

Kết quả mong đợi:
```
[WS] Found 110 xosc files in .../hil_v2_scenarios
[WS] Listening on ws://localhost:9765
[WS] Open acc_hil_launcher.html in browser to connect
```

**Browser — Mở GUI:**
```bash
xdg-open acc_hil_launcher.html
# hoặc: google-chrome acc_hil_launcher.html
# hoặc: firefox acc_hil_launcher.html
```

### 6.2 Chạy test qua GUI

```
1. Nhấn ⟳ Connect          → chấm xanh = kết nối thành công
2. Tab "Select Cases"
   - Chọn nhóm KPI: T / A / E / B / I / ALL
   - Tick/untick từng case
   - "Select all" / "Deselect all"
3. Chọn số lần chạy (Runs: 1–10)
4. Nhấn ▶ Start             → batch bắt đầu tự động
5. Nhấn ⏹ Stop (nếu cần)   → dừng sau case hiện tại
6. Tab "Results"            → xem pass/fail từng case
7. Tab "KPI Stats"          → xem fail rate theo KPI
8. Tab "Log"                → realtime terminal
```

### 6.3 Chạy test qua command line

```bash
# Tất cả 110 case
python3 test_runner_ws.py  # qua GUI
# hoặc
python3 test_runner.py     # thuần command line

# Chỉ nhóm A (case 001–040)
python3 test_runner.py --from-case 1 --to-case 40

# Chỉ nhóm E (case 041–065)
python3 test_runner.py --from-case 41 --to-case 65

# Chỉ nhóm B (case 071–090)
python3 test_runner.py --from-case 71 --to-case 90

# Debug 1 case
python3 test_runner.py --only-case 5

# Tiếp tục từ case bị gián đoạn
python3 test_runner.py --from-case 23

# Headless (không HUD)
python3 test_runner.py --no-hud

# Chỉ generate report từ log cũ
python3 test_runner.py --report-only
```

### 6.4 Quy trình tự động mỗi case

```
test_runner_ws.py nhận lệnh Start
        │
        ▼
[1] ScenarioRunner khởi động (background)
    → load acc_scs_NNN.xosc
    → spawn TV tại road=3 lane=-1 s=30
        │  chờ 8 giây
        ▼
[2] carla_can_bridge.py khởi động (background)
    → spawn EV tại road=3 lane=-2 s=1
    → gear kick manual=True gear=1 (300 frames)
    → bắt đầu gửi CAN 0x101/0x102 → STM32
    → nhận CAN 0x200/0x201 ← STM32
    → apply_control(EV) → CARLA
        │  song song
        ▼
[3] signal_injector.py chạy (thread)
    → t=1.0s: gửi CAN 0x300 [0,1] = ACC ON
    → t=1.5s: gửi CAN 0x300 [1,1]×N = SPD_UP N lần (đạt set_speed)
    → t=2.0s: gửi CAN 0x300 [3,1]×M = GAP_UP M lần (đạt gap target)
    → (tùy case): inject fault, CAN silence, ACC OFF...
        │
        ▼
[4] ScenarioRunner chạy scenario (TV cut-in t=4s, cut-out t=24s)
        │
        ▼
[5] Scenario kết thúc (t=60s hoặc StopTrigger)
        │
        ▼
[6] Cleanup: stop bridge, HUD, injector
        │
        ▼
[7] signal_logger: parse bridge.log → signals.csv
    kpi_engine: evaluate 7 KPI groups → CaseVerdict
    report_gen: cập nhật HTML + Excel
        │
        ▼
[8] Case tiếp theo...
```

---

## 7. Signal Injection Layer

### 7.1 CAN frame inject (PC → STM32)

| Frame ID | Byte | Nội dung | Ví dụ |
|----------|------|----------|-------|
| `0x300` | [0] = btn_id | 0=ACC, 1=SPD↑, 2=SPD↓, 3=GAP↑, 4=GAP↓ | ACC ON: `[0, 1]` |
| `0x300` | [1] = action | 1=press, 0=release | SPD UP: `[1, 1]` |
| `0x301` | [0] = fault | 1=camera fault, 0=clear | Fault: `[1]` |
| `0x302` | [0–1] = duration_ms | uint16 big-endian | 500ms: `[0x01, 0xF4]` |

### 7.2 Sequence tự động theo stype

| stype | Sequence |
|-------|----------|
| `cutin` | t=1s: ACC ON → t=1.5s: set_speed → t=2s: set_gap |
| `free` | t=1s: ACC ON → t=1.5s: set_speed |
| `fault_inject` (cam) | ACC ON → set_speed → t=Ns: inject 0x301 |
| `fault_inject` (ACC off) | ACC ON → set_speed → t=Ns: ACC OFF |
| `fault_inject` (CAN loss) | ACC ON → set_speed → t=5s: inject 0x302 |
| `boundary` | ACC ON → set_speed target → set_gap target |
| `button_inject` | Parse chuỗi `ACC_ON,SPD_UP×5,GAP_UP×2` → gửi từng nút |

### 7.3 Test thủ công injection

```bash
# Dry-run (không cần CAN hardware)
python3 signal_injector.py acc_scs_001

# Với CAN thật
python3 signal_injector.py acc_scs_046  # test ACC disable safe state
```

---

## 8. CAN Frame Reference

### PC → STM32 (Simulator → ECU)

| ID | Byte | Nội dung | Scale |
|----|------|----------|-------|
| `0x100` | [0–3] | Timestamp T1 (uint32 ms) | — |
| `0x101` | [0–1] | ego_speed (uint16) | ÷100 → km/h |
| `0x101` | [2–3] | lead_distance (uint16) | ÷10 → m (bumper-to-bumper) |
| `0x102` | [0–1] | lead_speed (uint16) | ÷100 → km/h |
| `0x102` | [2] | has_lead (byte) | 0/1 |
| `0x300` | [0,1] | Button inject [btn_id, action] | — |
| `0x301` | [0] | Camera fault flag | 0/1 |
| `0x302` | [0–1] | CAN silence duration (ms) | uint16 BE |

### STM32 → PC (ECU → Simulator)

| ID | Byte | Nội dung | Scale |
|----|------|----------|-------|
| `0x200` | [0] | throttle | ÷250 → 0.0–1.0 |
| `0x200` | [1] | brake | ÷250 → 0.0–1.0 |
| `0x200` | [2] | acc_enabled | 0/1 |
| `0x200` | [3] | set_speed | km/h (0–150) |
| `0x200` | [4] | gap_level | 1–4 |
| `0x200` | [5] | has_lead_echo | 0/1 |
| `0x201` | [0–3] | T1_echo (uint32 ms) | timestamp echo |
| `0x201` | [4–7] | T3 (uint32 ms) | ECU tick tại TX |
| `0x202` | [0] | Alert flag | 1=camera fault |

---

## 9. Đọc kết quả báo cáo

### 9.1 HTML Report

```bash
xdg-open report/index.html
```

Nội dung:
- **Dashboard**: Tested/Total, Pass, Fail, Fail Rate, No Data
- **Test Cases table**: từng case với KPI value và status
- **KPI Definitions**: threshold + chuẩn tham chiếu

### 9.2 Excel Report (`report/acc_hil_report.xlsx`)

| Sheet | Nội dung |
|-------|----------|
| **Summary** | Tổng kết: Tested, Total, Coverage %, Pass, Fail, Fail Rate |
| **Fail Cases** | Danh sách case fail: Case ID, env, KPI failed, thời điểm fail |
| **Detail** | Tất cả case: KPI1–7 values, status, timestamp |
| **KPI Statistics** | Pass/Fail/Rate theo từng KPI với formula |

> File tự động tạo tên mới `acc_hil_report_HHMMSS.xlsx` nếu đang mở

### 9.3 Log files

```bash
# Xem log realtime trong khi test
tail -f logs/case_acc_scs_001/bridge.log

# Xem RT/Fault stats
cat logs/case_acc_scs_001/rt_fault.log

# Xem summary batch
cat logs/batch_*.txt
```

### 9.4 Generate report từ log cũ

```bash
python3 report_gen.py --log-root logs --out-dir report
```

---

## 10. Troubleshooting

| Triệu chứng | Nguyên nhân | Fix |
|------------|-------------|-----|
| GUI màn hình trắng | JS error | Mở F12 → Console xem lỗi |
| `ws://localhost:9765` không kết nối | `test_runner_ws.py` chưa chạy | Chạy Terminal 2 |
| `[WS] Found 0 xosc files` | Sai đường dẫn | Kiểm tra `hil_v2_scenarios/` có đủ 110 file |
| EV đứng yên | `scenario_manager.py` chưa được patch | Copy `scenario_manager_fixed.py` |
| `has_lead=0` mãi mãi | TV chưa cut-in hoặc detect sai lane | Xem `[LEAD]` log trong bridge.log |
| Build firmware lỗi `camera_fault` | `acc_state.h` chưa update | Copy `acc_state.h` từ firmware v10g |
| PCAN `bind error` | ScenarioRunner giữ TM port 8000 | Bridge đã xóa `set_autopilot()` — không cần |
| Report Excel bị lỗi khi mở | File đang mở | Script tự tạo file mới `_HHMMSS.xlsx` |
| `[INJECT] CAN bus error` | PCAN chưa kết nối hoặc can0 chưa up | Dry-run mode tự động — injection vẫn log |
| Case timeout sau 120s | xosc parse lỗi hoặc CARLA crash | Xem `scenario.log` của case đó |
| Tất cả case SKIP | `XOSC_DIR` sai | `ls hil_v2_scenarios/acc_scs_*.xosc` verify |

### Lệnh debug nhanh

```bash
# Kiểm tra can0
ip link show can0
candump can0   # xem CAN traffic realtime

# Kiểm tra CARLA đang chạy
python3 -c "import carla; c=carla.Client('localhost',2000); c.set_timeout(5); print(c.get_world().get_map().name)"

# Kiểm tra PCAN
python3 -c "import can; b=can.Bus(interface='socketcan',channel='can0',bitrate=500000); print('CAN OK'); b.shutdown()"

# Test injection dry-run
python3 signal_injector.py acc_scs_046

# Re-generate report
python3 report_gen.py --log-root logs --out-dir report
```

---

## Phụ lục — Firmware Pin Mapping

| Chức năng | Pin | Port | GPIO_PIN |
|-----------|-----|------|----------|
| ACC ON/OFF | A3 | GPIOA | GPIO_PIN_3 |
| Speed UP | C14 | GPIOC | GPIO_PIN_14 |
| Speed DOWN | A0 | GPIOA | GPIO_PIN_0 |
| Gap UP | B1 | GPIOB | GPIO_PIN_1 |
| Gap DOWN | A6 | GPIOA | GPIO_PIN_6 |
| CAN TX | A12 | GPIOA | — (hardware fixed) |
| CAN RX | A11 | GPIOA | — (hardware fixed) |

## Phụ lục — ACC Controller Gains

```c
// Gap level → bumper-to-bumper distance
static const float GAP_DIST[5] = {0, 3.0f, 5.0f, 7.0f, 10.0f};  // m
#define VEHICLE_OFFSET  4.3f    // half(Tesla 2.25) + half(AudiTT 2.05) = 4.3m

// P-controller gains
#define KP_SPEED      0.25f     // throttle/brake ∝ speed error
#define KP_DIST       1.5f      // speed target adjust ∝ distance error
#define SPD_DEADBAND  0.8f      // km/h — no action if |spd_err| < 0.8
#define DIST_DEADBAND 0.5f      // m   — no action if |dist_err| < 0.5
#define MAX_THROTTLE  0.75f
#define MAX_BRAKE     0.65f
```
