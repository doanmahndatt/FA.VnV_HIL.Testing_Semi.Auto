"""
hud.py — ACC Mini-HIL HUD v4
Layout: camera RGB sensor full 1280x720, panel overlay 220px bên trái
Camera: SpringArm attach EV, distance_scale=1.85 height_scale=1.75 pitch=6.0
Panel: pygame.Surface SRCALPHA overlay, ACC state từ UDP bridge
"""

import sys
import io
import os
import math
import time
import queue
import socket
import json
import weakref
import threading
import traceback

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'buffer'):
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

_CARLA_ROOT = os.environ.get("CARLA_ROOT", r"C:\Self_Improvement\FA_VnV\CARLA")
_CARLA_PATHS = [
    os.path.join(_CARLA_ROOT, "PythonAPI"),
    os.path.join(_CARLA_ROOT, "PythonAPI", "carla"),
]
# Tìm thêm .egg file (CARLA 0.9.x)
import glob as _glob
for _egg in _glob.glob(os.path.join(_CARLA_ROOT, "PythonAPI", "carla", "dist", "carla-*.egg")):
    _CARLA_PATHS.append(_egg)
for _egg in _glob.glob(os.path.join(_CARLA_ROOT, "PythonAPI", "carla-*.egg")):
    _CARLA_PATHS.append(_egg)
for p in _CARLA_PATHS:
    if os.path.exists(p) and p not in sys.path:
        sys.path.insert(0, p)

import carla
import pygame
import numpy as np

# ── Layout ────────────────────────────────────────────────────────
TOTAL_W  = 1280
TOTAL_H  = 720
PANEL_W  = 320
FPS      = 30

# ── Camera params ─────────────────────────────────────────────────
CAM_DIST_SCALE = 1.85
CAM_H_SCALE    = 1.75
CAM_PITCH      = 6.0

# ── UDP ───────────────────────────────────────────────────────────
UDP_HOST = '127.0.0.1'
UDP_PORT = 61200

# ── Màu ───────────────────────────────────────────────────────────
BG     = (13,  17,  23)
TEXT   = (230, 237, 243)
SUBTLE = (139, 148, 158)
LINE   = (48,  54,  61)
OK     = (81,  207, 102)
WARN   = (255, 212,  59)
RISK   = (255, 107, 107)
ACTIVE = (77,  171, 247)

# ─────────────────────────────────────────────────────────────────
# ACC State
# ─────────────────────────────────────────────────────────────────
class ACCState:

    def __init__(self):

        self.data = {
            "thr":0.0,
            "brk":0.0,

            "acc":0,
            "lka":0,
            "lcc":0,
            "aeb":0,

            "acc_avl":0,
            "lka_avl":0,
            "lcc_avl":0,
            "aeb_avl":0,

            "mode":0,
            "spd":0,
            "set_spd":0,
            "raw_set_spd":0,
            "gap":0,
            "raw_gap":0,

            "ttc":999.0,
            "lane_err":0.0,
            "gap_err":0.0,
            "spd_err":0.0,

            "drv_ovr":0,
            "safe_ovr":0,

            "arb":0,

            "lead":0
        }

        self._lock = threading.Lock()

    def update(self,d):

        with self._lock:
            self.data.update(d)

    def snap(self):

        with self._lock:
            return dict(self.data)

acc_state = ACCState()

def udp_rx_thread():

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    try:
        sock.bind((UDP_HOST, UDP_PORT))
    except Exception as e:
        print(f"[HUD] UDP bind failed: {e}")
        return

    sock.settimeout(0.5)

    print(f"[HUD] UDP {UDP_HOST}:{UDP_PORT}")

    prev_status = None
    rx_count = 0

    while True:

        try:

            data, _ = sock.recvfrom(1024)

            d = json.loads(data.decode())

            acc_state.update(d)

            rx_count += 1

            status = (
                bool(d.get("acc", 0)),
                int(d.get("spd", 0) or 0),
                int(d.get("set_spd", 0) or 0),
                int(d.get("gap", 0) or 0),
                int(d.get("mode", 0) or 0),
                int(d.get("raw_set_spd", 0) or 0),
                int(d.get("raw_gap", 0) or 0),
            )

            if status != prev_status:

                print(
                    f"[HUD] ACC "
                    f"{'ON' if status[0] else 'OFF'} "
                    f"spd={d.get('spd',0)} "
                    f"set={d.get('set_spd',0)} "
                    f"gap={d.get('gap',0)} "
                    f"mode={d.get('mode',0)} "
                    f"raw_set={d.get('raw_set_spd',0)} "
                    f"raw_gap={d.get('raw_gap',0)} "
                    f"rx={rx_count}"
                )

                prev_status = status

        except socket.timeout:
            continue

        except Exception as ex:
            print(f"[HUD] UDP error: {ex}")

            if rx_count % 50 == 0:
                print(json.dumps(d, indent=2))

