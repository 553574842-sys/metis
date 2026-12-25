"""Read-only Linux inventory for migration; emits JSON and changes no services."""
import datetime
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys


def command(args):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=8)
        return {
            "available": result.returncode == 0,
            "output": result.stdout.strip() if result.returncode == 0 else "",
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"available": False, "error": type(exc).__name__}


def inventory():
    if sys.platform != "linux":
        raise RuntimeError("Run this inventory on the Linux target, not the Windows client.")
    os_info = {}
    for line in Path("/etc/os-release").read_text().splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            if key in ("NAME", "VERSION", "ID", "VERSION_ID"):
                os_info[key] = value.strip('"')
    memory = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, value = line.split(":", 1)
        if key in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
            memory[key + "_mib"] = round(int(value.split()[0]) / 1024)
    stat = os.statvfs("/")
    tools = ("python3", "node", "npm", "ffmpeg", "ffprobe", "java", "docker",
             "chromium", "chromium-browser", "google-chrome", "microsoft-edge", "tailscale")
    processes = command(["ps", "-eo", "comm,rss", "--sort=-rss"])
    if processes["available"]:
        processes["output"] = "\n".join(processes["output"].splitlines()[:13])
    return {
        "schema_version": 1,
        "checked_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "scope": "Read-only inventory; no install, outbound model call, login change or service change.",
        "os": os_info,
        "architecture": platform.machine(),
        "cpu_logical": os.cpu_count(),
        "cpu_avx2": "avx2" in Path("/proc/cpuinfo").read_text().split(),
        "memory": memory,
        "root_disk_gib": {
            "total": round(stat.f_blocks * stat.f_frsize / 1024**3, 1),
            "available": round(stat.f_bavail * stat.f_frsize / 1024**3, 1),
        },
        "software_on_path": {name: shutil.which(name) for name in tools},
        "largest_processes_comm_rss_kib": processes,
        "tcp_listeners": command(["ss", "-ltnH"]),
        "running_services": command(["systemctl", "list-units", "--type=service",
                                     "--state=running", "--no-legend", "--plain"]),
        "limitations": [
            "PATH detection does not rule out custom software installations.",
            "GPU support, model compatibility, browser login and server-IP collection have not been tested.",
            "A resource snapshot is not proof of deployment capacity or unattended operation.",
        ],
    }


if __name__ == "__main__":
    print(json.dumps(inventory(), ensure_ascii=False, indent=2))
