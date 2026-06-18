#!/usr/bin/env python3
"""
report_gen.py — ACC HIL Professional Report Generator

Output:
    report/
    ├── index.html          — dashboard tổng hợp
    ├── cases/
    │   ├── case_001.html   — chi tiết từng case + signal plot
    │   └── ...
    └── acc_hil_report.xlsx — Excel 3 sheet
"""

import os
import sys
import json
import glob
import re
from datetime import datetime
from typing import List, Dict, Optional
from dataclasses import asdict

from signal_logger import parse_signals_auto as parse_signals, save_csv, Frame
from kpi_engine   import evaluate, evaluate_full, CaseVerdict, KpiResult

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.gridspec as gridspec
    HAS_MPL = True
except ImportError:
    HAS_MPL = False

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.chart import LineChart, Reference

# ── Config ────────────────────────────────────────────────────────
TOTAL_CASES  = 30
PROJECT_NAME = "ACC Mini-HIL"
DUT_VERSION  = "STM32F103 fw-v10e"

# ── Style helpers ─────────────────────────────────────────────────
def _fill(c): return PatternFill("solid", start_color=c, fgColor=c)
def _font(bold=False, color="000000", size=10):
    return Font(name="Arial", bold=bold, color=color, size=size)
def _border():
    s = Side(style="thin", color="BFBFBF")
    return Border(left=s, right=s, top=s, bottom=s)
def _align(h="center"):
    return Alignment(horizontal=h, vertical="center", wrap_text=True)

def _cell(ws, r, c, val, bold=False, bg=None, color="000000",
          align="center", size=10, fmt=None):
    cell = ws.cell(row=r, column=c, value=val)
    cell.font      = _font(bold, color, size)
    cell.alignment = _align(align)
    cell.border    = _border()
    if bg:   cell.fill = _fill(bg)
    if fmt:  cell.number_format = fmt
    return cell

# ── Parse case metadata from filename ────────────────────────────
FNAME_RE = re.compile(r'acc_csc_(\d+)_(\w+)_(day|night)_tv(\w+)_spd(\d+)')

def parse_case_meta(case_dir: str) -> dict:
    meta = {"id": 0, "env": "?", "light": "?",
            "vehicle": "?", "tv_spd": 0, "name": "?"}
    # Try scenario.log
    for logf in ["scenario.log"]:
        p = os.path.join(case_dir, logf)
        if not os.path.exists(p): continue
        with open(p, errors="ignore") as f:
            for line in f:
                m = FNAME_RE.search(line)
                if m:
                    meta.update({"id": int(m.group(1)), "env": m.group(2),
                                 "light": m.group(3), "vehicle": m.group(4),
                                 "tv_spd": int(m.group(5))})
                    meta["name"] = (f"ACC_CSC_{meta['id']:03d}_"
                                    f"{meta['env']}_{meta['light']}_"
                                    f"tv{meta['vehicle']}_spd{meta['tv_spd']}")
                    return meta
    # Fallback: from dir name
    m = re.search(r'case_(\d+)', case_dir)
    if m: meta["id"] = int(m.group(1))
    return meta

