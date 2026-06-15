#!/usr/bin/env python3
"""
Linux System Health Monitor
Checks CPU, memory, disk, and network — logs alerts, saves JSON report.
Run manually or via cron for automated monitoring.
"""

import os
import json
import logging
import subprocess
from datetime import datetime

# ── config ──────────────────────────────────────────────────────────────────
THRESHOLDS = {
    "cpu_percent":    80.0,   # alert if CPU usage exceeds this
    "memory_percent": 85.0,   # alert if RAM usage exceeds this
    "disk_percent":   90.0,   # alert if disk usage exceeds this
}
REPORT_DIR = os.path.expanduser("~/health_reports")
LOG_FILE   = os.path.join(REPORT_DIR, "monitor.log")

# ── logging ──────────────────────────────────────────────────────────────────
os.makedirs(REPORT_DIR, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler(),          # also print to terminal
    ],
)
log = logging.getLogger(__name__)


# ── collectors ───────────────────────────────────────────────────────────────
def get_cpu_usage() -> float:
    """Return average CPU usage (%) over a 1-second window via /proc/stat."""
    def read_stat():
        with open("/proc/stat") as f:
            line = f.readline().split()
        idle, total = int(line[4]), sum(int(x) for x in line[1:])
        return idle, total

    idle1, total1 = read_stat()
    import time; time.sleep(1)
    idle2, total2 = read_stat()

    diff_total = total2 - total1
    diff_idle  = idle2  - idle1
    return round(100.0 * (1 - diff_idle / diff_total), 2) if diff_total else 0.0


def get_memory_usage() -> dict:
    """Parse /proc/meminfo and return used/total/percent."""
    info = {}
    with open("/proc/meminfo") as f:
        for line in f:
            key, val = line.split(":")
            info[key.strip()] = int(val.strip().split()[0])   # kB

    total     = info["MemTotal"]
    available = info["MemAvailable"]
    used      = total - available
    return {
        "total_mb":   round(total / 1024, 1),
        "used_mb":    round(used  / 1024, 1),
        "percent":    round(100 * used / total, 2),
    }


def get_disk_usage(path: str = "/") -> dict:
    """Return disk usage for a given mount point using os.statvfs."""
    st    = os.statvfs(path)
    total = st.f_blocks * st.f_frsize
    free  = st.f_bavail * st.f_frsize
    used  = total - free
    return {
        "path":      path,
        "total_gb":  round(total / 1e9, 1),
        "used_gb":   round(used  / 1e9, 1),
        "percent":   round(100 * used / total, 2),
    }


def get_network_stats() -> dict:
    """Read cumulative bytes from /proc/net/dev for eth0 / ens3 / any active iface."""
    target = None
    with open("/proc/net/dev") as f:
        for line in f:
            if ":" in line:
                iface = line.split(":")[0].strip()
                if iface not in ("lo",):
                    parts = line.split(":")[1].split()
                    if int(parts[0]) > 0:        # has received bytes → active
                        target = {"iface": iface,
                                  "rx_mb": round(int(parts[0]) / 1e6, 2),
                                  "tx_mb": round(int(parts[8]) / 1e6, 2)}
                        break
    return target or {"iface": "none", "rx_mb": 0, "tx_mb": 0}


# ── alert logic ──────────────────────────────────────────────────────────────
def check_thresholds(metrics: dict) -> list[str]:
    """Return list of alert strings for any metric above threshold."""
    alerts = []
    if metrics["cpu"]["percent"] > THRESHOLDS["cpu_percent"]:
        alerts.append(f"HIGH CPU: {metrics['cpu']['percent']}%")
    if metrics["memory"]["percent"] > THRESHOLDS["memory_percent"]:
        alerts.append(f"HIGH MEM: {metrics['memory']['percent']}%")
    if metrics["disk"]["percent"] > THRESHOLDS["disk_percent"]:
        alerts.append(f"HIGH DISK ({metrics['disk']['path']}): "
                      f"{metrics['disk']['percent']}%")
    return alerts


# ── report ───────────────────────────────────────────────────────────────────
def save_report(report: dict) -> str:
    """Write JSON report to REPORT_DIR, return file path."""
    ts   = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(REPORT_DIR, f"report_{ts}.json")
    with open(path, "w") as f:
        json.dump(report, f, indent=2)
    return path


# ── main ─────────────────────────────────────────────────────────────────────
def main():
    log.info("=== health check started ===")

    metrics = {
        "timestamp": datetime.now().isoformat(),
        "cpu":       {"percent": get_cpu_usage()},
        "memory":    get_memory_usage(),
        "disk":      get_disk_usage("/"),
        "network":   get_network_stats(),
    }

    alerts = check_thresholds(metrics)
    metrics["alerts"] = alerts

    if alerts:
        for a in alerts:
            log.warning(a)
    else:
        log.info("all metrics within normal range")

    path = save_report(metrics)
    log.info(f"report saved → {path}")
    return metrics


if __name__ == "__main__":
    main()
