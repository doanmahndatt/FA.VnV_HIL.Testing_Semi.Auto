# -*- coding: utf-8 -*-
"""
test_runner_ws.py -- ACC HIL WebSocket Test Runner
Python 3.12 / Windows 11 compatible
"""

import asyncio, json, os, sys, io, time, subprocess, platform, threading
import xml.etree.ElementTree as ET
from pathlib import Path

# UTF-8 fix Windows
if "pytest" not in sys.modules and hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(
        sys.stdout.buffer, encoding="utf-8", errors="replace", line_buffering=True)
if "pytest" not in sys.modules and hasattr(sys.stderr, "buffer"):
    sys.stderr = io.TextIOWrapper(
        sys.stderr.buffer, encoding="utf-8", errors="replace", line_buffering=True)

# Auto-install websockets (no --break-system-packages)
try:
    import websockets
except ImportError:
    print("[WS] Installing websockets...")
    ret = os.system(f'"{sys.executable}" -m pip install websockets -q')
    if ret != 0:
        print("[WS] Run manually: pip install websockets"); sys.exit(1)
    import websockets

# â”€â”€ Config â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
WS_HOST    = "localhost"
WS_PORT    = 9765
SCRIPT_DIR = Path(__file__).parent

CARLA_ROOT = os.environ.get("CARLA_ROOT",
    r"C:\Self_Improvement\FA_VnV\CARLA")
SCENARIO_RUNNER = os.environ.get("SCENARIO_RUNNER",
    r"C:\Self_Improvement\FA_VnV\ACC_HIL_Semi_Auto_260617\scenario_runner")
SPAWN_WAIT_S = 25   # Town03 cáº§n ~20-25s Ä‘á»ƒ load

# â”€â”€ Tim thu muc xosc â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
def _find_xosc_dir():
    for d in [
        SCRIPT_DIR / "hil_v2_scenarios",
        SCRIPT_DIR / "scenarios",
        SCRIPT_DIR,
        SCRIPT_DIR.parent / "hil_v2_scenarios",
        SCRIPT_DIR.parent / "scenarios",
    ]:
        xoscs = list(d.glob("acc_scs_*.xosc")) if d.exists() else []
        if xoscs:
            print(f"[WS] XOSC dir: {d} ({len(xoscs)} files)")
            return d
    print(f"[WS] WARNING: no xosc found, using {SCRIPT_DIR}")
    return SCRIPT_DIR

XOSC_DIR = _find_xosc_dir()

# Optional modules
try:
    from signal_injector import make_injector
    HAS_INJECTOR = True
except ImportError:
    HAS_INJECTOR = False

try:
    from regression import compare as reg_compare, save_baseline as reg_save
    HAS_REG = True
except ImportError:
    HAS_REG = False

try:
    from pdf_export import build_verdicts_pdf
    HAS_PDF = True
except ImportError:
    HAS_PDF = False

# â”€â”€ Helpers â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
def make_env():
    env = os.environ.copy()

    root = Path(CARLA_ROOT)
    api_root = root / "PythonAPI"

    carla_paths = []

    # 1. ThÆ° má»¥c carla/ (chá»©a __init__.py hoáº·c carla.pyd)
    for candidate in [
        api_root / "carla",
        api_root / "carla" / "dist",
        api_root,
    ]:
        if candidate.exists():
            carla_paths.append(str(candidate))

    # 2. .egg file â€” CARLA 0.9.x thÆ°á»ng distribute qua egg
    dist_dir = api_root / "carla" / "dist"
    if dist_dir.exists():
        eggs = sorted(dist_dir.glob("carla-*.egg"))
        for egg in eggs:
            carla_paths.append(str(egg))
    # Fallback: tÃ¬m egg á»Ÿ PythonAPI/
    if api_root.exists():
        for egg in sorted(api_root.glob("carla-*.egg")):
            carla_paths.append(str(egg))

    # 3. Scenario runner path (cáº§n cho import cÃ¡c module SR)
    sr = Path(SCENARIO_RUNNER)
    if sr.exists():
        carla_paths.append(str(sr))

    existing = [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]
    env["PYTHONPATH"] = os.pathsep.join(carla_paths + existing)
    env["PYTHONUTF8"] = "1"

    # Validate vÃ  warn rÃµ rÃ ng
    if not api_root.exists():
        print(f"[ENV] WARNING: CARLA PythonAPI not found at {api_root}", flush=True)
        print(f"[ENV]   â†’ Actual CARLA_ROOT structure:", flush=True)
        try:
            for item in root.iterdir():
                print(f"[ENV]     {item.name}/", flush=True)
        except Exception:
            pass
        print(f"[ENV]   â†’ Set env: $env:CARLA_ROOT = '<correct path>'", flush=True)
    else:
        has_carla = any("carla" in p for p in carla_paths)
        if not has_carla:
            print(f"[ENV] WARNING: No carla module (.egg or carla/) found under {api_root}", flush=True)
        else:
            print(f"[ENV] PYTHONPATH carla entries:", flush=True)
            for p in carla_paths:
                exists_mark = "OK" if Path(p).exists() else "MISSING"
                print(f"[ENV]   [{exists_mark}] {p}", flush=True)

    return env

