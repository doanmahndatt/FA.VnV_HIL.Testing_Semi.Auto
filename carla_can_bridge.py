"""carla_can_bridge.py - aligned with MiniHIL ADAS latest DBC/firmware"""
 
import sys
import io
if "pytest" not in sys.modules and hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
if "pytest" not in sys.modules and hasattr(sys.stderr, "buffer"):
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')
 
import os
import time
import math
import json
import socket
import threading
import platform
import hashlib
 
import carla
import can
 
 
# =============================================================================
# UDP state broadcast (bridge -> HUD)
# =============================================================================
_UDP_HOST = '127.0.0.1'
_UDP_PORT = 61200
_udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
 
 
"""def _udp_broadcast(throttle, brake, acc_active, target_speed, has_lead, acc_available):
    try:
        payload = json.dumps({
            'thr': round(throttle, 4),
            'brk': round(brake, 4),
            'en': int(acc_active),
            'spd': int(target_speed),
            'hl': int(has_lead),
            'ava': int(acc_available),
        }).encode()
        _udp_sock.sendto(payload, (_UDP_HOST, _UDP_PORT))
    except Exception:
        pass"""

def _udp_broadcast(payload):
    try:
        _udp_sock.sendto(
            json.dumps(payload).encode(),
            (_UDP_HOST, _UDP_PORT)
        )
    except Exception:
        pass
 
 
# =============================================================================
# CAN config
# =============================================================================
CARLA_HOST = '127.0.0.1'
CARLA_PORT = 2000
 
CAN_CHANNEL_LINUX = 'can0'
CAN_CHANNEL_WIN = 'PCAN_USBBUS1'
CAN_BITRATE = 500000
 
LOOP_HZ = 50
EV_ROLE = 'ev'
TV_ROLE = 'tv'
EXPECT_TV = os.environ.get("EXPECT_TV", "0").strip().lower() in {"1", "true", "yes", "on"}

try:
    with open(__file__, "rb") as _self_file:
        BRIDGE_BUILD_ID = hashlib.sha1(_self_file.read()).hexdigest()[:12]
except Exception:
    BRIDGE_BUILD_ID = "unknown"
 
# Simulator -> DUT
CAN_ID_VEHICLE_STATE = 0x100
CAN_ID_TARGET_VEHICLE = 0x101
CAN_ID_LANE_MODEL = 0x102
CAN_ID_DRIVER_STATE = 0x103
 
# DUT -> Python
CAN_ID_ADAS_OUTPUT = 0x400
CAN_ID_ADAS_DEBUG = 0x401
CAN_ID_ADAS_STATUS = 0x402
 
 
def _make_can_bus():
    if platform.system() == "Windows":
        return can.Bus(interface='pcan',
                       channel=CAN_CHANNEL_WIN,
                       bitrate=CAN_BITRATE)
 
    return can.Bus(interface='socketcan',
                   channel=CAN_CHANNEL_LINUX,
                   bitrate=CAN_BITRATE)
 
 
# =============================================================================
# Bit helpers for Intel/Little Endian DBC packing
# =============================================================================
def _load_le64(data):
    return int.from_bytes(bytes(data[:8]), byteorder='little', signed=False)
 
 
def _store_le64(raw):
    return raw.to_bytes(8, byteorder='little', signed=False)
 
 
def set_u(data, start, length, value):
    raw = _load_le64(data)
    mask = ((1 << length) - 1) << start
    raw &= ~mask
    raw |= ((int(value) << start) & mask)
    out = _store_le64(raw)
    for i in range(8):
        data[i] = out[i]
 
 
def set_s(data, start, length, value):
    if value < 0:
        value = (1 << length) + value
    set_u(data, start, length, value)
 
 
def get_u(data, start, length):
    raw = _load_le64(data)
    mask = (1 << length) - 1
    return (raw >> start) & mask
 
 
def get_s(data, start, length):
    value = get_u(data, start, length)
    sign_bit = 1 << (length - 1)
    if value & sign_bit:
        value -= (1 << length)
    return value
 
 
