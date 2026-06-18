Dưới đây là nội dung `README.md` tóm tắt toàn bộ bối cảnh kỹ thuật của hệ mini-HIL ADAS hiện đang làm, để có thể tiếp tục ở một loop chat mới mà không mất ngữ cảnh. Nội dung tập trung vào cấu trúc hệ thống, giao tiếp CAN, firmware STM32, CARLA bridge và trạng thái tích hợp hiện tại. Có thể chép nguyên văn vào file `README.md` trong repo.

```md
# Mini-HIL ADAS Platform - Project Context Summary

## 1. Mục tiêu hệ thống

Hệ thống đang xây dựng là một nền tảng mini-HIL chi phí thấp để phát triển và kiểm thử các chức năng ADAS trên STM32F103C8T6.

DUT firmware trên STM32F103C8T6 hiện triển khai các chức năng:

- ACC
- LKA
- LCC
- AEB
- Arbitration Manager

Mục tiêu hiện tại là:

- chạy được vòng khép kín giữa CARLA và DUT qua CAN
- điều khiển ego vehicle trong CARLA bằng output từ DUT
- hỗ trợ điều khiển chức năng bằng cả CAN UI và nút cứng trên STM32
- dễ debug và mở rộng trong các loop phát triển tiếp theo

---

## 2. Kiến trúc hệ thống tổng thể

```text
+--------------------+           +---------------------+           +----------------------+
|   CARLA Simulator  | <-------> | carla_can_bridge.py | <-------> | PCAN-USB / CAN Bus   |
+--------------------+           +---------------------+           +----------------------+
                                                                          |
                                                                          |
                                                                  +------------------+
                                                                  | STM32F103C8T6    |
                                                                  | DUT ADAS ECU     |
                                                                  | ACC/LKA/LCC/AEB  |
                                                                  | Arbitration      |
                                                                  +------------------+
                                                                          |
                                                                          |
                                                                  +------------------+
                                                                  | Hardware Buttons |
                                                                  +------------------+
