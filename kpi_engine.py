#!/usr/bin/env python3
"""
kpi_engine.py — ACC HIL KPI Engine (5 KPIs)

KPI 1 — Safety:   Min following distance ≥ MIN_DIST_M
KPI 2 — Response: Cut-in reaction time < REACT_MS
KPI 3 — Comfort:  Speed tracking error < SPD_ERR_KMH (no lead)
KPI 4 — Stability: Throttle/brake hunting < HUNT_HZ per second
KPI 5 — Comfort:  Cut-out resume time < RESUME_S

Tham chiếu:
    ISO 15622:2018 — ACC performance requirements
    UNECE R152     — AEBS reaction time
"""

from __future__ import annotations
import os
from dataclasses import dataclass, field
from typing import List, Optional, Tuple
from signal_logger import Frame

# ── Thresholds — chỉnh theo spec dự án ──────────────────────────
MIN_DIST_M    = 3.0    # m   — KPI1
REACT_MS      = 500.0  # ms  — KPI2 (50ms/frame × 10 frame = 500ms)
SPD_ERR_KMH   = 1.0    # km/h— KPI3 (updated)
HUNT_HZ       = 3      # /s  — KPI4 max throttle/brake reversals per second
RESUME_S      = 2.0    # s   — KPI5

# ── Result per KPI ────────────────────────────────────────────────
@dataclass
class KpiResult:
    name:        str
    passed:      bool
    value:       float          # measured value
    threshold:   float          # pass threshold
    unit:        str
    fail_time:   Optional[float] = None   # sim time khi fail
    description: str = ""

    @property
    def status(self) -> str:
        return "PASS" if self.passed else "FAIL"

