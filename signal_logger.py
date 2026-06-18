#!/usr/bin/env python3
"""
signal_logger.py — ACC HIL Signal Logger
Parse bridge.log → signals.csv với đầy đủ time-series per frame.

Columns:
    t, ego_spd, tv_spd, dist, throttle, brake,
    has_lead, set_speed, gap_level, acc_enabled, safe_dist, latency_ms

Dùng độc lập:
    python3 signal_logger.py logs/case_001/bridge.log

Hoặc import:
    from signal_logger import parse_signals
    df = parse_signals("logs/case_001/bridge.log")
"""

import re
import csv
import os
import sys
from dataclasses import dataclass, fields, asdict
from typing import List, Optional

# ── Data model mỗi frame ─────────────────────────────────────────
@dataclass
class Frame:
    t:           float = 0.0   # simulation time (s)
    ego_spd:     float = 0.0   # km/h
    tv_spd:      float = 0.0   # km/h
    dist:        float = 999.0 # bumper-to-bumper (m)
    throttle:    float = 0.0   # 0-1
    brake:       float = 0.0   # 0-1
    has_lead:    int   = 0     # 0/1
    set_speed:   float = 20.0  # km/h
    gap_level:   int   = 2     # 1-4
    acc_enabled: int   = 0     # 0/1
    safe_dist:   float = 0.0   # m
    latency_ms:  int   = 0     # ms

# ── Regex patterns ────────────────────────────────────────────────
# [TRACE] t=12.5s ego=14.2kmh tv=10.8kmh dist=5.30m safe=7.3m has_lead=1 → thr=0.25 brk=0.00
TRACE_RE = re.compile(
    r'\[TRACE\]\s+t=([0-9.]+)s\s+'
    r'ego=([0-9.]+)kmh\s+'
    r'tv=([0-9.]+)kmh\s+'
    r'dist=([0-9.]+)m\s+'
    r'safe=([0-9.]+)m\s+'
    r'has_lead=([01])\s+.*?'
    r'thr=([0-9.]+)\s+brk=([0-9.]+)'
)

# [RX←ECU] acc=1 set_spd=20 gap=2 thr=0.748 brk=0.000
ECU_RE = re.compile(
    r'\[RX←ECU\].*?acc=([01]).*?set_spd=([0-9]+).*?gap=([0-9]+)'
    r'.*?thr=([0-9.]+).*?brk=([0-9.]+)'
)

# [KPI] latency=45ms  (hoặc [KPI 0x201] total=45ms)
KPI_RE = re.compile(r'(?:latency|total)=([0-9]+)ms')

# ── Parser ────────────────────────────────────────────────────────
def parse_signals(log_path: str) -> List[Frame]:
    """Parse bridge.log → list of Frame (one per TRACE line)."""
    frames: List[Frame] = []

    # State carried between lines
    cur_acc     = 0
    cur_set_spd = 20.0
    cur_gap     = 2
    cur_lat     = 0

    with open(log_path, "r", errors="ignore") as f:
        for line in f:
            # Cập nhật ECU state khi đọc được RX←ECU
            m = ECU_RE.search(line)
            if m:
                cur_acc     = int(m.group(1))
                cur_set_spd = float(m.group(2))
                cur_gap     = int(m.group(3))
                continue

            # Cập nhật latency
            m = KPI_RE.search(line)
            if m:
                cur_lat = int(m.group(1))
                continue

            # TRACE line = 1 frame (bridge mới và cũ đều có format này)
            m = TRACE_RE.search(line)
            if m:
                frames.append(Frame(
                    t          = float(m.group(1)),
                    ego_spd    = float(m.group(2)),
                    tv_spd     = float(m.group(3)),
                    dist       = float(m.group(4)),
                    safe_dist  = float(m.group(5)),
                    has_lead   = int(m.group(6)),
                    throttle   = float(m.group(7)),
                    brake      = float(m.group(8)),
                    acc_enabled= cur_acc,
                    set_speed  = cur_set_spd,
                    gap_level  = cur_gap,
                    latency_ms = cur_lat,
                ))

    return frames


# ── Regex cho bridge mới (backup nếu [TRACE] không có) ───────────
# [TX] ego=14.2kph tv=1 dist=24.7m lane_valid=1 offset=0.02m
TX_RE = re.compile(
    r'\[TX\]\s+ego=([0-9.]+)kph\s+tv=([01])\s+dist=([0-9.]+)m'
)
# [RX 0x300] ACC=1 thr=60% brk=0% target=60kph
RX300_RE = re.compile(
    r'\[RX 0x300\].*?ACC=([01]).*?thr=([0-9]+)%.*?brk=([0-9]+)%.*?target=([0-9]+)kph'
)
RX400_RE = re.compile(
    r'\[RX<-DUT 0x400(?:\s+raw=[0-9A-Fa-f ]+)?\]\s+'
    r'ACC=([01]).*?target=([0-9]+)kph\s+set=([0-9]+)kph\s+'
    r'(?:raw_set=[0-9]+kph\s+)?gap=([0-9]+)\s+'
    r'(?:raw_gap=[0-9]+\s+)?.*?'
    r'thr=([0-9]+)%\s+brk=([0-9]+)%'
)
TX_DUT_RE = re.compile(
    r'\[TX->DUT\]\s+ego=([0-9.]+)kph\s+tv_present=([01])\s+'
    r'dist=([0-9.]+)m\s+rel=([-0-9.]+)kph'
)