# ─────────────────────────────────────────────────────────────────
# CameraView
# ─────────────────────────────────────────────────────────────────
class CameraView:
    def __init__(self):
        self.sensor      = None
        self.parent_id   = None
        self.world_id    = None
        self.image_queue = queue.Queue(maxsize=1)
        self.surface     = None

    def ensure_attached(self, world, ego):
        if not ego or not ego.is_alive:
            self.destroy()
            return
        
        if (self.sensor and self.parent_id == ego.id
                and self.world_id == id(world) and self.sensor.is_alive):
            return

        if self.sensor is not None:
            try:
                self.sensor.stop()
                self.sensor.destroy()
            except Exception:
                pass
            self.sensor = None
        
        bp = world.get_blueprint_library().find('sensor.camera.rgb')
        bp.set_attribute('image_size_x', str(TOTAL_W))
        bp.set_attribute('image_size_y', str(TOTAL_H))
        bp.set_attribute('fov', '90')
        bp.set_attribute('gamma', '2.2')

        bound_x = 0.5 + ego.bounding_box.extent.x
        bound_z = 0.5 + ego.bounding_box.extent.z
        tf = carla.Transform(
            carla.Location(
                x=-CAM_DIST_SCALE * bound_x,
                y=0.0,
                z=CAM_H_SCALE * bound_z,
            ),
            carla.Rotation(pitch=CAM_PITCH))
        try:
            self.sensor = world.spawn_actor(
                bp, tf, attach_to=ego,
                attachment_type=carla.AttachmentType.SpringArm)
        except RuntimeError:
            self.sensor = None
            return

        self.parent_id = ego.id
        self.world_id  = id(world)
        wr = weakref.ref(self)
        self.sensor.listen(lambda img: CameraView._parse_image(wr, img))
        print(f"[HUD] Camera attached ev={ego.id} world={world.id}")

    def destroy(self):
        if self.sensor is not None:
            try:
                self.sensor.stop()
            except Exception:
                pass
            try:
                self.sensor.destroy()
            except Exception:
                pass
        self.sensor = self.parent_id = self.world_id = None
        while not self.image_queue.empty():
            try:
                self.image_queue.get_nowait()
            except queue.Empty:
                break

    def render(self, display):
        try:
            self.surface = self.image_queue.get_nowait()
        except queue.Empty:
            pass

        if self.surface:
            display.blit(self.surface, (0, 0))
        else:
            display.fill(BG)
            f = pygame.font.SysFont('segoeui', 22)
            t = f.render('Waiting for ego camera...', True, SUBTLE)
            display.blit(t, t.get_rect(center=display.get_rect().center))

    @staticmethod
    def _parse_image(weak_self, image):
        self = weak_self()
        if not self:
            return
        array = np.frombuffer(image.raw_data, dtype=np.uint8)
        array = np.reshape(array, (image.height, image.width, 4))
        array = array[:, :, :3][:, :, ::-1]
        surface = pygame.surfarray.make_surface(array.swapaxes(0, 1))
        if self.image_queue.full():
            try:
                self.image_queue.get_nowait()
            except queue.Empty:
                pass
        self.image_queue.put(surface)

# ─────────────────────────────────────────────────────────────────
ACC_MODE = {
    0:"OFF",
    1:"ACC",
    2:"ACC",
    3:"ACC"
}