def kill_proc(proc):
    if proc is None: return
    try:
        if proc.poll() is None:
            proc.terminate(); proc.wait(timeout=4)
    except Exception:
        try: proc.kill()
        except Exception: pass

def kill_stragglers():
    targets = ["scenario_runner.py", "carla_can_bridge.py"]
    if platform.system() == "Windows":
        for kw in targets:
            os.system(f'wmic process where "CommandLine like \'%{kw}%\'" delete >nul 2>&1')
    else:
        for kw in targets:
            os.system(f"pkill -f '{kw}' 2>/dev/null || true")
    time.sleep(2)


def xosc_declares_ego_vehicle(xosc_path: Path) -> bool:
    try:
        root = ET.parse(str(xosc_path)).getroot()
    except Exception as exc:
        print(f"[RUNNER] WARNING: cannot parse {xosc_path}: {exc}", flush=True)
        return False

    for prop in root.iter():
        if not prop.tag.endswith("Property"):
            continue
        if prop.get("name", "") == "type" and prop.get("value", "") == "ego_vehicle":
            return True
    return False


def xosc_declares_scenario_object(xosc_path: Path, object_name: str) -> bool:
    try:
        root = ET.parse(str(xosc_path)).getroot()
    except Exception as exc:
        print(f"[RUNNER] WARNING: cannot parse {xosc_path}: {exc}", flush=True)
        return False

    for node in root.iter():
        if node.tag.endswith("ScenarioObject") and node.get("name", "") == object_name:
            return True
    return False


def build_scenario_runner_cmd(xosc_path: Path):
    cmd = [
        sys.executable,
        str(Path(SCENARIO_RUNNER) / "scenario_runner.py"),
        "--openscenario",
        str(xosc_path),
        "--timeout",
        "120",
    ]
    if os.environ.get("SR_WAIT_FOR_EGO", "0").strip().lower() in {"1", "true", "yes", "on"}:
        cmd.insert(-2, "--waitForEgo")
    return cmd