def clamp(x, min_v, max_v):
    return max(min_v, min(max_v, x))
 
 
def wrap_angle_deg(x):
    while x > 180.0:
        x -= 360.0
    while x < -180.0:
        x += 360.0
    return x


def _fmt_can_data(data):
    return " ".join(f"{int(b) & 0xFF:02X}" for b in data[:8])


def effective_set_speed_cmd(out):
    set_speed = int(out.get("set_speed_cmd", 0) or 0)
    target_speed = int(out.get("target_speed_cmd", 0) or 0)
    if set_speed > 0:
        return set_speed
    if bool(out.get("acc_active", False)) and target_speed > 0:
        return target_speed
    return 0


def infer_gap_level(tv_distance_m, gap_error_m, fallback=1):
    desired_gap_m = float(tv_distance_m) - float(gap_error_m)
    gap_by_level = {1: 3.0, 2: 5.0, 3: 7.0, 4: 10.0}
    level, distance = min(
        ((level, abs(desired_gap_m - gap_m)) for level, gap_m in gap_by_level.items()),
        key=lambda item: item[1],
    )
    return level if distance <= 1.0 else int(clamp(int(fallback or 1), 1, 4))
 
 
# =============================================================================
# CAN packers
# =============================================================================
def pack_vehicle_state(vehicle_speed_kph, steering_angle_deg, yaw_rate_deg_s):
    data = bytearray(8)
    set_u(data, 0, 16, int(clamp(vehicle_speed_kph * 10.0, 0, 65535)))
    set_s(data, 16, 16, int(clamp(steering_angle_deg * 10.0, -32768, 32767)))
    set_s(data, 32, 16, int(clamp(yaw_rate_deg_s * 100.0, -32768, 32767)))
    return data
 
 
def pack_target_vehicle(tv_present, tv_distance_m, tv_rel_speed_kph):
    data = bytearray(8)
    set_u(data, 0, 1, 1 if tv_present else 0)
    set_u(data, 1, 15, int(clamp(tv_distance_m * 10.0, 0, 32767)))
    set_s(data, 16, 16, int(clamp(tv_rel_speed_kph * 10.0, -32768, 32767)))
    return data
 
 
def pack_lane_model(lane_offset_m, lane_radius_m, lane_valid):
    data = bytearray(8)
    set_s(data, 0, 16, int(clamp(lane_offset_m * 100.0, -32768, 32767)))
    set_u(data, 16, 16, int(clamp(lane_radius_m, 0, 65535)))
    set_u(data, 32, 1, 1 if lane_valid else 0)
    return data
 
 
def pack_driver_state(brake_pct, accel_pct, driver_steer_torque_nm):
    data = bytearray(8)
    set_u(data, 0, 8, int(clamp(brake_pct, 0, 100)))
    set_u(data, 8, 8, int(clamp(accel_pct, 0, 100)))
    set_s(data, 16, 16, int(clamp(driver_steer_torque_nm * 10.0, -32768, 32767)))
    return data
 
 
# =============================================================================
# CAN decoders
# =============================================================================
def decode_adas_output(data):
    return {
        "acc_active": bool(get_u(data, 0, 1)),
        "lka_active": bool(get_u(data, 1, 1)),
        "lcc_active": bool(get_u(data, 2, 1)),
        "aeb_active": bool(get_u(data, 3, 1)),
        "acc_mode": int(get_u(data, 4, 2)),
        "target_speed_cmd": int(get_u(data, 8, 8)),
        "throttle_request_pct": int(get_u(data, 16, 8)),
        "brake_request_pct": int(get_u(data, 24, 8)),
        "steering_request_deg": float(get_s(data, 32, 16)) * 0.1,
        "set_speed_cmd": int(get_u(data, 48, 8)),
        "gap_raw": int(get_u(data, 56, 2)),
        "gap_level": int(get_u(data, 56, 2)) + 1,
    }
 
 
