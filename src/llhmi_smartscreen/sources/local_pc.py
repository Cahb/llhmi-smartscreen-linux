"""Source plugin: this machine (works on any Linux box, no dependencies).

Keys: pc_cpu, pc_gpu (AMD gpu_busy_percent), pc_cpu_temp, pc_gpu_temp, pc_ram_gib, pc_load
Temperatures come from hwmon; the first matching (chip, label) wins, so it covers
AMD (k10temp Tctl / amdgpu edge) and Intel (coretemp Package id 0). Edit SENSORS for your board.

Plugin contract: NAME, and make() -> poll(); poll() returns (online, {key: value or None}).
None blanks that value on screen.
"""
import glob
import os
import time

NAME = "pc"
SENSORS = {
    "pc_cpu_temp": [("k10temp", "Tctl"), ("coretemp", "Package id 0"), ("zenpower", "Tdie")],
    "pc_gpu_temp": [("amdgpu", "edge"), ("nouveau", None), ("radeon", None)],
}
GPU_BUSY = glob.glob("/sys/class/drm/card*/device/gpu_busy_percent")


def hwmon(candidates):
    for chip, label in candidates:
        for h in glob.glob("/sys/class/hwmon/hwmon*"):
            try:
                if open(h + "/name").read().strip() != chip:
                    continue
                if label is None:
                    return int(open(h + "/temp1_input").read()) / 1000
                for lab in glob.glob(h + "/temp*_label"):
                    if open(lab).read().strip() == label:
                        return int(open(lab[:-6] + "_input").read()) / 1000
            except (OSError, ValueError):
                pass
    return None


def cpu_times():
    x = list(map(int, open("/proc/stat").readline().split()[1:]))
    return x[3] + x[4], sum(x)


def make():
    prev = [cpu_times()]

    def poll():
        cur = cpu_times()
        idle, tot = cur[0] - prev[0][0], cur[1] - prev[0][1]
        prev[0] = cur
        gs = []
        for _ in range(5):  # gpu busy is spiky: short average
            try:
                gs.append(max(int(open(p).read()) for p in GPU_BUSY))
            except (OSError, ValueError):
                pass
            time.sleep(0.04)
        mi = {l.split(":")[0]: int(l.split()[1]) for l in open("/proc/meminfo")}
        return True, dict(
            pc_cpu=100 * (1 - idle / tot) if tot else 0,
            pc_gpu=sum(gs) / len(gs) if gs else None,
            pc_cpu_temp=hwmon(SENSORS["pc_cpu_temp"]),
            pc_gpu_temp=hwmon(SENSORS["pc_gpu_temp"]),
            pc_ram_gib=(mi["MemTotal"] - mi["MemAvailable"]) / 2**20,
            pc_load=os.getloadavg()[0],
        )

    return poll