async def hud_watchdog(hud_py: Path, env: dict, log_dir: Path):
    """
    Giá»¯ HUD sá»‘ng xuyÃªn suá»‘t batch â€” spawn HUD vá»›i environment máº·c Ä‘á»‹nh.
    âš ï¸ CRITICAL: KHÃ”NG truyá»n env Ä‘Ã£ sá»­a PYTHONPATH â€” nÃ³ lÃ m HUD crash.
    """
    proc = None
    _run = 0
    _started = False
    try:
        while True:
            # Chá»‰ spawn HUD láº§n Ä‘áº§u tiÃªn
            if not _started:
                log_dir.mkdir(parents=True, exist_ok=True)
                _run += 1
                
                # âš ï¸ CRITICAL: Sá»­ dá»¥ng environment máº·c Ä‘á»‹nh (os.environ.copy())
                # KHÃ”NG dÃ¹ng env Ä‘Ã£ sá»­a PYTHONPATH tá»« make_env()
                hud_env = os.environ.copy()
                hud_env["PYTHONUTF8"] = "1"
                # â†‘ Chá»‰ set PYTHONUTF8, KHÃ”NG sá»­a PYTHONPATH
                
                log_file = log_dir / "hud.log"
                log_handle = open(str(log_file), "w+", encoding="utf-8", buffering=1)
                
                # Spawn HUD trong process riÃªng biá»‡t (detached)
                if platform.system() == "Windows":
                    proc = subprocess.Popen(
                        [sys.executable, str(hud_py)],
                        env=hud_env,  # â† DÃ¹ng hud_env, KHÃ”NG dÃ¹ng env
                        stdout=log_handle,
                        stderr=subprocess.STDOUT,
                        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW,
                    )
                else:
                    proc = subprocess.Popen(
                        [sys.executable, str(hud_py)],
                        env=hud_env,  # â† DÃ¹ng hud_env, KHÃ”NG dÃ¹ng env
                        stdout=log_handle,
                        stderr=subprocess.STDOUT,
                        preexec_fn=os.setsid,
                    )
                
                _started = True
                print(f"[HUD] Started PID={proc.pid} (detached, run #{_run}, log={log_file})", flush=True)
            
            # Kiá»ƒm tra process sá»‘ng, nhÆ°ng KHÃ”NG restart
            if proc and proc.poll() is not None:
                exit_code = proc.returncode
                print(f"[HUD] WARNING: Process exited with code {exit_code} â€” "
                      f"NOT restarting (batch continues)", flush=True)
                proc = None
            
            await asyncio.sleep(1.0)
    except asyncio.CancelledError:
        if proc and proc.poll() is None:
            # Kill HUD khi batch káº¿t thÃºc
            if platform.system() == "Windows":
                # os.killpg khÃ´ng tá»“n táº¡i trÃªn Windows â€” dÃ¹ng kill_proc
                kill_proc(proc)
            else:
                try:
                    os.killpg(os.getpgid(proc.pid), 9)
                except Exception:
                    kill_proc(proc)
            print("[HUD] Closed", flush=True)
def setup_can():
    if platform.system() != "Linux": return
    os.system("sudo ip link set can0 down 2>/dev/null || true")
    os.system("sudo ip link set can0 up type can bitrate 500000 restart-ms 100 2>/dev/null")

WIN_NO_WIN = subprocess.CREATE_NO_WINDOW if platform.system() == "Windows" else 0