```

**Vai trò từng khối**

- **CARLA Simulator**
  - mô phỏng ego vehicle và target vehicle
  - cung cấp trạng thái xe, target, lane model

- **carla_can_bridge.py**
  - chuyển đổi dữ liệu giữa CARLA và CAN
  - gửi sensor/state từ simulator sang DUT
  - nhận control output từ DUT để apply vào ego vehicle
  - hiện đang chạy trên PC Windows với `python-can` + `PCAN_USBBUS1`

- **PCAN-USB / CAN Bus**
  - cầu nối vật lý giữa PC và DUT
  - bitrate đang dùng: `500 kbps`

- **STM32F103C8T6 DUT**
  - firmware CubeIDE/CubeMX
  - nhận input từ CAN
  - chạy thuật toán ADAS
  - phát output và status/debug lên CAN

- **Hardware Buttons**
  - cho phép điều khiển cục bộ trực tiếp trên board STM32
  - dùng bổ sung ngoài Demo UI qua CAN

---

## 3. Firmware DUT trên STM32

Firmware được tổ chức theo từng module chức năng.

### 3.1 Các module chính

- `acc.c/.h`
- `aeb.c/.h`
- `lka.c/.h`
- `lcc.c/.h`
- `arbitration.c/.h`
- `adas_can.c/.h`
- `adas_controller.c/.h`
- `adas_button.c`
- `adas_buttons.h`
- `adas_types.h`

### 3.2 Luồng xử lý trong DUT

- CAN RX cập nhật input:
  - `VehicleState`
  - `TargetVehicle`
  - `LaneModel`
  - `DriverState`
  - `DriverCommand`

- `AdasButtons_Poll()` cập nhật command nội bộ từ nút cứng

- Scheduler:
  - `20 ms`: chạy logic chính và phát `ADASOutput`
  - `50 ms`: phát `ADASDebug`
  - `100 ms`: phát `ADASStatus`

### 3.3 Các chức năng đã có

**ACC**
- speed mode
- follow mode
- standstill hold
- target speed command
- throttle/brake request

**AEB**
- tính TTC từ `TV_Distance` và `TV_RelSpeed`
- kích hoạt khi `TTC < 3.0 s`
- override longitudinal control

**LKA**
- hỗ trợ lane departure recovery
- chỉ active khi lane hợp lệ và offset vượt ngưỡng

**LCC**
- giữ xe gần tâm làn
- override LKA ở nhánh lateral

**Arbitration**
- ưu tiên:
  - Driver Brake
  - AEB
  - Driver Steering
  - LCC
  - LKA
  - ACC

### 3.4 Timeout sensor chính thức

Tất cả timeout chính thức đang chốt là:

- `VehicleState timeout = 100 ms`
- `TargetVehicle timeout = 100 ms`
- `LaneModel timeout = 100 ms`
- `DriverState timeout = 100 ms`

---

## 4. Nút cứng trên STM32

Các nút được cấu hình trên CubeMX ở chế độ input pull-up, active-low.

### 4.1 Mapping nút

- `PA3`  -> ACC on/off
- `PC13` -> Set speed up
- `PA0`  -> Set speed down
- `PB1`  -> Gap up
- `PA6`  -> Gap down

### 4.2 Trạng thái hiện tại

- đã xác nhận nút bấm trên STM32 có được đọc và có thay đổi command nội bộ
- debounce đang theo polling chu kỳ `20 ms`
- để nhận sự kiện ổn định, nên giữ nút tối thiểu khoảng `40 ms`

---

## 5. CAN interface chuẩn đang dùng

Hệ hiện tại đã đồng bộ theo DBC mới.

## 5.1 Simulator -> DUT

| CAN ID | Tên message | Chu kỳ | Mục đích |
|---|---|---:|---|
| `0x100` | `VehicleState` | 20 ms | tốc độ xe ego, góc lái, yaw rate |
| `0x101` | `TargetVehicle` | 20 ms | target present, distance, relative speed |
| `0x102` | `LaneModel` | 20 ms | lane offset, lane radius, lane valid |
| `0x103` | `DriverState` | 20 ms | brake pedal, accel pedal, steering torque |

## 5.2 Driver command / UI -> DUT

| CAN ID | Tên message | Kiểu |
|---|---|---|
| `0x300` | `DriverCommand` | event |

### `DriverCommand` signals

- `ACC_Enable`
- `LKA_Enable`
- `LCC_Enable`
- `AEB_Enable`
- `SetSpeed`
- `GapLevel`

**Lưu ý về `GapLevel`**
- raw CAN dùng `0..3`
- nội bộ firmware map thành `1..4`

## 5.3 DUT -> Python / Bridge

| CAN ID | Tên message | Chu kỳ | Mục đích |
|---|---|---:|---|
| `0x400` | `ADASOutput` | 20 ms | lệnh điều khiển chính |
| `0x401` | `ADASDebug` | 50 ms | debug TTC/lane/gap/speed |
| `0x402` | `ADASStatus` | 100 ms | available/arbitration/override |

### `ADASOutput` signals

- `ACC_Active`
- `LKA_Active`
- `LCC_Active`
- `AEB_Active`
- `ACC_Mode`
- `TargetSpeedCmd`
- `ThrottleRequest`
- `BrakeRequest`
- `SteeringRequest`

### `ADASDebug` signals

- `TTC`
- `LaneCenterError`
- `GapError`
- `SpeedError`

### `ADASStatus` signals

- `ArbitrationSource`
- `ACC_Available`
- `LKA_Available`
- `LCC_Available`
- `AEB_Available`
- `DriverOverrideActive`
- `SafetyOverrideActive`

---

## 6. DBC đã được cập nhật

Các điểm đã được bổ sung và đồng bộ:

- thêm `AEB_Enable` vào `DriverCommand`
- thêm `ACC_Mode` vào `ADASOutput`
- thêm `ThrottleRequest` vào `ADASOutput`
- thêm `GapError` và `SpeedError` vào `ADASDebug`
- thêm `DriverOverrideActive` và `SafetyOverrideActive` vào `ADASStatus`

---

## 7. Trạng thái build STM32 hiện tại

### 7.1 Tình trạng project

- project được tạo bằng STM32CubeMX / STM32CubeIDE
- chip: `STM32F103C8T6`
- CAN handle đang dùng: `hcan`
- CAN timing hiện tại tương ứng `500 kbps`

### 7.2 `main.c`

`main.c` đã được sửa để:

- init GPIO và CAN
- init `ADAS_Controller`
- chạy scheduler:
  - `20 ms`
  - `50 ms`
  - `100 ms`
- dùng callback:
  - `HAL_CAN_RxFifo0MsgPendingCallback`

### 7.3 `can.c` / `can.h`

- `can.h` đang đúng theo CubeMX
- `can.c` đã bổ sung filter accept-all vào FIFO0
- CAN RX interrupt dùng:
  - `USB_LP_CAN1_RX0_IRQn`

### 7.4 Ghi chú cần có trong `stm32f1xx_it.c`

Phải có IRQ handler:

```c
void USB_LP_CAN1_RX0_IRQHandler(void)
{
  HAL_CAN_IRQHandler(&hcan);
}
```

---

## 8. Trạng thái giao tiếp CAN thực tế đã xác nhận

Đã xác nhận thành công chiều truyền:

```text
STM32 DUT -> CAN bus -> PCAN -> Python trên PC
```

### Dấu hiệu đã xác nhận

Script Python đã đọc được các frame:

- `1024` = `0x400`
- `1025` = `0x401`
- `1026` = `0x402`

Điều đó xác nhận:

- firmware STM32 đang chạy
- CAN TX từ DUT hoạt động
- bitrate STM32 và PCAN đang khớp
- PC nhận được frame thực từ bus

### Điều chưa tự động xác nhận bởi kết quả này

- bridge CARLA có đang gửi đúng format về DUT hay chưa
- DUT có đang nhận đúng sensor CAN từ bridge hay chưa
- logic active của ACC/LKA/AEB có chạy đúng scenario hay chưa

---

## 9. Nguyên nhân lỗi chính đã phát hiện ở phía CARLA bridge

File `carla_can_bridge.py` cũ **không đồng bộ với firmware latest**.

### 9.1 Sai khác chính của file bridge cũ

| Hạng mục | Bridge cũ | Firmware latest |
|---|---|---|
| output DUT mà bridge nghe | `0x200` | `0x400` |
| timing message | `0x201` | không dùng |
| vehicle input | format cũ | `0x100 VehicleState` |
| target input | format cũ | `0x101 TargetVehicle` |
| lane input | thiếu/khác | `0x102 LaneModel` |
| driver input | thiếu/khác | `0x103 DriverState` |
| control scale | `0..250` | `% 0..100` |

### 9.2 Kết luận

Nút bấm trên STM32 không phải lỗi chính.  
Lỗi lớn nhất nằm ở việc `carla_can_bridge.py` cũ gửi sai ID CAN và sai layout payload so với DUT.

---

## 10. Cấu trúc đúng của `carla_can_bridge.py` mới

Bridge mới phải làm đúng các việc sau.

### 10.1 Gửi từ CARLA sang DUT

- đọc trạng thái ego vehicle
- tính:
  - `VehicleSpeed`
  - `SteeringAngle`
  - `YawRate`
- tìm target vehicle và tính:
  - `TV_Present`
  - `TV_Distance`
  - `TV_RelSpeed`
- tính lane state:
  - `LaneOffset`
  - `LaneRadius`
  - `LaneValid`
- gửi `DriverState` mặc định:
  - brake = 0
  - accel = 0
  - steering torque = 0
- phát các frame:
  - `0x100`
  - `0x101`
  - `0x102`
  - `0x103`

### 10.2 Nhận từ DUT về CARLA

- nghe `0x400`:
  - decode `ThrottleRequest`
  - decode `BrakeRequest`
  - decode `SteeringRequest`
- nghe `0x401`:
  - decode TTC / lane / gap / speed debug
- nghe `0x402`:
  - decode available / override / arbitration

### 10.3 Apply control vào CARLA

- `ThrottleRequest %` -> `throttle 0..1`
- `BrakeRequest %` -> `brake 0..1`
- `SteeringRequest deg` -> normalize về `-1..1` cho CARLA

---

## 11. Tình trạng kiểm thử hiện tại

### 11.1 Đã xác nhận

- build firmware STM32 đã qua các lỗi include lớn
- DUT transmit được CAN
- nút cứng trên STM32 có thay đổi command nội bộ
- CAN TX từ STM32 sang PC qua PCAN hoạt động
- nguyên nhân nghi ngờ chính chuyển sang bridge CARLA

### 11.2 Việc cần tiếp tục ở loop mới

- kiểm tra và hoàn thiện `carla_can_bridge.py` mới
- xác nhận DUT nhận đúng `0x100..0x103`
- xác nhận `0x402` báo `ACC_Available = 1` khi input hợp lệ
- bấm nút ACC trên STM32 và kiểm tra `0x400` có thay đổi `ACC_Active`, `ThrottleRequest`
- xác nhận ego vehicle trong CARLA tăng tốc theo `ThrottleRequest`
- kiểm tra follow mode khi có target vehicle cùng lane
- kiểm tra AEB khi TTC < 3s

---

## 12. Các giả định kỹ thuật đang dùng

- `TV_RelSpeed = TV - Ego`
- khi ego đang áp sát target, `TV_RelSpeed` sẽ âm
- AEB dùng:
  - `closing_speed = -TV_RelSpeed`
- CAN bitrate:
  - `500000 bps`
- timeout mọi sensor:
  - `100 ms`
- ACC mode:
  - `0 = OFF`
  - `1 = SPEED`
  - `2 = GAP`
  - `3 = STANDSTILL`

---

## 13. Cấu trúc repo đề xuất

```text
MiniHIL/
├── Core/
│   ├── Inc/
│   │   ├── acc.h
│   │   ├── aeb.h
│   │   ├── lka.h
│   │   ├── lcc.h
│   │   ├── arbitration.h
│   │   ├── adas_types.h
│   │   ├── adas_can.h
│   │   ├── adas_controller.h
│   │   ├── adas_buttons.h
│   │   ├── main.h
│   │   ├── can.h
│   │   └── gpio.h
│   └── Src/
│       ├── acc.c
│       ├── aeb.c
│       ├── lka.c
│       ├── lcc.c
│       ├── arbitration.c
│       ├── adas_can.c
│       ├── adas_controller.c
│       ├── adas_button.c
│       ├── main.c
│       ├── can.c
│       ├── gpio.c
│       └── stm32f1xx_it.c
├── dbc/
│   └── adas_v1.dbc
├── bridge/
│   └── carla_can_bridge.py
└── logs/
```

---

## 14. Điểm quan trọng để tiếp tục ở chat mới

Nếu mở một loop chat mới, cần giữ các context sau:

- DUT là STM32F103C8T6
- firmware latest đã dùng `0x100/0x101/0x102/0x103` vào và `0x400/0x401/0x402` ra
- nút cứng đã xác nhận có tác động command nội bộ
- PCAN đã nhận được frame từ DUT
- lỗi tích hợp lớn nhất đang tập trung ở `carla_can_bridge.py`
- mục tiêu tiếp theo là khép kín vòng:
  - CARLA -> CAN -> DUT -> CAN -> CARLA

---

## 15. Trạng thái tổng kết

Hệ thống đã qua giai đoạn bring-up cơ bản ở phía STM32 DUT và CAN transmit. Phần còn lại cần tập trung là chuẩn hóa hoàn toàn bridge CARLA theo đúng DBC/firmware latest để enable vòng điều khiển closed-loop.

```

File README này đủ để tiếp tục công việc ở một chat mới mà không phải lặp lại toàn bộ lịch sử kỹ thuật. Nó cũng làm rõ ranh giới giữa phần đã xác nhận chạy được và phần vẫn đang cần tích hợp tiếp.