def parse_signals_v2(log_path: str) -> List[Frame]:
    """Parse bridge log mới (không có [TRACE]) → list Frame từ [TX] lines."""
    frames: List[Frame] = []
    cur_acc   = 0
    cur_spd   = 0
    cur_set   = 0
    cur_gap   = 0
    cur_thr   = 0.0
    cur_brk   = 0.0
    t_idx     = 0

    with open(log_path, "r", errors="ignore") as f:
        for line in f:
            m = RX400_RE.search(line)
            if m:
                cur_acc = int(m.group(1))
                cur_spd = int(m.group(2))
                cur_set = int(m.group(3))
                cur_gap = int(m.group(4))
                cur_thr = int(m.group(5)) / 100.0
                cur_brk = int(m.group(6)) / 100.0
                continue

            m = RX300_RE.search(line)
            if m:
                cur_acc = int(m.group(1))
                cur_spd = int(m.group(4))
                continue

            m = TX_DUT_RE.search(line)
            if m:
                t_idx += 1
                ego   = float(m.group(1))
                has_l = int(m.group(2))
                dist  = float(m.group(3))
                rel   = float(m.group(4))
                safe  = max(8.0, ego / 3.6 * 2.2)
                frames.append(Frame(
                    t          = float(t_idx),
                    ego_spd    = ego,
                    tv_spd     = max(0.0, ego + rel),
                    dist       = dist,
                    safe_dist  = safe,
                    has_lead   = has_l,
                    throttle   = cur_thr,
                    brake      = cur_brk,
                    acc_enabled= cur_acc,
                    set_speed  = float(cur_set if cur_set else cur_spd),
                    gap_level  = cur_gap,
                    latency_ms = 0,
                ))
                continue

            m = TX_RE.search(line)
            if m:
                t_idx += 1
                ego   = float(m.group(1))
                has_l = int(m.group(2))
                dist  = float(m.group(3))
                safe  = max(8.0, ego / 3.6 * 2.2)
                frames.append(Frame(
                    t          = t_idx * 0.1,   # 50Hz → ~0.02s, log mỗi 50 frames = 1s
                    ego_spd    = ego,
                    tv_spd     = 0.0,
                    dist       = dist,
                    safe_dist  = safe,
                    has_lead   = has_l,
                    throttle   = 0.0,
                    brake      = 0.0,
                    acc_enabled= cur_acc,
                    set_speed  = float(cur_set if cur_set else cur_spd),
                    gap_level  = cur_gap if cur_gap else 2,
                    latency_ms = 0,
                ))
    return frames


def parse_signals_auto(log_path: str) -> List[Frame]:
    """Auto-detect format: thử TRACE trước, fallback TX."""
    frames = parse_signals(log_path)
    if not frames:
        frames = parse_signals_v2(log_path)
    return frames

def save_csv(frames: List[Frame], out_path: str):
    """Ghi list Frame ra CSV."""
    if not frames:
        return
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    col_names = [f.name for f in fields(Frame)]
    with open(out_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=col_names)
        w.writeheader()
        for fr in frames:
            w.writerow(asdict(fr))

def load_csv(csv_path: str) -> List[Frame]:
    """Load CSV → list of Frame."""
    frames = []
    with open(csv_path, newline="") as f:
        for row in csv.DictReader(f):
            frames.append(Frame(
                t          = float(row["t"]),
                ego_spd    = float(row["ego_spd"]),
                tv_spd     = float(row["tv_spd"]),
                dist       = float(row["dist"]),
                throttle   = float(row["throttle"]),
                brake      = float(row["brake"]),
                has_lead   = int(row["has_lead"]),
                set_speed  = float(row["set_speed"]),
                gap_level  = int(row["gap_level"]),
                acc_enabled= int(row["acc_enabled"]),
                safe_dist  = float(row["safe_dist"]),
                latency_ms = int(row["latency_ms"]),
            ))
    return frames

# ── CLI ───────────────────────────────────────────────────────────
if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 signal_logger.py <bridge.log> [out.csv]")
        sys.exit(1)
    log  = sys.argv[1]
    out  = sys.argv[2] if len(sys.argv) > 2 else log.replace(".log", "_signals.csv")
    frms = parse_signals(log)
    save_csv(frms, out)
    print(f"[LOGGER] {len(frms)} frames → {out}")