# â”€â”€ Run one case â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
async def run_case(case_id, send_fn, stop_event):
    xosc_path = XOSC_DIR / f"{case_id}.xosc"
    if not xosc_path.exists():
        await send_fn({"type":"log",
            "msg": f"[SKIP] {case_id}.xosc not found in {XOSC_DIR}",
            "level": "warn"})
        return ("ERROR", 0)

    case_log = SCRIPT_DIR / "logs" / case_id
    case_log.mkdir(parents=True, exist_ok=True)
    for log_name in ("scenario.log", "bridge.log"):
        try:
            (case_log / log_name).write_text("", encoding="utf-8")
        except Exception:
            pass
    print(f"[RUNNER] Log dir: {case_log}", flush=True)
    env = make_env()
    procs = {}
    inj_obj = None
    t0 = time.time()
    status = "FAIL"
    dur = 0.0

    print(f"[RUNNER] Starting case: {case_id}", flush=True)
    kill_stragglers()
    try:
        # Step 0: reload CARLA before ScenarioRunner owns actor spawning.
        try:
            import carla as _carla
            _c = _carla.Client('127.0.0.1', 2000)
            _c.set_timeout(30.0)
            print("[RUNNER] Reloading Town03...", flush=True)
            _c.load_world('Town03')
            _t0r = time.time()
            while time.time() - _t0r < 20.0:
                try:
                    if _c.get_world().get_map().name:
                        break
                except Exception:
                    pass
                time.sleep(0.5)
            await asyncio.sleep(3.0)
            print("[RUNNER] World reloaded OK", flush=True)
            await send_fn({"type":"log", "msg":"  [0/4] World reloaded", "level":"info"})
        except Exception as _we:
            print(f"[RUNNER] World reload warn: {_we}", flush=True)

        # Step 1: choose the canonical bridge, but do not start it before the scenario.
        # Versioned bridge files were legacy experiments and can reintroduce EV self-spawn.
        _env_bridge_raw = os.environ.get("BRIDGE_PY", "").strip()
        _env_bridge = Path(_env_bridge_raw) if _env_bridge_raw else None
        _bridge_candidates = [SCRIPT_DIR / "carla_can_bridge.py", SCRIPT_DIR.parent / "carla_can_bridge.py"]
        if _env_bridge and _env_bridge.exists():
            _bridge_candidates.append(_env_bridge)
        bridge_py = next((p for p in _bridge_candidates if p.exists() and p.is_file()), None)
        if bridge_py:
            print(f"[RUNNER] Using bridge: {bridge_py}", flush=True)
        else:
            print(f"[RUNNER] Bridge search: {[str(p) for p in _bridge_candidates]}", flush=True)

        if not bridge_py:
            _searched = [str(p) for p in _bridge_candidates]
            await send_fn({"type":"log",
                "msg": f"  [FAIL] carla_can_bridge.py not found. Searched: {_searched}. "
                       f"Set env BRIDGE_PY=<full path> only if the root bridge is unavailable.",
                "level":"fail"})
            return ("FAIL", int(time.time() - t0))

        # Step 2: ScenarioRunner loads the XOSC and spawns EV/TV together.
        await send_fn({"type":"log",
            "msg": f"  [1/4] ScenarioRunner: {xosc_path.name}", "level":"info"})
        sr_cmd = build_scenario_runner_cmd(xosc_path)
        if "--waitForEgo" in sr_cmd:
            print("[RUNNER] SR_WAIT_FOR_EGO enabled; using --waitForEgo", flush=True)
        else:
            print("[RUNNER] ScenarioRunner will spawn XOSC actors directly", flush=True)
        procs["scenario"] = subprocess.Popen(
            sr_cmd,
            env=env,
            stdout=open(case_log / "scenario.log", "w", encoding="utf-8"),
            stderr=subprocess.STDOUT,
            creationflags=WIN_NO_WIN,
        )
        await send_fn({"type":"log",
            "msg": f"       SR PID={procs['scenario'].pid}", "level":"info"})

        expected_roles = {"ev"}
        if xosc_declares_scenario_object(xosc_path, "tv"):
            expected_roles.add("tv")

        # Step 3: start bridge immediately. The bridge attaches to XOSC actors
        # as soon as ScenarioRunner creates them, without runner-side EV-first
        # or TV-late sequencing.
        await send_fn({"type":"log",
            "msg": f"  [3/4] Bridge attach: {bridge_py}", "level":"info"})
        try:
            _bridge_log_fh = open(case_log / "bridge.log", "w", encoding="utf-8")
            bridge_env = env.copy()
            bridge_env["EXPECT_TV"] = "1" if "tv" in expected_roles else "0"
            procs["bridge"] = subprocess.Popen(
                [sys.executable, str(bridge_py)],
                env=bridge_env,
                stdout=_bridge_log_fh,
                stderr=subprocess.STDOUT,
                creationflags=WIN_NO_WIN,
            )
            await asyncio.sleep(1.0)
            if procs["bridge"].poll() is not None:
                _bridge_log_fh.flush()
                _tail = ""
                try:
                    with open(case_log / "bridge.log", encoding="utf-8", errors="replace") as _f:
                        _lines = _f.readlines()
                        _tail = " | ".join(l.strip() for l in _lines[-8:] if l.strip())
                except Exception:
                    pass
                await send_fn({"type":"log",
                    "msg": f"  [FAIL] Bridge exited immediately (rc={procs['bridge'].returncode}) "
                           f"{_tail or 'check bridge.log'}",
                    "level":"fail"})
                return ("FAIL", int(time.time() - t0))
            await send_fn({"type":"log",
                "msg": f"       Bridge PID={procs['bridge'].pid}", "level":"info"})
        except Exception as _be:
            await send_fn({"type":"log",
                "msg": f"  [FAIL] Bridge start error: {_be}", "level":"fail"})
            return ("FAIL", int(time.time() - t0))

        # Step 4: Signal injector (optional).
        if HAS_INJECTOR:
            case_meta = None
            suite_path = SCRIPT_DIR / "test_suite.json"
            if suite_path.exists():
                try:
                    with open(suite_path, encoding="utf-8") as f:
                        suite = json.load(f)
                    case_meta = next((c for c in suite if c["id"] == case_id), None)
                except Exception:
                    pass
            if case_meta:
                def _inject():
                    nonlocal inj_obj
                    try:
                        inj_obj = make_injector(log_fn=lambda m: print(m))
                        inj_obj.run_sequence(case_meta)
                    except Exception as e:
                        print(f"[INJECT] {e}")
                threading.Thread(target=_inject, daemon=True).start()
                await send_fn({"type":"log",
                    "msg": "  [4/4] Signal injector: ACC ON auto", "level":"info"})

        _t_sr = time.time()
        _SR_TIMEOUT = 180
        while True:
            if stop_event.is_set():
                raise asyncio.CancelledError()
            if procs["scenario"].poll() is not None:
                break
            if time.time() - _t_sr > _SR_TIMEOUT:
                print(f"[RUNNER] SR timeout {_SR_TIMEOUT}s - killing", flush=True)
                await send_fn({"type":"log",
                    "msg": f"  [TIMEOUT] SR >{_SR_TIMEOUT}s killed", "level":"warn"})
                kill_proc(procs["scenario"])
                break
            await asyncio.sleep(0.5)

        dur = round(time.time() - t0, 1)
        _sr_rc = procs["scenario"].poll() if "scenario" in procs else -1
        status = "PASS" if _sr_rc == 0 else "FAIL"

    except asyncio.CancelledError:
        status = "ERROR"
        dur = round(time.time() - t0, 1)

    finally:
        if inj_obj:
            try:
                inj_obj.stop()
            except Exception:
                pass
        for p in procs.values():
            kill_proc(p)

    verdict = None
    try:
        sys.path.insert(0, str(SCRIPT_DIR))
        from signal_logger import parse_signals_auto as parse_signals
        from kpi_engine import evaluate_full
        frames = parse_signals(str(case_log / "bridge.log"))
        verdict = evaluate_full(frames, case_name=case_id, case_dir=str(case_log))
        if frames:
            status = verdict.status
    except Exception as e:
        print(f"[KPI] {e}")

    if verdict:
        return (status, dur, verdict)
    return (status, dur)