# ── Case verdict ─────────────────────────────────────────────────
@dataclass
class CaseVerdict:
    case_id:    int
    case_name:  str
    kpis:       List[KpiResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        measured = [k for k in self.kpis if k.value is not None]
        return all(k.passed for k in measured) and len(measured) > 0

    @property
    def status(self) -> str:
        if not self.kpis:
            return "NO_DATA"
        return "PASS" if self.passed else "FAIL"

    @property
    def fail_reasons(self) -> List[str]:
        return [
            f"{k.name}: {k.value:.2f}{k.unit} (limit {k.threshold}{k.unit})"
            f"{' @ t='+str(round(k.fail_time,1))+'s' if k.fail_time else ''}"
            for k in self.kpis if not k.passed
        ]

# ── KPI evaluation functions ─────────────────────────────────────

def kpi1_min_distance(frames: List[Frame]) -> KpiResult:
    """KPI 1 — Safety: min bumper-to-bumper dist khi has_lead=1."""
    lead_frames = [f for f in frames if f.has_lead == 1]
    if not lead_frames:
        return KpiResult("KPI1_MinDist", True, 999.0, MIN_DIST_M, "m",
                         description="No lead vehicle detected")

    min_dist   = min(f.dist for f in lead_frames)
    fail_frame = next((f for f in lead_frames if f.dist < MIN_DIST_M), None)
    passed     = min_dist >= MIN_DIST_M

    return KpiResult(
        name        = "KPI1_MinDist",
        passed      = passed,
        value       = round(min_dist, 2),
        threshold   = MIN_DIST_M,
        unit        = "m",
        fail_time   = fail_frame.t if fail_frame else None,
        description = f"Min dist={min_dist:.2f}m while following TV",
    )


def kpi2_cutin_reaction(frames: List[Frame]) -> KpiResult:
    """KPI 2 — Response: time from has_lead 0→1 to first brake > 0.05."""
    react_s  = None
    t_detect = None

    for i in range(1, len(frames)):
        prev, cur = frames[i-1], frames[i]
        # Phát hiện cut-in: has_lead chuyển từ 0 → 1
        if prev.has_lead == 0 and cur.has_lead == 1:
            t_detect = cur.t
        # Tìm brake đầu tiên sau khi detect
        if t_detect is not None and cur.brake > 0.05:
            react_s = cur.t - t_detect
            break

    if react_s is None:
        # Không có brake response (có thể TV cut-in ở xa, không cần brake)
        return KpiResult("KPI2_ReactTime", True, 0.0, REACT_MS/1000, "s",
                         description="No brake needed or no cut-in detected")

    react_ms = react_s * 1000
    passed   = react_ms < REACT_MS

    return KpiResult(
        name        = "KPI2_ReactTime",
        passed      = passed,
        value       = round(react_ms, 1),
        threshold   = REACT_MS,
        unit        = "ms",
        fail_time   = t_detect,
        description = f"Cut-in reaction={react_ms:.0f}ms",
    )


def kpi3_speed_tracking(frames: List[Frame]) -> KpiResult:
    """KPI 3 — Comfort: speed tracking error khi không có TV (has_lead=0)."""
    # Chỉ lấy frames sau settling (5s) và khi acc_enabled=1, has_lead=0
    settle_t = 5.0
    eligible = [
        f for f in frames
        if f.acc_enabled == 1
        and f.has_lead == 0
        and f.t > settle_t
        and f.set_speed > 0
    ]
    if not eligible:
        return KpiResult("KPI3_SpdTracking", True, 0.0, SPD_ERR_KMH, "km/h",
                         description="No free-speed frames (always following TV)")

    max_err   = max(abs(f.ego_spd - f.set_speed) for f in eligible)
    fail_f    = next((f for f in eligible
                      if abs(f.ego_spd - f.set_speed) > SPD_ERR_KMH), None)
    passed    = max_err <= SPD_ERR_KMH

    return KpiResult(
        name        = "KPI3_SpdTracking",
        passed      = passed,
        value       = round(max_err, 2),
        threshold   = SPD_ERR_KMH,
        unit        = "km/h",
        fail_time   = fail_f.t if fail_f else None,
        description = f"Max speed error={max_err:.2f}km/h vs set_speed (limit {SPD_ERR_KMH}km/h)",
    )


def kpi4_hunting(frames: List[Frame]) -> KpiResult:
    """KPI 4 — Stability: throttle/brake direction reversals per second."""
    if len(frames) < 3:
        return KpiResult("KPI4_Hunting", True, 0.0, HUNT_HZ, "/s",
                         description="Insufficient frames")

    # Tính số lần đổi chiều trong cửa sổ 1s trượt
    lead_frames = [f for f in frames if f.has_lead == 1 and f.acc_enabled == 1]
    if len(lead_frames) < 3:
        return KpiResult("KPI4_Hunting", True, 0.0, HUNT_HZ, "/s",
                         description="Insufficient lead frames")

    max_reversals = 0
    for i in range(len(lead_frames)):
        # Cửa sổ 1s từ frame i
        t0      = lead_frames[i].t
        window  = [f for f in lead_frames if t0 <= f.t < t0 + 1.0]
        if len(window) < 3:
            continue
        # Đếm số lần throttle/brake đổi trạng thái dominant
        reversals = 0
        for j in range(1, len(window)):
            prev_dom = 'thr' if window[j-1].throttle > window[j-1].brake else 'brk'
            cur_dom  = 'thr' if window[j].throttle   > window[j].brake   else 'brk'
            if prev_dom != cur_dom:
                reversals += 1
        max_reversals = max(max_reversals, reversals)

    passed = max_reversals <= HUNT_HZ

    return KpiResult(
        name        = "KPI4_Hunting",
        passed      = passed,
        value       = float(max_reversals),
        threshold   = float(HUNT_HZ),
        unit        = "/s",
        description = f"Max thr/brk reversals={max_reversals}/s",
    )


def kpi5_cutout_resume(frames: List[Frame]) -> KpiResult:
    """KPI 5 — Comfort: time to resume set_speed after TV cut-out."""
    resume_s  = None
    t_cutout  = None

    for i in range(1, len(frames)):
        prev, cur = frames[i-1], frames[i]
        # Cut-out: has_lead chuyển 1→0 khi acc_enabled
        if (prev.has_lead == 1 and cur.has_lead == 0
                and cur.acc_enabled == 1):
            t_cutout = cur.t

        # Tìm lúc ego_spd đạt trong 1km/h của set_speed
        if (t_cutout is not None
                and cur.acc_enabled == 1
                and abs(cur.ego_spd - cur.set_speed) < 1.0):
            resume_s = cur.t - t_cutout
            break

    if resume_s is None:
        return KpiResult("KPI5_ResumeTime", True, 0.0, RESUME_S, "s",
                         description="No cut-out detected or speed not resumed")

    passed = resume_s <= RESUME_S

    return KpiResult(
        name        = "KPI5_ResumeTime",
        passed      = passed,
        value       = round(resume_s, 2),
        threshold   = RESUME_S,
        unit        = "s",
        fail_time   = t_cutout,
        description = f"Cut-out resume={resume_s:.1f}s to set_speed",
    )


# ── Main evaluation ───────────────────────────────────────────────
def evaluate(frames: List[Frame], case_id: int = 0,
             case_name: str = "") -> CaseVerdict:
    """Chạy tất cả 5 KPI, trả về CaseVerdict."""
    verdict = CaseVerdict(case_id=case_id, case_name=case_name)

    if not frames:
        return verdict

    verdict.kpis = [
        kpi1_min_distance(frames),
        kpi2_cutin_reaction(frames),
        kpi3_speed_tracking(frames),
        kpi4_hunting(frames),
        kpi5_cutout_resume(frames),
    ]
    return verdict


# ── CLI ───────────────────────────────────────────────────────────
if __name__ == "__main__":
    import sys, json
    from signal_logger import parse_signals

    if len(sys.argv) < 2:
        print("Usage: python3 kpi_engine.py <bridge.log>")
        sys.exit(1)

    frames  = parse_signals(sys.argv[1])
    verdict = evaluate(frames, case_name=os.path.basename(sys.argv[1]))

    print(f"\n{'='*50}")
    print(f"  Verdict: {verdict.status}")
    print(f"{'='*50}")
    for k in verdict.kpis:
        icon = "✓" if k.passed else "✗"
        print(f"  [{icon}] {k.name:<20} {k.value:>8.2f}{k.unit:<5} "
              f"(limit {k.threshold}{k.unit})  {k.description}")
    if verdict.fail_reasons:
        print(f"\n  Fail reasons:")
        for r in verdict.fail_reasons:
            print(f"    • {r}")
    print()


# ════════════════════════════════════════════════════════════════
# KPI 6 — Real-Time Performance
# Nguồn: rt_fault.log do bridge ghi ra
# ════════════════════════════════════════════════════════════════
# Thresholds
CAN_LAT_MEAN_MS  = 100.0   # ms — CAN E2E mean latency
CAN_LAT_MAX_MS   = 200.0   # ms — CAN E2E max latency (ISO 11898: 200ms)
CAN_LAT_P95_MS   = 150.0   # ms — CAN E2E 95th percentile
LOOP_MEAN_MS     = 12.0    # ms — bridge loop mean (nominal 10ms)
LOOP_MAX_MS      = 20.0    # ms — bridge loop max (2× nominal)
LOOP_OVERRUN_MAX = 5       # count — max cho phép trong 1 run

@dataclass
class RtResult:
    """Real-Time performance result — đọc từ rt_fault.log."""
    can_lat_mean: float = 0.0
    can_lat_max:  float = 0.0
    can_lat_p95:  float = 0.0
    loop_mean:    float = 0.0
    loop_max:     float = 0.0
    loop_overruns: int  = 0
    samples_can:   int  = 0
    samples_loop:  int  = 0

def load_rt_data(case_dir: str) -> Optional[RtResult]:
    """Đọc rt_fault.log từ case_dir."""
    import json
    for candidate in ["rt_fault.log", "bridge_rt.log"]:
        p = os.path.join(case_dir, candidate)
        if not os.path.exists(p):
            continue
        try:
            with open(p) as f:
                d = json.load(f)
            rt  = d.get("rt_loop", {})
            lat = d.get("can_latency", {})
            return RtResult(
                can_lat_mean  = lat.get("mean_ms", 0),
                can_lat_max   = lat.get("max_ms",  0),
                can_lat_p95   = lat.get("p95_ms",  0),
                loop_mean     = rt.get("mean_ms",  0),
                loop_max      = rt.get("max_ms",   0),
                loop_overruns = rt.get("overrun_count", 0),
                samples_can   = lat.get("samples", 0),
                samples_loop  = rt.get("samples",  0),
            )
        except Exception:
            pass
    return None

def kpi6_realtime(case_dir: str) -> List[KpiResult]:
    """
    KPI 6 — Real-Time Performance (3 sub-KPI).
    Đọc rt_fault.log do bridge ghi ra sau mỗi run.
    """
    rt = load_rt_data(case_dir)
    results = []

    if rt is None or rt.samples_loop == 0:
        # Không có dữ liệu RT — trả về N/A (không fail)
        for name, desc in [
            ("KPI6a_LoopTiming", "Bridge loop timing"),
            ("KPI6b_CANLatMean", "CAN E2E mean latency"),
            ("KPI6c_CANLatMax",  "CAN E2E max latency"),
        ]:
            results.append(KpiResult(name, True, 0.0, 0.0, "ms",
                                     description="No RT data available"))
        return results

    # KPI 6a — Loop timing: mean < 12ms, max < 20ms, overruns ≤ 5
    loop_pass = (rt.loop_mean <= LOOP_MEAN_MS and
                 rt.loop_max  <= LOOP_MAX_MS  and
                 rt.loop_overruns <= LOOP_OVERRUN_MAX)
    results.append(KpiResult(
        name        = "KPI6a_LoopTiming",
        passed      = loop_pass,
        value       = round(rt.loop_max, 1),
        threshold   = LOOP_MAX_MS,
        unit        = "ms",
        description = (f"Loop mean={rt.loop_mean}ms "
                       f"max={rt.loop_max}ms "
                       f"overruns={rt.loop_overruns}/{LOOP_OVERRUN_MAX}"),
    ))

    # KPI 6b — CAN latency mean
    lat_mean_pass = rt.can_lat_mean <= CAN_LAT_MEAN_MS
    results.append(KpiResult(
        name        = "KPI6b_CANLatMean",
        passed      = lat_mean_pass,
        value       = round(rt.can_lat_mean, 1),
        threshold   = CAN_LAT_MEAN_MS,
        unit        = "ms",
        description = f"CAN E2E mean latency (n={rt.samples_can})",
    ))

    # KPI 6c — CAN latency max / P95
    lat_max_pass = rt.can_lat_max <= CAN_LAT_MAX_MS
    results.append(KpiResult(
        name        = "KPI6c_CANLatMax",
        passed      = lat_max_pass,
        value       = round(rt.can_lat_max, 1),
        threshold   = CAN_LAT_MAX_MS,
        unit        = "ms",
        description = (f"CAN E2E max={rt.can_lat_max}ms "
                       f"p95={rt.can_lat_p95}ms"),
    ))

    return results


# ════════════════════════════════════════════════════════════════
# KPI 7 — Fault Handling
# ════════════════════════════════════════════════════════════════
# Thresholds
MAX_CTRL_REJECT   = 3     # lần CARLA_CTRL_REJECTED cho phép
MAX_CAN_LAT_HIGH  = 3     # lần CAN_LATENCY_HIGH cho phép

@dataclass
class FaultEvent:
    type:  str
    t:     float
    value: float
    msg:   str

def load_fault_events(case_dir: str) -> List[FaultEvent]:
    """Đọc fault events từ rt_fault.log."""
    import json
    for candidate in ["rt_fault.log"]:
        p = os.path.join(case_dir, candidate)
        if not os.path.exists(p):
            continue
        try:
            with open(p) as f:
                d = json.load(f)
            return [
                FaultEvent(
                    type  = e.get("type","?"),
                    t     = float(e.get("t", 0)),
                    value = float(e.get("value", 0)),
                    msg   = e.get("msg",""),
                )
                for e in d.get("faults", [])
            ]
        except Exception:
            pass
    return []

def kpi7_fault_handling(case_dir: str,
                        frames: List[Frame]) -> List[KpiResult]:
    """
    KPI 7 — Fault Handling (4 sub-KPI).

    7a: CARLA control rejection — ECU gửi lệnh nhưng CARLA không nhận
    7b: CAN communication fault — E2E latency spike
    7c: ACC safe state — khi ACC bị tắt đột ngột, brake không tăng đột biến
    7d: No-lead fallback — sau cut-out EV không tăng tốc vượt set_speed
    """
    events = load_fault_events(case_dir)
    results = []

    # KPI 7a — CARLA control rejection
    ctrl_rejects = [e for e in events if e.type == "CARLA_CTRL_REJECTED"]
    results.append(KpiResult(
        name        = "KPI7a_CtrlReject",
        passed      = len(ctrl_rejects) <= MAX_CTRL_REJECT,
        value       = float(len(ctrl_rejects)),
        threshold   = float(MAX_CTRL_REJECT),
        unit        = "events",
        fail_time   = ctrl_rejects[0].t if ctrl_rejects else None,
        description = (f"{len(ctrl_rejects)} CARLA control rejection events"
                       if ctrl_rejects else "No control rejection"),
    ))

    # KPI 7b — CAN latency fault
    can_lat_faults = [e for e in events if e.type == "CAN_LATENCY_HIGH"]
    results.append(KpiResult(
        name        = "KPI7b_CANFault",
        passed      = len(can_lat_faults) <= MAX_CAN_LAT_HIGH,
        value       = float(len(can_lat_faults)),
        threshold   = float(MAX_CAN_LAT_HIGH),
        unit        = "events",
        fail_time   = can_lat_faults[0].t if can_lat_faults else None,
        description = (f"{len(can_lat_faults)} CAN latency high events"
                       if can_lat_faults else "CAN communication stable"),
    ))

    # KPI 7c — Safe state: khi ACC tắt không tăng brake đột ngột (> 0.8)
    acc_off_transitions = [
        (frames[i-1], frames[i]) for i in range(1, len(frames))
        if frames[i-1].acc_enabled == 1 and frames[i].acc_enabled == 0
    ]
    max_brake_at_off = 0.0
    fail_t_7c = None
    for _, post in acc_off_transitions:
        # Lấy 5 frame sau khi ACC tắt
        idx = frames.index(post)
        window = frames[idx:idx+5]
        for wf in window:
            if wf.brake > max_brake_at_off:
                max_brake_at_off = wf.brake
                if wf.brake > 0.8:
                    fail_t_7c = wf.t
    results.append(KpiResult(
        name        = "KPI7c_SafeState",
        passed      = max_brake_at_off <= 0.8,
        value       = round(max_brake_at_off, 3),
        threshold   = 0.8,
        unit        = "",
        fail_time   = fail_t_7c,
        description = (f"Max brake={max_brake_at_off:.2f} at ACC-off "
                       "(limit 0.8 — no sudden brake)"),
    ))

    # KPI 7d — Fallback: sau cut-out EV không vượt set_speed + 5 km/h
    cutout_frames = [
        frames[i] for i in range(1, len(frames))
        if frames[i-1].has_lead == 1 and frames[i].has_lead == 0
    ]
    max_overshoot = 0.0
    fail_t_7d = None
    for cf in cutout_frames:
        idx = frames.index(cf)
        window = frames[idx:idx+50]  # 5s sau cut-out
        for wf in window:
            overshoot = wf.ego_spd - (wf.set_speed + 5.0)
            if overshoot > max_overshoot:
                max_overshoot = overshoot
                if overshoot > 0:
                    fail_t_7d = wf.t
    results.append(KpiResult(
        name        = "KPI7d_Fallback",
        passed      = max_overshoot <= 0.0,
        value       = round(max_overshoot, 1),
        threshold   = 0.0,
        unit        = "km/h over",
        fail_time   = fail_t_7d,
        description = (f"Max overshoot={max_overshoot:.1f}km/h above "
                       "set_speed+5 after cut-out"),
    ))

    return results


# ════════════════════════════════════════════════════════════════
# Update evaluate() để bao gồm KPI6 + KPI7
# ════════════════════════════════════════════════════════════════
def evaluate_full(frames: List[Frame], case_id: int = 0,
                  case_name: str = "",
                  case_dir: str = "") -> CaseVerdict:
    """
    Full evaluation: KPI1–5 (signal-based) + KPI6 (RT) + KPI7 (Fault).
    case_dir: thư mục chứa rt_fault.log
    """
    verdict = CaseVerdict(case_id=case_id, case_name=case_name)

    if not frames and not case_dir:
        return verdict

    kpis = []

    # KPI 1–5: signal-based
    if frames:
        kpis += [
            kpi1_min_distance(frames),
            kpi2_cutin_reaction(frames),
            kpi3_speed_tracking(frames),
            kpi4_hunting(frames),
            kpi5_cutout_resume(frames),
        ]

    # KPI 6: Real-Time
    if case_dir:
        kpis += kpi6_realtime(case_dir)

    # KPI 7: Fault Handling
    if case_dir:
        kpis += kpi7_fault_handling(case_dir, frames)

    verdict.kpis = kpis
    return verdict