# ── Signal plot ───────────────────────────────────────────────────
def plot_signals(frames: List[Frame], verdict: CaseVerdict,
                 out_path: str) -> bool:
    if not HAS_MPL or not frames:
        return False

    t     = [f.t        for f in frames]
    ego   = [f.ego_spd  for f in frames]
    tv    = [f.tv_spd   for f in frames]
    dist  = [f.dist     for f in frames]
    thr   = [f.throttle for f in frames]
    brk   = [f.brake    for f in frames]
    lead  = [f.has_lead for f in frames]

    fig = plt.figure(figsize=(14, 9), facecolor="#1a1a2e")
    fig.suptitle(f"{verdict.case_name}  [{verdict.status}]",
                 color="white", fontsize=13, fontweight="bold", y=0.98)

    gs   = gridspec.GridSpec(3, 1, hspace=0.45,
                              top=0.93, bottom=0.07,
                              left=0.07, right=0.97)
    axes = [fig.add_subplot(gs[i]) for i in range(3)]
    for ax in axes:
        ax.set_facecolor("#0d0d1a")
        ax.tick_params(colors="gray", labelsize=8)
        for spine in ax.spines.values():
            spine.set_color("#333355")
        ax.grid(True, color="#222240", linewidth=0.5)
        ax.set_xlabel("Time (s)", color="gray", fontsize=8)

    # ── Plot 1: Speed ──────────────────────────────────────────────
    ax = axes[0]
    ax.set_title("Vehicle Speed", color="#aaaacc", fontsize=9, pad=4)
    ax.plot(t, ego, color="#00e5ff", linewidth=1.5, label="EV speed (km/h)")
    ax.plot(t, tv,  color="#ff9800", linewidth=1.2, label="TV speed (km/h)",
            linestyle="--")
    # set_speed line
    if frames:
        set_spd = [f.set_speed for f in frames]
        ax.plot(t, set_spd, color="#76ff03", linewidth=0.8,
                linestyle=":", label="Set speed (km/h)")
    ax.legend(fontsize=7, loc="upper right",
              facecolor="#0d0d1a", labelcolor="white", framealpha=0.7)
    ax.set_ylabel("km/h", color="gray", fontsize=8)

    # ── Plot 2: Distance ───────────────────────────────────────────
    ax = axes[1]
    ax.set_title("Following Distance (bumper-to-bumper)", color="#aaaacc",
                 fontsize=9, pad=4)
    # Color: red khi < MIN_DIST, green khi OK
    from kpi_engine import MIN_DIST_M
    dist_color = ["#ff1744" if d < MIN_DIST_M else "#00e676" for d in dist]
    for i in range(len(t)-1):
        ax.plot(t[i:i+2], dist[i:i+2], color=dist_color[i], linewidth=1.5)
    ax.axhline(MIN_DIST_M, color="#ff1744", linestyle="--",
               linewidth=1.0, alpha=0.7, label=f"Min limit ({MIN_DIST_M}m)")
    # Shade has_lead regions
    in_lead = False
    t_start = 0
    for i, f in enumerate(frames):
        if f.has_lead and not in_lead:
            t_start = f.t; in_lead = True
        elif not f.has_lead and in_lead:
            ax.axvspan(t_start, f.t, alpha=0.08, color="#00e5ff")
            in_lead = False
    if in_lead:
        ax.axvspan(t_start, frames[-1].t, alpha=0.08, color="#00e5ff")
    ax.legend(fontsize=7, loc="upper right",
              facecolor="#0d0d1a", labelcolor="white", framealpha=0.7)
    ax.set_ylabel("m", color="gray", fontsize=8)

    # ── Plot 3: Throttle / Brake ───────────────────────────────────
    ax = axes[2]
    ax.set_title("Throttle / Brake Command", color="#aaaacc", fontsize=9, pad=4)
    ax.fill_between(t, thr, color="#00e676", alpha=0.7, label="Throttle")
    ax.fill_between(t, [-b for b in brk], color="#ff1744",
                    alpha=0.7, label="Brake (inverted)")
    ax.axhline(0, color="#555577", linewidth=0.5)
    ax.set_ylim(-1.1, 1.1)
    ax.legend(fontsize=7, loc="upper right",
              facecolor="#0d0d1a", labelcolor="white", framealpha=0.7)
    ax.set_ylabel("0–1", color="gray", fontsize=8)

    # ── KPI annotations ───────────────────────────────────────────
    for k in verdict.kpis:
        if k.fail_time:
            for ax in axes:
                ax.axvline(k.fail_time, color="#ff6d00", linewidth=1.0,
                           linestyle="--", alpha=0.6)

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    plt.savefig(out_path, dpi=110, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    return True

# ── HTML helpers ──────────────────────────────────────────────────
CSS = """
body{font-family:Arial,sans-serif;background:#0f0f1a;color:#dde;margin:0;padding:20px}
h1{color:#00e5ff;border-bottom:2px solid #00e5ff;padding-bottom:8px}
h2{color:#80cbc4;margin-top:32px}
table{border-collapse:collapse;width:100%;margin:12px 0}
th{background:#1e2a4a;color:#80cbc4;padding:8px 12px;text-align:center;font-size:13px}
td{padding:7px 12px;border:1px solid #2a2a4a;font-size:12px;text-align:center}
tr:nth-child(even){background:#12122a}
tr:hover{background:#1a1a35}
.pass{color:#00e676;font-weight:bold}
.fail{color:#ff1744;font-weight:bold}
.nodata{color:#ff9800}
.badge{display:inline-block;padding:3px 10px;border-radius:12px;font-size:11px;font-weight:bold}
.b-pass{background:#00352a;color:#00e676;border:1px solid #00e676}
.b-fail{background:#3a0a10;color:#ff1744;border:1px solid #ff1744}
.b-nodata{background:#3a2a00;color:#ff9800;border:1px solid #ff9800}
.metric{background:#1a1a35;border-radius:8px;padding:16px;display:inline-block;
        min-width:140px;margin:8px;text-align:center}
.metric .val{font-size:28px;font-weight:bold;color:#00e5ff}
.metric .lbl{font-size:11px;color:#888;margin-top:4px}
a{color:#80cbc4}
.plot-img{max-width:100%;border:1px solid #2a2a4a;border-radius:4px;margin-top:12px}
.kpi-table td{font-size:12px}
"""

def _badge(status):
    cls = {"PASS":"b-pass","FAIL":"b-fail"}.get(status,"b-nodata")
    return f'<span class="badge {cls}">{status}</span>'

def _stat_cls(status):
    return {"PASS":"pass","FAIL":"fail"}.get(status,"nodata")

# ── Per-case HTML page ────────────────────────────────────────────
def render_case_html(verdict: CaseVerdict, meta: dict,
                     plot_rel: Optional[str], out_path: str):
    kpi_rows = ""
    for k in verdict.kpis:
        icon  = "✓" if k.passed else "✗"
        color = "#00e676" if k.passed else "#ff1744"
        kpi_rows += (
            f"<tr><td style='color:{color}'>{icon} {k.name}</td>"
            f"<td>{k.value:.2f} {k.unit}</td>"
            f"<td>{k.threshold} {k.unit}</td>"
            f"<td>{_badge(k.status)}</td>"
            f"<td style='text-align:left'>{k.description}</td></tr>\n"
        )

    plot_html = ""
    if plot_rel:
        plot_html = f'<img class="plot-img" src="{plot_rel}" alt="Signal plot">'

    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<title>{verdict.case_name}</title>
<style>{CSS}</style></head><body>
<p><a href="../index.html">← Back to Summary</a></p>
<h1>{verdict.case_name}</h1>
<p>Verdict: {_badge(verdict.status)}</p>

<div>
  <div class="metric"><div class="val">{meta.get('env','?').upper()}</div>
    <div class="lbl">Environment</div></div>
  <div class="metric"><div class="val">{meta.get('light','?').upper()}</div>
    <div class="lbl">Lighting</div></div>
  <div class="metric"><div class="val">{meta.get('vehicle','?').upper()}</div>
    <div class="lbl">TV Type</div></div>
  <div class="metric"><div class="val">{meta.get('tv_spd','?')} m/s</div>
    <div class="lbl">TV Speed</div></div>
</div>

<h2>KPI Results</h2>
<table class="kpi-table">
<tr><th>KPI</th><th>Measured</th><th>Limit</th><th>Status</th><th>Description</th></tr>
{kpi_rows}
</table>

<h2>Signal Plot</h2>
{plot_html if plot_html else '<p style="color:#888">matplotlib not available</p>'}
</body></html>"""

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as f:
        f.write(html)

# ── Index HTML ────────────────────────────────────────────────────
def render_index_html(all_verdicts: List[Dict], run_ts: str, out_path: str):
    tested  = len([v for v in all_verdicts if v["status"] != "NO_DATA"])
    passed  = len([v for v in all_verdicts if v["status"] == "PASS"])
    failed  = len([v for v in all_verdicts if v["status"] == "FAIL"])
    no_data = len([v for v in all_verdicts if v["status"] == "NO_DATA"])
    rate    = f"{passed/TOTAL_CASES*100:.1f}%" if TOTAL_CASES > 0 else "—"
    fail_rt = f"{failed/tested*100:.1f}%" if tested > 0 else "—"

    rows = ""
    for v in all_verdicts:
        kpi_cells = ""
        for k in v["kpis"]:
            c = "#00e676" if k["passed"] else "#ff1744"
            kpi_cells += f"<td style='color:{c}'>{k['value']:.1f}{k['unit']}</td>"
        link = f"cases/case_{v['case_id']:03d}.html"
        rows += (
            f"<tr><td><a href='{link}'>{v['case_id']:03d}</a></td>"
            f"<td>{v['env']}</td><td>{v['light']}</td>"
            f"<td>{v['vehicle']}</td><td>{v['tv_spd']} m/s</td>"
            f"{kpi_cells}"
            f"<td>{_badge(v['status'])}</td></tr>\n"
        )

    kpi_headers = "".join(
        f"<th>{n}</th>" for n in
        ["KPI1\nDist(m)","KPI2\nReact(ms)","KPI3\nSpdErr","KPI4\nHunt/s","KPI5\nResume(s)"]
    )

    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<title>ACC HIL Report</title>
<style>{CSS}</style></head><body>
<h1>🚗 {PROJECT_NAME} — HIL Test Report</h1>
<p style="color:#888">DUT: {DUT_VERSION} &nbsp;|&nbsp; Generated: {run_ts}</p>

<div>
  <div class="metric"><div class="val">{tested}/{TOTAL_CASES}</div>
    <div class="lbl">Tested / Total</div></div>
  <div class="metric"><div class="val" style="color:#00e676">{passed}</div>
    <div class="lbl">Pass</div></div>
  <div class="metric"><div class="val" style="color:#ff1744">{failed}</div>
    <div class="lbl">Fail</div></div>
  <div class="metric"><div class="val">{rate}</div>
    <div class="lbl">Test Coverage</div></div>
  <div class="metric"><div class="val" style="color:#{'ff1744' if failed>0 else '00e676'}">{fail_rt}</div>
    <div class="lbl">Fail Rate</div></div>
  <div class="metric"><div class="val" style="color:#ff9800">{no_data}</div>
    <div class="lbl">No Data</div></div>
</div>

<h2>Test Cases</h2>
<table>
<tr><th>ID</th><th>Env</th><th>Light</th><th>Vehicle</th><th>TV Spd</th>
{kpi_headers}<th>Verdict</th></tr>
{rows}
</table>

<h2>KPI Definitions</h2>
<table><tr><th>KPI</th><th>Description</th><th>Threshold</th><th>Reference</th></tr>
<tr><td>KPI1 MinDist</td><td>Min bumper-to-bumper distance while following TV</td><td>≥ 3.0 m</td><td>ISO 15622</td></tr>
<tr><td>KPI2 ReactTime</td><td>ECU brake response time after TV cut-in</td><td>< 500 ms</td><td>UNECE R152</td></tr>
<tr><td>KPI3 SpdTracking</td><td>Speed tracking error (no lead)</td><td>< 2.0 km/h</td><td>ISO 15622 §6.3</td></tr>
<tr><td>KPI4 Hunting</td><td>Throttle/brake reversals per second (stability)</td><td>≤ 3 /s</td><td>Internal</td></tr>
<tr><td>KPI5 ResumeTime</td><td>Time to resume set_speed after TV cut-out</td><td>< 5.0 s</td><td>ISO 15622</td></tr>
</table>
</body></html>"""

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as f:
        f.write(html)

# ── Excel report ──────────────────────────────────────────────────
def write_excel(all_verdicts: List[Dict], out_path: str, run_ts: str):
    wb  = Workbook()
    KPI_NAMES = ["KPI1_MinDist","KPI2_ReactTime","KPI3_SpdTracking",
                 "KPI4_Hunting","KPI5_ResumeTime",
                 "KPI6a_LoopTiming","KPI6b_CANLatMean","KPI6c_CANLatMax",
                 "KPI7a_CtrlReject","KPI7b_CANFault",
                 "KPI7c_SafeState","KPI7d_Fallback"]

    # ── Sheet 1: Summary ────────────────────────────────
    ws1 = wb.active; ws1.title = "Summary"
    ws1.sheet_view.showGridLines = False

    ws1.merge_cells("A1:I1")
    ws1["A1"].value = f"{PROJECT_NAME} — HIL Test Report  |  {DUT_VERSION}  |  {run_ts}"
    ws1["A1"].font  = _font(True, "FFFFFF", 12)
    ws1["A1"].fill  = _fill("1F3864"); ws1["A1"].alignment = _align()
    ws1.row_dimensions[1].height = 26

    tested  = len([v for v in all_verdicts if v["status"] != "NO_DATA"])
    passed  = len([v for v in all_verdicts if v["status"] == "PASS"])
    failed  = len([v for v in all_verdicts if v["status"] == "FAIL"])

    for col, (h,w) in enumerate(zip(
            ["Tested","Total","Coverage","Pass","Fail","Fail Rate"],
            [12,10,14,10,10,12]), 1):
        _cell(ws1, 3, col, h, True, "1F3864", "FFFFFF", size=11)
        ws1.column_dimensions[get_column_letter(col)].width = w

    row4 = [tested, TOTAL_CASES, f"=A4/B4", passed, failed, f"=E4/B4"]
    for col, val in enumerate(row4, 1):
        c = _cell(ws1, 4, col, val, True)
        if col in (3, 6): c.number_format = "0.0%"
        if col == 5 and failed > 0: c.fill = _fill("FFC7CE")
        elif col == 5:               c.fill = _fill("C6EFCE")
    ws1.row_dimensions[4].height = 22

    # KPI threshold table
    ws1.merge_cells("A6:I6")
    ws1["A6"].value = "KPI Pass Thresholds (ISO 15622 / UNECE R152)"
    ws1["A6"].font  = _font(True, "FFFFFF", 10)
    ws1["A6"].fill  = _fill("2E4057"); ws1["A6"].alignment = _align("left")

    kpi_info = [
        ("KPI1_MinDist",    "Min following distance", "≥ 3.0", "m",    "ISO 15622"),
        ("KPI2_ReactTime",  "Cut-in reaction time",   "< 500", "ms",   "UNECE R152"),
        ("KPI3_SpdTracking","Speed tracking error",   "< 2.0", "km/h", "ISO 15622 §6.3"),
        ("KPI4_Hunting",    "Thr/Brk reversals",      "≤ 3",   "/s",   "Internal"),
        ("KPI5_ResumeTime", "Cut-out resume time",    "< 5.0", "s",    "ISO 15622"),
    ]
    for i, (k, desc, lim, unit, ref) in enumerate(kpi_info, 7):
        _cell(ws1, i, 1, k,    True,  "1A1A2E", "AACCFF", align="left")
        _cell(ws1, i, 2, desc, False, None,     "DDDDEE", align="left")
        _cell(ws1, i, 3, lim,  True,  None,     "FFFFFF")
        _cell(ws1, i, 4, unit, False, None,     "AAAAAA")
        _cell(ws1, i, 5, ref,  False, None,     "888888", align="left")

    # ── Sheet 2: Fail Cases ─────────────────────────────
    ws2 = wb.create_sheet("Fail Cases")
    ws2.sheet_view.showGridLines = False

    ws2.merge_cells("A1:J1")
    ws2["A1"].value = "Failed Test Cases"
    ws2["A1"].font  = _font(True, "9C0006", 12)
    ws2["A1"].fill  = _fill("FFE0E0"); ws2["A1"].alignment = _align()
    ws2.row_dimensions[1].height = 24

    hdrs = ["Case ID","Env","Light","Vehicle","TV Spd(m/s)",
            "KPI","Measured","Limit","Unit","Fail Time(s)"]
    widths = [10,10,8,10,12,18,12,10,8,12]
    for c,(h,w) in enumerate(zip(hdrs,widths),1):
        _cell(ws2, 2, c, h, True, "1F3864", "FFFFFF")
        ws2.column_dimensions[get_column_letter(c)].width = w

    row = 3
    for v in all_verdicts:
        if v["status"] != "FAIL": continue
        for k in v["kpis"]:
            if k["passed"]: continue
            _cell(ws2, row, 1,  v["case_id"],      True, "FFC7CE")
            _cell(ws2, row, 2,  v["env"])
            _cell(ws2, row, 3,  v["light"])
            _cell(ws2, row, 4,  v["vehicle"])
            _cell(ws2, row, 5,  v["tv_spd"])
            _cell(ws2, row, 6,  k["name"],         True)
            _cell(ws2, row, 7,  k["value"],        bg="FFC7CE")
            _cell(ws2, row, 8,  k["threshold"])
            _cell(ws2, row, 9,  k["unit"])
            _cell(ws2, row, 10, k["fail_time"] or "-")
            row += 1
    if row == 3:
        ws2.merge_cells("A3:J3")
        ws2["A3"].value = "✓ No failed cases"
        ws2["A3"].fill  = _fill("C6EFCE")
        ws2["A3"].font  = _font(True, "375623", 11)
        ws2["A3"].alignment = _align()

    # ── Sheet 3: Detail ─────────────────────────────────
    ws3 = wb.create_sheet("Detail")
    ws3.sheet_view.showGridLines = False

    ws3.merge_cells("A1:N1")
    ws3["A1"].value = "All Test Cases — Full Detail"
    ws3["A1"].font  = _font(True, "FFFFFF", 12)
    ws3["A1"].fill  = _fill("1F3864"); ws3["A1"].alignment = _align()
    ws3.row_dimensions[1].height = 24

    d_hdrs = ["ID","Env","Light","Vehicle","TV Spd(m/s)","Verdict",
              "KPI1\nDist(m)","KPI2\nReact(ms)","KPI3\nSpd(km/h)",
              "KPI4\nHunt(/s)","KPI5\nResume(s)",
              "KPI6a\nLoop(ms)","KPI6b\nCAN Mean","KPI6c\nCAN Max",
              "KPI7a\nCtrlRej","KPI7b\nCANFlt",
              "KPI7c\nSafe","KPI7d\nFallback",
              "Frames","Timestamp"]
    d_w    = [6, 8, 7, 8, 10, 8, 10, 12, 12,
              11, 12, 11, 11, 11, 10, 10, 10, 10, 8, 18]
    for c,(h,w) in enumerate(zip(d_hdrs,d_w),1):
        _cell(ws3, 2, c, h, True, "1F3864", "FFFFFF")
        ws3.column_dimensions[get_column_letter(c)].width = w
    ws3.row_dimensions[2].height = 28

    for i, v in enumerate(all_verdicts, 3):
        st = v["status"]
        bg = {"PASS":"C6EFCE","FAIL":"FFC7CE"}.get(st,"FFEB9C")
        _cell(ws3, i, 1, v["case_id"],  True)
        _cell(ws3, i, 2, v["env"])
        _cell(ws3, i, 3, v["light"])
        _cell(ws3, i, 4, v["vehicle"])
        _cell(ws3, i, 5, v["tv_spd"])
        _cell(ws3, i, 6, st, True, bg)
        kpi_vals = {k["name"]: k for k in v["kpis"]}
        for col, name in enumerate(KPI_NAMES, 7):
            k = kpi_vals.get(name)
            if k:
                kb = "FFC7CE" if not k["passed"] else None
                _cell(ws3, i, col, round(k["value"],2), bg=kb)
            else:
                _cell(ws3, i, col, "-")
        _cell(ws3, i, 12, v.get("frames", 0))
        _cell(ws3, i, 13, v.get("timestamp",""), align="left")
        ws3.row_dimensions[i].height = 18

    ws1.freeze_panes = "A4"; ws2.freeze_panes = "A3"; ws3.freeze_panes = "A3"

    # Save với fallback
    target = out_path
    for _ in range(10):
        try: wb.save(target); break
        except PermissionError:
            base, ext = os.path.splitext(out_path)
            target = f"{base}_{datetime.now().strftime('%H%M%S')}{ext}"
    return target

# ── Main pipeline ─────────────────────────────────────────────────
def run(log_root: str, out_dir: str):
    os.makedirs(out_dir, exist_ok=True)
    case_dir_path = os.path.join(out_dir, "cases")
    os.makedirs(case_dir_path, exist_ok=True)

    run_ts       = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    all_verdicts = []
    case_dirs    = sorted(glob.glob(os.path.join(log_root, "case_*")))

    print(f"[REPORT] Processing {len(case_dirs)} cases...")

    for case_dir in case_dirs:
        m = re.search(r'case_(\d+)', os.path.basename(case_dir))
        if not m: continue
        case_id = int(m.group(1))

        bridge_log = os.path.join(case_dir, "bridge.log")
        meta       = parse_case_meta(case_dir)
        meta["id"] = case_id

        # 1. Parse signals
        frames = parse_signals(bridge_log) if os.path.exists(bridge_log) else []

        # 2. Save CSV
        csv_path = os.path.join(case_dir, "signals.csv")
        save_csv(frames, csv_path)

        # 3. Evaluate KPIs (full: KPI1-7)
        verdict = evaluate_full(
            frames, case_id,
            meta.get("name", f"case_{case_id:03d}"),
            case_dir=case_dir,
        )

        # 4. Signal plot
        plot_path = os.path.join(case_dir, "signals.png")
        plot_rel  = f"../logs/case_{case_id:03d}/signals.png"
        plot_signals(frames, verdict, plot_path)

        # 5. Per-case HTML
        case_html = os.path.join(case_dir_path, f"case_{case_id:03d}.html")
        render_case_html(verdict, meta,
                         plot_rel if HAS_MPL else None, case_html)

        # Collect
        ts = ""
        if os.path.exists(bridge_log):
            ts = datetime.fromtimestamp(
                os.path.getmtime(bridge_log)).strftime("%Y-%m-%d %H:%M")

        all_verdicts.append({
            "case_id": case_id,
            "env":     meta.get("env","?"),
            "light":   meta.get("light","?"),
            "vehicle": meta.get("vehicle","?"),
            "tv_spd":  meta.get("tv_spd", 0),
            "status":  verdict.status,
            "kpis":    [{"name":k.name,"value":k.value,"threshold":k.threshold,
                         "unit":k.unit,"passed":k.passed,"fail_time":k.fail_time}
                        for k in verdict.kpis],
            "frames":  len(frames),
            "timestamp": ts,
        })

        icon = "✓" if verdict.passed else "✗"
        print(f"  [{icon}] case_{case_id:03d}: {verdict.status} "
              f"({len(frames)} frames)")

    # 6. Index HTML
    index_path = os.path.join(out_dir, "index.html")
    render_index_html(all_verdicts, run_ts, index_path)

    # 7. Excel
    xl_path  = os.path.join(out_dir, "acc_hil_report.xlsx")
    saved_xl = write_excel(all_verdicts, xl_path, run_ts)

    # 8. Verdict JSON
    json_path = os.path.join(out_dir, "verdicts.json")
    with open(json_path, "w") as f:
        json.dump({"run_ts": run_ts, "cases": all_verdicts}, f, indent=2)

    passed  = sum(1 for v in all_verdicts if v["status"]=="PASS")
    failed  = sum(1 for v in all_verdicts if v["status"]=="FAIL")
    print(f"\n[REPORT] Done — PASS={passed} FAIL={failed}")
    print(f"  HTML  : {index_path}")
    print(f"  Excel : {saved_xl}")
    print(f"  JSON  : {json_path}")
    return index_path, saved_xl

if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--log-root", default="logs")
    p.add_argument("--out-dir",  default="report")
    args = p.parse_args()
    run(args.log_root, args.out_dir)