# â”€â”€ WebSocket handler â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
connected_clients = set()
_stop_event   = None

async def handler(websocket):
    global _stop_event
    connected_clients.add(websocket)
    print(f"\n[WS] CONNECTED  clients={len(connected_clients)}", flush=True)

    async def send(msg):
        try:
            await websocket.send(json.dumps(msg, ensure_ascii=False))
        except Exception:
            pass

    await send({"type":"log", "msg":"test_runner_ws ready", "level":"pass"})

    try:
        async for raw in websocket:
            try:
                cmd = json.loads(raw)
            except Exception:
                continue

            action = cmd.get("action", "")

            if action == "start":
                print(f"[WS] START received: {len(cmd.get('cases',[]))} cases", flush=True)
                cases_to_run = cmd.get("cases", [])
                runs_n       = max(1, int(cmd.get("runs", 1)))
                _stop_event  = asyncio.Event()

                if platform.system() == "Linux":
                    setup_can()

                await send({"type":"log",
                    "msg": f"Batch: {len(cases_to_run)} cases x {runs_n} run(s)",
                    "level":"info"})

                # â”€â”€ HUD watchdog: giá»¯ HUD sá»‘ng xuyÃªn batch â”€â”€â”€â”€â”€â”€â”€
                env      = make_env()
                _hud_py  = SCRIPT_DIR / "hud.py"
                _hud_log = SCRIPT_DIR / "logs"
                _hud_task = None
                if _hud_py.exists():
                    _hud_task = asyncio.create_task(
                        hud_watchdog(_hud_py, env, _hud_log))
                    await send({"type":"log",
                        "msg": "[HUD] Watchdog started - restarts automatically if crashed",
                        "level":"info"})

                done = total = pass_n = fail_n = 0
                total = len(cases_to_run) * runs_n

                try:
                    for run_i in range(1, runs_n + 1):
                        for case_id in cases_to_run:
                            if _stop_event.is_set():
                                await send({"type":"log","msg":"Stopped","level":"warn"})
                                break

                            await send({"type":"progress",
                                "pct": round(done/total*100) if total else 0,
                                "case_id": case_id})
                            await send({"type":"log",
                                "msg": f"[{case_id}] run {run_i}/{runs_n}",
                                "level":"info"})

                            try:
                                result = await run_case(case_id, send, _stop_event)
                            except asyncio.CancelledError:
                                result = ("ERROR", 0)
                                _stop_event.set()
                            except Exception as _exc:
                                print(f"[RUNNER] EXCEPTION in run_case({case_id}): {_exc}",
                                      flush=True)
                                import traceback; traceback.print_exc()
                                result = ("ERROR", 0)

                            if len(result) == 3:
                                status, dur, verdict = result
                                kpis     = {k.name: k.passed for k in verdict.kpis}
                                kpi_fail = [k.name for k in verdict.kpis if not k.passed]
                            else:
                                status, dur = result
                                kpis, kpi_fail = {}, []

                            if status == "PASS": pass_n += 1
                            else:                fail_n += 1
                            done += 1

                            print(f"[RUNNER] {case_id}: {status} ({dur}s) "
                                  f"kpi_fail={kpi_fail}", flush=True)
                            await send({"type":"result",
                                "case_id": case_id, "status": status,
                                "kpis": kpis, "kpi_fail": kpi_fail,
                                "duration": str(dur)})

                        if _stop_event.is_set(): break

                finally:
                    # â”€â”€ Stop HUD watchdog (kills HUD) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
                    if _hud_task is not None:
                        _hud_task.cancel()
                        try:
                            await _hud_task
                        except Exception:   # báº¯t CÃ€ lá»-i watchdog, ká»ƒ cáº£ CancelledError
                            pass

                    # â”€â”€ Terminal completion â€” guaranteed output â”€â”€â”€â”€
                    _bar = "=" * 54
                    _msg = (f"\n[WS] {_bar}\n"
                            f"[WS]  Batch DONE - PASS={pass_n}  FAIL={fail_n}  TOTAL={done}\n"
                            f"[WS]  Report  : {SCRIPT_DIR/'report'/'index.html'}\n"
                            f"[WS] {_bar}\n\n")
                    # Thá»­ os.write (bypass buffer), sau Ä‘Ã³ fallback stderr
                    _wrote = False
                    try:
                        os.write(1, _msg.encode("utf-8", errors="replace"))
                        _wrote = True
                    except Exception:
                        pass
                    if not _wrote:
                        try:
                            sys.stderr.write(_msg)
                            sys.stderr.flush()
                        except Exception:
                            pass
                # Generate the report after the batch. Keep the WebSocket server alive.
                try:
                    from report_gen import run as gen_report
                    gen_report(str(SCRIPT_DIR/"logs"), str(SCRIPT_DIR/"report"))
                    await send({"type":"log",
                        "msg": f"Report -> {SCRIPT_DIR/'report'/'index.html'}",
                        "level":"pass"})
                except Exception as e:
                    await send({"type":"log","msg":f"Report: {e}","level":"warn"})

                # Regression
                _vpath = str(SCRIPT_DIR/"report"/"verdicts.json")
                _bpath = str(SCRIPT_DIR/"regression_baseline.json")
                if HAS_REG and os.path.exists(_vpath) and os.path.exists(_bpath):
                    try:
                        reg = reg_compare(_vpath, _bpath)
                        with open(str(SCRIPT_DIR/"report"/"regression.json"),"w") as f:
                            json.dump(reg, f, indent=2)
                        await send({"type":"regression","data":reg})
                        s = reg.get("summary",{})
                        await send({"type":"log",
                            "msg": f"Regression: +{s.get('improved',0)} -{s.get('regressed',0)}",
                            "level": "fail" if s.get("regressed",0)>0 else "pass"})
                    except Exception as e:
                        await send({"type":"log","msg":f"Regression: {e}","level":"warn"})

                await send({"type":"done"})
                await send({"type":"log",
                    "msg": f"Done - PASS={pass_n}  FAIL={fail_n}",
                    "level": "pass" if fail_n == 0 else "fail"})

            elif action == "stop":
                if _stop_event: _stop_event.set()
                await send({"type":"log","msg":"Stop requested","level":"warn"})

            elif action == "export_pdf":
                _vpath = str(SCRIPT_DIR/"report"/"verdicts.json")
                _rpath = str(SCRIPT_DIR/"report"/"regression.json")
                _ppath = str(SCRIPT_DIR/"report"/"acc_hil_report.pdf")
                if HAS_PDF and os.path.exists(_vpath):
                    ok = build_verdicts_pdf(_vpath, _ppath,
                             _rpath if os.path.exists(_rpath) else None)
                    await send({"type":"log",
                        "msg": f"PDF -> {_ppath}" if ok else "PDF failed: pip install reportlab",
                        "level": "pass" if ok else "warn"})
                else:
                    await send({"type":"log",
                        "msg":"No verdicts.json or reportlab missing","level":"warn"})

            elif action == "save_baseline":
                _vpath = str(SCRIPT_DIR/"report"/"verdicts.json")
                _bpath = str(SCRIPT_DIR/"regression_baseline.json")
                if HAS_REG and os.path.exists(_vpath):
                    reg_save(_vpath, _bpath)
                    await send({"type":"log","msg":f"Baseline -> {_bpath}","level":"pass"})
                else:
                    await send({"type":"log","msg":"No verdicts.json","level":"warn"})

    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        connected_clients.discard(websocket)
        print(f"[WS] DISCONNECTED  clients={len(connected_clients)}\n", flush=True)