ARB = {
    0:"NONE",
    1:"ACC",
    2:"LKA",
    3:"LCC",
    4:"AEB",
    5:"DRV_BRK",
    6:"DRV_STR"
}
# Panel
# ─────────────────────────────────────────────────────────────────
class Panel:
    def __init__(self):
        self.surf   = pygame.Surface((PANEL_W, TOTAL_H), pygame.SRCALPHA)
        self.fn     = pygame.font.SysFont('consolas', 13)
        self.fn_b   = pygame.font.SysFont('consolas', 13, bold=True)
        self.fn_val = pygame.font.SysFont('consolas', 14)
        self.fn_sm  = pygame.font.SysFont('consolas', 12)

    def render(self, display, world_data, acc):
    
        self.surf.fill((0, 0, 0, 110))
    
        y = 5

        # ── AEB ALERT banner — hiển thị nổi bật khi AEB active ───────────────
        if bool(acc.get('aeb', 0)):
            # Banner đỏ toàn chiều rộng panel
            pygame.draw.rect(self.surf, RISK, (0, y, PANEL_W, 28))
            aeb_txt = self.fn_b.render('⚠ AEB  ACTIVE', True, (255, 255, 255))
            self.surf.blit(aeb_txt, aeb_txt.get_rect(center=(PANEL_W // 2, y + 14)))
            y += 32
        
        # =====================================================
        # SYSTEM
        # =====================================================
    
        y = self._pair(y, 'Server:', f"{world_data['srv_fps']:>6.0f} FPS")
        y = self._pair(y, 'Client:', f"{world_data['cli_fps']:>6.0f} FPS")
    
        y += 8
    
        y = self._pair(y, 'Map:', world_data['map'])
        y = self._pair(y, 'Sim:', self._clock(world_data['sim_t']))
    
        y += 12
    
        # =====================================================
        # ADAS ACTIVE
        # =====================================================
    
        y = self._line(y, 'ADAS ACTIVE', bold=True)
    
        for sig in ['acc', 'lka', 'lcc', 'aeb']:
    
            active = bool(acc.get(sig, 0))
    
            col = OK if active else SUBTLE
    
            y = self._pair(
                y,
                sig.upper(),
                'ACTIVE' if active else 'OFF',
                val_color=col
            )
    
        y += 8
    
        # =====================================================
        # AVAILABILITY
        # =====================================================
    
        y = self._line(y, 'AVAILABLE', bold=True)
    
        for sig in ['acc', 'lka', 'lcc', 'aeb']:
    
            av = bool(acc.get(f'{sig}_avl', 0))
    
            col = OK if av else RISK
    
            y = self._pair(
                y,
                sig.upper(),
                'YES' if av else 'NO',
                val_color=col
            )
    
        y += 8
    
        # =====================================================
        # ACC INFO
        # =====================================================
    
        y = self._line(y, 'ACC INFO', bold=True)
    
        y = self._pair(
            y,
            'Mode',
            'ACC' if bool(acc.get('acc', 0)) else 'OFF'
        )
    
        y = self._pair(
            y,
            'SetSpeed',
            f"{acc.get('set_spd', acc.get('spd',0))} km/h"
        )

        gap_level = int(acc.get('gap', 0) or 0)
        gap_map = {1: '1 (3 m)', 2: '2 (5 m)', 3: '3 (7 m)', 4: '4 (10 m)'}
        y = self._pair(
            y,
            'GAP',
            gap_map.get(gap_level, '--')
        )
    
        lead = bool(acc.get('lead', 0))
    
        y = self._pair(
            y,
            'Lead',
            'YES' if lead else 'NO',
            val_color=ACTIVE if lead else SUBTLE
        )
    
        y += 8
    
        # =====================================================
        # VEHICLE
        # =====================================================
    
        y = self._line(y, 'VEHICLE', bold=True)
    
        y = self._pair(
            y,
            'EV Speed',
            f"{world_data['ev_spd']:5.1f} km/h"
        )
    
        y = self._pair(
            y,
            'TV Speed',
            f"{world_data['tv_spd']:5.1f} km/h"
        )
    
        dist = world_data['dist']
    
        dist_color = (
            OK if dist > 15
            else WARN if dist > 8
            else RISK
        )
    
        y = self._pair(
            y,
            'Distance',
            f"{dist:5.1f} m",
            val_color=dist_color
        )
    
        y += 8
    
        # =====================================================
        # DEBUG
        # =====================================================
    
        y = self._line(y, 'DEBUG', bold=True)
    
        ttc = float(acc.get('ttc', 999))
    
        if ttc >= 999:
            ttc_str = '--'
            ttc_color = SUBTLE
        else:
            ttc_str = f"{ttc:.2f} s"
    
            ttc_color = (
                OK if ttc > 3
                else WARN if ttc > 1.5
                else RISK
            )
    
        y = self._pair(
            y,
            'TTC',
            ttc_str,
            val_color=ttc_color
        )
    
        y = self._pair(
            y,
            'LaneErr',
            f"{acc.get('lane_err',0):.2f} m"
        )
    
        y = self._pair(
            y,
            'GapErr',
            f"{acc.get('gap_err',0):.2f} m"
        )
    
        y = self._pair(
            y,
            'SpeedErr',
            f"{acc.get('spd_err',0):.2f}"
        )
    
        y += 8
    
        # =====================================================
        # CONTROL
        # =====================================================
    
        y = self._line(y, 'CONTROL', bold=True)
    
        y = self._bar(
            y,
            'Throttle',
            float(acc.get('thr', 0)),
            OK
        )
    
        y = self._bar(
            y,
            'Brake',
            float(acc.get('brk', 0)),
            RISK
        )
    
        y += 8
    
        # =====================================================
        # ARBITRATION
        # =====================================================
    
        arb_map = {
            0: 'NONE',
            1: 'ACC',
            2: 'LKA',
            3: 'LCC',
            4: 'AEB',
            5: 'DRV_BRK',
            6: 'DRV_STR'
        }
    
        y = self._line(y, 'ARBITRATION', bold=True)
    
        y = self._pair(
            y,
            'Source',
            arb_map.get(acc.get('arb',0), str(acc.get('arb',0)))
        )
    
        y = self._pair(
            y,
            'DrvOvr',
            'YES' if acc.get('drv_ovr',0) else 'NO',
            val_color=WARN if acc.get('drv_ovr',0) else TEXT
        )
    
        y = self._pair(
            y,
            'SafeOvr',
            'YES' if acc.get('safe_ovr',0) else 'NO',
            val_color=RISK if acc.get('safe_ovr',0) else TEXT
        )
    
        y += 8
    
        # =====================================================
        # LANE INFO
        # =====================================================
    
        ev_l = world_data['ev_lane']
        tv_l = world_data['tv_lane']
    
        y = self._line(
            y,
            f"EV R{ev_l['road']} L{ev_l['lane']} s={ev_l['s']:.0f}m",
            color=SUBTLE,
            font=self.fn_sm
        )
    
        y = self._line(
            y,
            f"TV R{tv_l['road']} L{tv_l['lane']} s={tv_l['s']:.0f}m",
            color=SUBTLE,
            font=self.fn_sm
        )
    
        self._line(
            TOTAL_H - 20,
            'PA3:ACC PC13/PA0:SPD PB1/PA6:GAP',
            color=(70, 75, 82),
            font=self.fn_sm
        )
    
        display.blit(self.surf, (0, 0))

    def _line(self, y, text, color=TEXT, bold=False, font=None):
        f = font or (self.fn_b if bold else self.fn)
        self.surf.blit(f.render(str(text), True, color), (6, y))
        return y + 16

    def _pair(self, y, label, value, val_color=TEXT):
        self.surf.blit(self.fn.render(label, True, SUBTLE), (6, y))
        vs = self.fn_val.render(value, True, val_color)
        self.surf.blit(vs, (PANEL_W - vs.get_width() - 6, y))
        return y + 16

    def _bar(self, y, label, value, color):
        self.surf.blit(self.fn.render(label, True, SUBTLE), (6, y))
        bx, bw, bh = 86, PANEL_W - 94, 8
        pygame.draw.rect(self.surf, (18, 22, 28), (bx, y+4, bw, bh), border_radius=3)
        fw = int(bw * max(0.0, min(1.0, value)))
        if fw > 0:
            pygame.draw.rect(self.surf, color, (bx, y+4, fw, bh), border_radius=3)
        pct = self.fn.render(f"{value*100:.0f}%", True, TEXT)
        self.surf.blit(pct, (PANEL_W - pct.get_width() - 6, y))
        return y + 18

    @staticmethod
    def _clock(s):
        s = max(0, int(s))
        m, s = divmod(s, 60)
        h, m = divmod(m, 60)
        return f"{h:02d}:{m:02d}:{s:02d}"

# ─────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────
def _find(world, role):
    for v in world.get_actors().filter('vehicle.*'):
        if v.attributes.get('role_name') == role:
            return v
    return None

def _spd(v):
    try:
        vel = v.get_velocity()
        return 3.6 * math.sqrt(vel.x**2 + vel.y**2 + vel.z**2)
    except Exception:
        return 0.0

def _dist(ev, tv, ev_half, tv_half):
    try:
        fwd = ev.get_transform().get_forward_vector()
        rel = tv.get_location() - ev.get_location()
        d   = rel.x*fwd.x + rel.y*fwd.y + rel.z*fwd.z
        d  -= ev_half + tv_half
        return max(d, 0.0)
    except Exception:
        return 0.0

def _lane(world_map, v):
    try:
        wp = world_map.get_waypoint(v.get_location(), project_to_road=True)
        return {'road': wp.road_id, 'lane': wp.lane_id, 's': round(wp.s, 1)}
    except Exception:
        return {'road': '--', 'lane': '--', 's': 0}

_NO_LANE = {'road': '--', 'lane': '--', 's': 0}

# ─────────────────────────────────────────────────────────────────
# Main — ROBUST: bắt mọi exception, không exit
# ─────────────────────────────────────────────────────────────────
def main():
    threading.Thread(target=udp_rx_thread, daemon=True).start()

    print('[HUD] Connecting to CARLA...')
    client = carla.Client('localhost', 2000)
    client.set_timeout(60.0)

    pygame.init()
    pygame.font.init()
    display = pygame.display.set_mode(
        (TOTAL_W, TOTAL_H), pygame.HWSURFACE | pygame.DOUBLEBUF)
    pygame.display.set_caption('ACC Mini-HIL  |  STM32F103 + CAN')
    clock = pygame.time.Clock()

    camera = CameraView()
    panel  = Panel()

    world      = None
    world_map  = None
    map_name   = '--'
    ev         = None
    tv         = None
    ev_half    = 0.0
    tv_half    = 0.0
    prev_snap  = None
    srv_fps    = 0.0
    sim_t      = 0.0
    ev_lane_c  = _NO_LANE
    tv_lane_c  = _NO_LANE
    t_actor    = 0.0
    t_lane     = 0.0
    _loop_count = 0
    _last_log_time = time.time()

    print('[HUD] Running — ESC to quit')

    running = True
    try:
        while running:
            _loop_count += 1
            
            # Log mỗi 10 giây để biết HUD còn sống
            if time.time() - _last_log_time > 10:
                _last_log_time = time.time()
                print(f'[HUD] Alive (loop #{_loop_count}, world={world.id if world else "None"})', 
                      flush=True)
            
            try:
                # ── Event handling ────────────────────────────────
                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        running = False
                    elif event.type == pygame.KEYUP and event.key == pygame.K_ESCAPE:
                        running = False

                # ── CARLA world ──────────────────────────────────
                try:
                    new_world = client.get_world()
                except Exception as e:
                    print(f'[HUD] CARLA unavailable: {e}', flush=True)
                    display.fill(BG)
                    f = pygame.font.SysFont('segoeui', 22)
                    t = f.render('Waiting for CARLA...', True, SUBTLE)
                    display.blit(t, t.get_rect(center=display.get_rect().center))
                    pygame.display.flip()
                    clock.tick(FPS)
                    time.sleep(0.5)
                    continue

                # ── World change ─────────────────────────────────
                if world is None or world.id != new_world.id:
                    world = new_world
                    try:
                        world_map = world.get_map()
                        map_name = world_map.name.split('/')[-1]
                    except Exception:
                        world_map = None
                        map_name = '--'
                    ev_half = tv_half = 0.0
                    prev_snap = None
                    sim_t = 0.0
                    srv_fps = 0.0
                    ev_lane_c = tv_lane_c = _NO_LANE
                    t_actor = 0.0
                    t_lane = 0.0
                    print(f'[HUD] World changed to {map_name} (id={world.id})', flush=True)

                now = time.monotonic()

                # ── Server FPS + sim time ─────────────────────────
                try:
                    snap_t = world.get_snapshot().timestamp.elapsed_seconds
                    if prev_snap is not None and (snap_t - prev_snap) > 0:
                        srv_fps = 1.0 / (snap_t - prev_snap)
                    prev_snap = snap_t
                    sim_t = snap_t
                except Exception:
                    pass

                # ── Actor refresh mỗi 0.5s ───────────────────────
                if now - t_actor > 0.5:
                    t_actor = now
                    try:
                        new_ev = _find(world, 'ev')
                        new_tv = _find(world, 'tv')
                        if new_ev and new_ev != ev:
                            ev = new_ev
                            ev_half = ev.bounding_box.extent.x
                        elif new_ev is None:
                            ev = None; ev_half = 0.0
                        if new_tv and new_tv != tv:
                            tv = new_tv
                            tv_half = tv.bounding_box.extent.x
                        elif new_tv is None:
                            tv = None; tv_half = 0.0
                    except Exception as e:
                        print(f'[HUD] Actor refresh error: {e}', flush=True)

                try:
                    ev_ok = ev is not None and ev.is_alive
                except Exception:
                    ev = None; ev_ok = False
                try:
                    tv_ok = tv is not None and tv.is_alive
                except Exception:
                    tv = None; tv_ok = False

                # ── Camera ────────────────────────────────────────
                try:
                    camera.ensure_attached(world, ev if ev_ok else None)
                except Exception as _ce:
                    print(f"[HUD] Camera error: {_ce}", flush=True)

                # ── Physics ───────────────────────────────────────
                ev_spd = _spd(ev) if ev_ok else 0.0
                tv_spd = dist = 0.0
                ttc = 999.0
                if ev_ok and tv_ok:
                    try:
                        tv_spd = _spd(tv)
                        dist = _dist(ev, tv, ev_half, tv_half)
                        rel_mps = (ev_spd - tv_spd) / 3.6
                        ttc = dist / rel_mps if rel_mps > 0.1 else 999.0
                    except Exception:
                        pass

                # ── Lane mỗi 1s ───────────────────────────────────
                if world_map and now - t_lane > 1.0:
                    t_lane = now
                    try:
                        if ev_ok: ev_lane_c = _lane(world_map, ev)
                        if tv_ok: tv_lane_c = _lane(world_map, tv)
                    except Exception:
                        pass

                # ── Draw ──────────────────────────────────────────
                display.fill(BG)
                camera.render(display)
                panel.render(display,
                    world_data=dict(
                        srv_fps=srv_fps, cli_fps=clock.get_fps(),
                        map=map_name,
                        sim_t=sim_t,
                        ev_spd=ev_spd, tv_spd=tv_spd,
                        dist=dist, ttc=ttc,
                        ev_lane=ev_lane_c, tv_lane=tv_lane_c),
                    acc=acc_state.snap())
                pygame.display.flip()
                clock.tick(FPS)

            except Exception as e:
                # ⚠️ CRITICAL: Log exception chi tiết
                print(f"[HUD] FATAL EXCEPTION in loop: {type(e).__name__}: {e}", flush=True)
                traceback.print_exc()
                print(f"[HUD] Exiting due to exception", flush=True)
                # ⚠️ KHÔNG continue — để process exit để watchdog biết
                raise

    except KeyboardInterrupt:
        print('[HUD] User quit (ESC)', flush=True)
    except Exception as e:
        print(f'[HUD] FATAL: {type(e).__name__}: {e}', flush=True)
        traceback.print_exc()
    finally:
        print('[HUD] Shutting down (finally)', flush=True)
        camera.destroy()
        pygame.quit()
        print('[HUD] Shutdown complete', flush=True)

if __name__ == '__main__':
    main()