def decode_adas_debug(data):
    return {
        "ttc_s": float(get_u(data, 0, 16)) * 0.01,
        "lane_center_error_m": float(get_s(data, 16, 16)) * 0.01,
        "gap_error_m": float(get_s(data, 32, 16)) * 0.01,
        "speed_error_kph": float(get_s(data, 48, 16)) * 0.01,
    }
 
 
def decode_adas_status(data):
    return {
        "arbitration_source": int(get_u(data, 0, 8)),
        "acc_available": bool(get_u(data, 8, 1)),
        "lka_available": bool(get_u(data, 9, 1)),
        "lcc_available": bool(get_u(data, 10, 1)),
        "aeb_available": bool(get_u(data, 11, 1)),
        "driver_override_active": bool(get_u(data, 12, 1)),
        "safety_override_active": bool(get_u(data, 13, 1)),
    }
 
 
# =============================================================================
# Bridge
# =============================================================================
class CARLACANBridge:
    def __init__(self):
        print("[BRIDGE] Connecting to CARLA...", flush=True)
        self.client = carla.Client(CARLA_HOST, CARLA_PORT)
        self.client.set_timeout(10.0)
        self.world = self.client.get_world()
        print(f"[BRIDGE] CARLA connected â€” map={self.world.get_map().name}", flush=True)

        self.ev = None
        self.tv = None

        print("[BRIDGE] Initialising CAN bus...", flush=True)
        try:
            self.bus = _make_can_bus()
            print(f"[BRIDGE] CAN bus OK: {self.bus}", flush=True)
            print(f"[BRIDGE] Script: {os.path.abspath(__file__)} build={BRIDGE_BUILD_ID}", flush=True)
        except Exception as e:
            print(f"[BRIDGE] FATAL: CAN bus init failed: {e}", flush=True)
            import traceback; traceback.print_exc()
            raise
        self._running = False
        self._lock = threading.Lock()
 
        # Latest control from DUT
        self._throttle = 0.0
        self._brake = 0.0
        self._steer_norm = 0.0
 
        self._acc_active = False
        self._aeb_active = False
        self._lka_active = False
        self._lcc_active = False

        self._lka_available = True
        self._lcc_available = True
        self._aeb_available = True

        self._driver_override = False
        self._safety_override = False

        self._acc_mode = 0
        self._arb_source = 0

        self._ttc = 999.0
        self._lane_error = 0.0
        self._gap_error = 0.0
        self._speed_error = 0.0
        self._acc_available = True
        self._target_speed_cmd = 0
        self._set_speed_cmd = 0
        self._raw_set_speed_cmd = 0
        self._gap_level = 1
        self._gap_raw = 0
        self._last_tv_distance_m = 200.0
        self._has_lead = False
 
        self._last_output = None
        self._last_status = None
        self._last_debug_print = 0.0
        self._last_tv_search = 0.0
        self._apply_cnt = 0
        self._send_cnt = 0
 
    # -------------------------------------------------------------------------
    # CARLA actor discovery
    # -------------------------------------------------------------------------
    def find_actors(self, timeout=30.0):
        print("[BRIDGE] Waiting for scenario actors from ScenarioRunner...", flush=True)
        print(f"[BRIDGE] Map: {self.world.get_map().name}", flush=True)

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                self.ev = None if self.ev is None or not self.ev.is_alive else self.ev
                self.tv = None if self.tv is None or not self.tv.is_alive else self.tv

                for actor in self.world.get_actors().filter('vehicle.*'):
                    role = actor.attributes.get('role_name', '')
                    if role == EV_ROLE:
                        self.ev = actor
                    elif role == TV_ROLE:
                        self.tv = actor

                if self.ev is not None and (not EXPECT_TV or self.tv is not None):
                    print(f"[BRIDGE] ev attached id={self.ev.id}", flush=True)
                    if self.tv is not None:
                        print(f"[BRIDGE] tv discovered id={self.tv.id}", flush=True)
                    else:
                        print("[BRIDGE] tv not present yet; target discovery continues in CAN loop", flush=True)

                    self.ev.apply_control(carla.VehicleControl(
                        throttle=0.0,
                        brake=0.0,
                        steer=0.0,
                        hand_brake=False,
                        manual_gear_shift=False,
                        reverse=False
                    ))
                    self._attach_spectator()
                    return True
            except Exception as e:
                print(f"[BRIDGE] actor attach WARNING: {e}", flush=True)

            time.sleep(0.2)

        expected = f"EV role '{EV_ROLE}'"
        if EXPECT_TV:
            expected += f" and TV role '{TV_ROLE}'"
        raise RuntimeError(f"[BRIDGE] FATAL: {expected} were not spawned by ScenarioRunner")

    def _refresh_tv_actor(self, force=False):
        if self.tv is not None and self.tv.is_alive:
            return self.tv

        now = time.monotonic()
        if not force and (now - self._last_tv_search) < 0.5:
            return None
        self._last_tv_search = now

        try:
            for actor in self.world.get_actors().filter('vehicle.*'):
                if self.ev is not None and actor.id == self.ev.id:
                    continue
                if actor.attributes.get('role_name', '') == TV_ROLE:
                    self.tv = actor
                    print(f"[BRIDGE] tv discovered id={self.tv.id}", flush=True)
                    return self.tv
        except Exception as e:
            print(f"[BRIDGE] tv discovery WARNING: {e}", flush=True)

        self.tv = None
        return None
 
    def _attach_spectator(self):
        try:
            spectator = self.world.get_spectator()
            ev_tf = self.ev.get_transform()
 
            cam_loc = ev_tf.location + carla.Location(x=0.0, y=0.0, z=10.0)
            cam_rot = carla.Rotation(pitch=-25.0, yaw=ev_tf.rotation.yaw, roll=0.0)
            spectator.set_transform(carla.Transform(cam_loc, cam_rot))
        except Exception as e:
            print(f"[BRIDGE] spectator WARNING: {e}", flush=True)
 
    # -------------------------------------------------------------------------
    # State extraction
    # -------------------------------------------------------------------------
    @staticmethod
    def _speed_kph(vec):
        return math.sqrt(vec.x * vec.x + vec.y * vec.y + vec.z * vec.z) * 3.6
 
    def _calc_lane_state(self):
        try:
            m = self.world.get_map()
            ev_tf = self.ev.get_transform()
            ev_loc = ev_tf.location
            wp = m.get_waypoint(ev_loc, project_to_road=True, lane_type=carla.LaneType.Driving)
 
            if wp is None:
                return 0.0, 0.0, False
 
            center = wp.transform.location
            right = wp.transform.get_right_vector()
 
            dx = ev_loc.x - center.x
            dy = ev_loc.y - center.y
            lane_offset_m = dx * right.x + dy * right.y
 
            next_wps = wp.next(2.0)
            if next_wps:
                wp2 = next_wps[0]
                dyaw = wrap_angle_deg(wp2.transform.rotation.yaw - wp.transform.rotation.yaw)
                if abs(dyaw) < 0.5:
                    lane_radius_m = 5000.0
                else:
                    lane_radius_m = abs(2.0 / math.radians(dyaw))
            else:
                lane_radius_m = 5000.0
 
            lane_radius_m = clamp(lane_radius_m, 0.0, 5000.0)
            return lane_offset_m, lane_radius_m, True
 
        except Exception:
            return 0.0, 0.0, False
 
    def _calc_target_state(self):
        self._refresh_tv_actor()

        if self.tv is None or (not self.tv.is_alive):
            return False, 200.0, 0.0
 
        try:
            ev_loc = self.ev.get_location()
            tv_loc = self.tv.get_location()
            m = self.world.get_map()
 
            wev = m.get_waypoint(ev_loc, project_to_road=True, lane_type=carla.LaneType.Driving)
            wtv = m.get_waypoint(tv_loc, project_to_road=True, lane_type=carla.LaneType.Driving)
 
            if wev is None or wtv is None:
                return False, 200.0, 0.0
 
            same_lane = (wev.road_id == wtv.road_id and wev.lane_id == wtv.lane_id)
 
            dx = tv_loc.x - ev_loc.x
            dy = tv_loc.y - ev_loc.y
            dz = tv_loc.z - ev_loc.z
            center_dist = math.sqrt(dx * dx + dy * dy + dz * dz)
 
            if (not same_lane) or center_dist > 200.0:
                return False, 200.0, 0.0
 
            veh_offset = 4.3
            bumper_dist = max(0.0, center_dist - veh_offset)
 
            ego_speed = self._speed_kph(self.ev.get_velocity())
            tv_speed = self._speed_kph(self.tv.get_velocity())
            rel_speed = tv_speed - ego_speed  # must match DUT assumption: TV - Ego
 
            return True, bumper_dist, rel_speed
 
        except Exception:
            return False, 200.0, 0.0
 
    def get_state(self):
        ego_speed = self._speed_kph(self.ev.get_velocity())
 
        ev_ctrl = self.ev.get_control()
        steering_angle_deg = float(ev_ctrl.steer) * 360.0
 
        ang_vel = self.ev.get_angular_velocity()
        yaw_rate_deg_s = float(ang_vel.z) * 57.2957795
 
        lane_offset_m, lane_radius_m, lane_valid = self._calc_lane_state()
        tv_present, tv_distance_m, tv_rel_speed_kph = self._calc_target_state()
 
        self._has_lead = bool(tv_present)
        self._last_tv_distance_m = float(tv_distance_m)
 
        return {
            "vehicle_speed_kph": ego_speed,
            "steering_angle_deg": steering_angle_deg,
            "yaw_rate_deg_s": yaw_rate_deg_s,
            "lane_offset_m": lane_offset_m,
            "lane_radius_m": lane_radius_m,
            "lane_valid": lane_valid,
            "tv_present": tv_present,
            "tv_distance_m": tv_distance_m,
            "tv_rel_speed_kph": tv_rel_speed_kph,
            "brake_pedal_pct": 0,
            "accelerator_pedal_pct": 0,
            "driver_steering_torque_nm": 0.0,
        }
 
    # -------------------------------------------------------------------------
    # CAN TX to DUT
    # -------------------------------------------------------------------------
    def _send_msg(self, can_id, data):
        msg = can.Message(
            arbitration_id=can_id,
            data=bytes(data),
            is_extended_id=False
        )
        self.bus.send(msg)
 
    def send_state(self, st):
        self._send_msg(
            CAN_ID_VEHICLE_STATE,
            pack_vehicle_state(
                st["vehicle_speed_kph"],
                st["steering_angle_deg"],
                st["yaw_rate_deg_s"]
            )
        )
 
        self._send_msg(
            CAN_ID_TARGET_VEHICLE,
            pack_target_vehicle(
                st["tv_present"],
                st["tv_distance_m"],
                st["tv_rel_speed_kph"]
            )
        )
 
        self._send_msg(
            CAN_ID_LANE_MODEL,
            pack_lane_model(
                st["lane_offset_m"],
                st["lane_radius_m"],
                st["lane_valid"]
            )
        )
 
        self._send_msg(
            CAN_ID_DRIVER_STATE,
            pack_driver_state(
                st["brake_pedal_pct"],
                st["accelerator_pedal_pct"],
                st["driver_steering_torque_nm"]
            )
        )
 
        self._send_cnt += 1
        if self._send_cnt % 50 == 0:
            print(
                f"[TX->DUT] ego={st['vehicle_speed_kph']:.1f}kph "
                f"tv_present={int(st['tv_present'])} "
                f"dist={st['tv_distance_m']:.1f}m "
                f"rel={st['tv_rel_speed_kph']:.1f}kph "
                f"lane_valid={int(st['lane_valid'])} "
                f"offset={st['lane_offset_m']:.2f}m"
            )
 
    # -------------------------------------------------------------------------
    # CAN RX from DUT
    # -------------------------------------------------------------------------
    def rx_thread(self):
        while self._running:
            msg = self.bus.recv(timeout=0.1)
            if msg is None:
                continue
 
            can_id = msg.arbitration_id
            data = bytearray(msg.data)
 
            try:
                if can_id == CAN_ID_ADAS_OUTPUT:
                    out = decode_adas_output(data)
 
                    with self._lock:
                        self._throttle = clamp(out["throttle_request_pct"] / 100.0, 0.0, 1.0)
                        self._brake = clamp(out["brake_request_pct"] / 100.0, 0.0, 1.0)
                        self._steer_norm = clamp(out["steering_request_deg"] / 360.0, -1.0, 1.0)
 
                    self._acc_active = out["acc_active"]
                    self._aeb_active = out["aeb_active"]
                    self._lka_active = out["lka_active"]
                    self._lcc_active = out["lcc_active"]
                    self._acc_mode = out["acc_mode"]
                    self._target_speed_cmd = out["target_speed_cmd"]
                    self._raw_set_speed_cmd = out["set_speed_cmd"]
                    self._set_speed_cmd = effective_set_speed_cmd(out)
                    self._gap_raw = out["gap_raw"]
                    if out["gap_raw"] > 0:
                        self._gap_level = out["gap_level"]
                    elif self._has_lead:
                        self._gap_level = infer_gap_level(
                            self._last_tv_distance_m,
                            self._gap_error,
                            self._gap_level,
                        )
 
                    if self._last_output != out:
                        print(
                            f"[RX<-DUT 0x400 raw={_fmt_can_data(data)}] "
                            f"ACC={int(out['acc_active'])} "
                            f"AEB={int(out['aeb_active'])} "
                            f"mode={out['acc_mode']} "
                            f"target={out['target_speed_cmd']}kph "
                            f"set={self._set_speed_cmd}kph "
                            f"raw_set={out['set_speed_cmd']}kph "
                            f"gap={self._gap_level} "
                            f"raw_gap={out['gap_raw']} "
                            f"thr={out['throttle_request_pct']}% "
                            f"brk={out['brake_request_pct']}% "
                            f"str={out['steering_request_deg']:.1f}deg"
                        )
                        self._last_output = out
 
                    """_udp_broadcast(
                        self._throttle,
                        self._brake,
                        self._acc_active,
                        self._target_speed_cmd,
                        self._has_lead,
                        self._acc_available
                    )"""
                    _udp_broadcast({
                        "thr": self._throttle,
                        "brk": self._brake,
                        "acc": self._acc_active,
                        "lka": self._lka_active,
                        "lcc": self._lcc_active,
                        "aeb": self._aeb_active,
                        "acc_avl": self._acc_available,
                        "lka_avl": self._lka_available,
                        "lcc_avl": self._lcc_available,
                        "aeb_avl": self._aeb_available,
                        "mode": self._acc_mode,
                        "spd": self._target_speed_cmd,
                        "set_spd": self._set_speed_cmd,
                        "raw_set_spd": self._raw_set_speed_cmd,
                        "gap": self._gap_level,
                        "raw_gap": self._gap_raw,
                        "ttc": self._ttc,
                        "lane_err": self._lane_error,
                        "gap_err": self._gap_error,
                        "spd_err": self._speed_error,
                        "drv_ovr": self._driver_override,
                        "safe_ovr": self._safety_override,
                        "arb": self._arb_source,
                        "lead": self._has_lead
                    })
                elif can_id == CAN_ID_ADAS_DEBUG:
                    dbg = decode_adas_debug(data)
                    self._ttc = dbg["ttc_s"]
                    self._lane_error = dbg["lane_center_error_m"]
                    self._gap_error = dbg["gap_error_m"]
                    self._speed_error = dbg["speed_error_kph"]
                    now = time.time()
                    if now - self._last_debug_print > 0.5:
                        print(
                            f"[RX<-DUT 0x401] TTC={dbg['ttc_s']:.2f}s "
                            f"lane_err={dbg['lane_center_error_m']:.2f}m "
                            f"gap_err={dbg['gap_error_m']:.2f}m "
                            f"spd_err={dbg['speed_error_kph']:.2f}kph"
                        )
                        self._last_debug_print = now
 
                elif can_id == CAN_ID_ADAS_STATUS:
                    status = decode_adas_status(data)
                    self._acc_available = status["acc_available"]
                    self._arb_source = status["arbitration_source"]
                    self._lka_available = status["lka_available"]
                    self._lcc_available = status["lcc_available"]
                    self._aeb_available = status["aeb_available"]
                    self._driver_override = status["driver_override_active"]
                    self._safety_override = status["safety_override_active"]
 
                    if self._last_status != status:
                        print(
                            f"[RX<-DUT 0x402] arb={status['arbitration_source']} "
                            f"ACC_avl={int(status['acc_available'])} "
                            f"LKA_avl={int(status['lka_available'])} "
                            f"LCC_avl={int(status['lcc_available'])} "
                            f"AEB_avl={int(status['aeb_available'])} "
                            f"drv_ovr={int(status['driver_override_active'])} "
                            f"safe_ovr={int(status['safety_override_active'])}"
                        )
                        self._last_status = status
 
            except Exception as e:
                print(f"[RX ERROR] id=0x{can_id:03X} err={e}", flush=True)
 
    # -------------------------------------------------------------------------
    # Apply control to CARLA
    # -------------------------------------------------------------------------
    def apply_control(self):
        with self._lock:
            throttle = self._throttle
            brake = self._brake
            steer_norm = self._steer_norm
 
        throttle = clamp(float(throttle), 0.0, 1.0)
        brake = clamp(float(brake), 0.0, 1.0)
        steer_norm = clamp(float(steer_norm), -1.0, 1.0)

        if throttle < 0.01:
            throttle = 0.0
        if brake < 0.01:
            brake = 0.0

        cmd_throttle = 0.0 if brake > 0.0 else throttle
 
        ctrl = carla.VehicleControl(
            throttle=cmd_throttle,
            brake=brake,
            steer=steer_norm,
            hand_brake=False,
            manual_gear_shift=False,
            reverse=False
        )
 
        self.ev.apply_control(ctrl)
        self._apply_cnt += 1
 
        if self._apply_cnt % 25 == 0:
            after = self.ev.get_control()
            spd = self._speed_kph(self.ev.get_velocity())
            print(
                f"[APPLY] cmd_thr={cmd_throttle:.3f} "
                f"cmd_brk={brake:.3f} "
                f"cmd_steer={steer_norm:.3f} "
                f"actual_thr={after.throttle:.3f} "
                f"actual_brk={after.brake:.3f} "
                f"actual_steer={after.steer:.3f} "
                f"spd={spd:.1f}kph"
            )
 
    # -------------------------------------------------------------------------
    # Main loop
    # -------------------------------------------------------------------------
    def run(self):
        self.find_actors()
 
        self._running = True
        rx = threading.Thread(target=self.rx_thread, daemon=True)
        rx.start()
 
        print("[BRIDGE] Running - Ctrl+C to stop", flush=True)
        print("[BRIDGE] DUT latest CAN mapping active", flush=True)
        print("[BRIDGE] STM32 buttons:", flush=True)
        print("         PA3  -> ACC ON/OFF", flush=True)
        print("         PC13 -> SET SPEED UP", flush=True)
        print("         PA0  -> SET SPEED DOWN", flush=True)
        print("         PB1  -> GAP UP", flush=True)
        print("         PA6  -> GAP DOWN", flush=True)
 
        interval = 1.0 / LOOP_HZ
 
        while self._running:
            t0 = time.monotonic()
            try:
                st = self.get_state()
                self.send_state(st)
                self.apply_control()
 
                if self._send_cnt % 100 == 0:
                    self._attach_spectator()
 
            except Exception as e:
                import traceback
                print(f"[WARN] {e}", flush=True)
                traceback.print_exc()
 
            dt = time.monotonic() - t0
            time.sleep(max(0.0, interval - dt))
 
    def stop(self):
        self._running = False
        try:
            self.bus.shutdown()
        except Exception:
            pass
        print("[BRIDGE] Stopped", flush=True)
 
 
if __name__ == '__main__':
    bridge = CARLACANBridge()
    try:
        bridge.run()
    except KeyboardInterrupt:
        pass
    finally:
        bridge.stop()