# â”€â”€ Main â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
async def main():
    print(f"[WS] ACC HIL Test Runner  --  Python {sys.version.split()[0]}")
    print(f"[WS] ws://{WS_HOST}:{WS_PORT}")
    print(f"[WS] XOSC     : {XOSC_DIR}")
    print(f"[WS] CARLA    : {CARLA_ROOT}")
    print(f"[WS] SR       : {SCENARIO_RUNNER}")

    # Validate paths â€” abort sá»›m náº¿u sai, trÃ¡nh 25s timeout per case
    _path_ok = True
    api_dir = Path(CARLA_ROOT) / "PythonAPI"
    if not api_dir.exists():
        print(f"[WS] ERROR: CARLA PythonAPI not found: {api_dir}")
        print(f"[WS]   Fix: $env:CARLA_ROOT = '<path containing PythonAPI/>'")
        print(f"[WS]   Current CARLA_ROOT = {CARLA_ROOT}")
        # List thÆ° má»¥c thá»±c táº¿ Ä‘á»ƒ dá»… debug
        try:
            items = [x.name for x in Path(CARLA_ROOT).iterdir()]
            print(f"[WS]   Contents of {CARLA_ROOT}: {items}")
        except Exception:
            print(f"[WS]   (Cannot list {CARLA_ROOT})")
        _path_ok = False
    else:
        # Kiá»ƒm tra cÃ³ carla module khÃ´ng (.egg hoáº·c carla/)
        eggs = list((api_dir / "carla" / "dist").glob("carla-*.egg")) +                list(api_dir.glob("carla-*.egg"))
        carla_subdir = api_dir / "carla"
        if not eggs and not carla_subdir.exists():
            print(f"[WS] ERROR: No carla module found under {api_dir}")
            print(f"[WS]   Expected: PythonAPI/carla/ or PythonAPI/carla/dist/carla-*.egg")
            _path_ok = False
        else:
            found = [str(e) for e in eggs] + ([str(carla_subdir)] if carla_subdir.exists() else [])
            print(f"[WS] CARLA module: {found[0]}")

    if not (Path(SCENARIO_RUNNER) / "scenario_runner.py").exists():
        print(f"[WS] ERROR: scenario_runner.py not found: {SCENARIO_RUNNER}")
        print(f"[WS]   Fix: $env:SCENARIO_RUNNER = '<path containing scenario_runner.py>'")
        _path_ok = False

    if not _path_ok:
        print("[WS] WARNING: Path issues detected - server will still start.")
        print("[WS] Tests will FAIL until paths are corrected.")
        print("[WS] Quick fix (PowerShell) - set correct paths then restart:")
        print(f"[WS]   $env:CARLA_ROOT      = '<folder containing PythonAPI\\>'")
        print(f"[WS]   $env:SCENARIO_RUNNER = '<folder containing scenario_runner.py>'")
        print(f"[WS]   py test_runner_ws.py")
        print(r"[WS] Hint: run  Get-ChildItem C:\ -Recurse -Filter CarlaUE4.exe  to find CARLA root")

    print("[WS] Open acc_hil_launcher.html in browser  |  Ctrl+C to stop")

    # Thu port khac neu 9765 bi chiem
    port = WS_PORT
    for attempt in range(3):
        try:
            async with websockets.serve(handler, WS_HOST, port):
                print(f"[WS] Server started on port {port}")
                await asyncio.Future()
            break
        except OSError as e:
            if e.errno == 10048 or e.errno == 98:  # port in use
                port += 1
                print(f"[WS] Port {port-1} in use, trying {port}...")
                if attempt == 2:
                    print(f"[WS] ERROR: Cannot bind port. Run: netstat -ano | findstr :{WS_PORT}")
                    print(f"[WS] Then: taskkill /PID <pid> /F")
                    raise
            else:
                raise

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n[WS] Stopped")


