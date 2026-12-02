"""Cross-platform system metrics, no admin rights or drivers needed.

  CPU usage / clock / RAM / system disk / network   psutil (Linux, Windows, macOS)
  CPU temp, fan                                    Linux hwmon (Windows has no driver-free API: blank)
  NVIDIA GPU temp / usage / clocks / VRAM          NVML via nvidia-ml-py (ships inside the NVIDIA driver)
  AMD GPU                                          Linux amdgpu hwmon/sysfs
  any GPU on Windows (usage, VRAM)                 OS performance counters (as Task Manager); no temp/clock
Anything unavailable is None, which blanks it on screen.
Metric names match vendor.TAGS, so vendor themes work as-is.
"""
import glob
import os
import sys
import time

LINUX = sys.platform.startswith("linux")


def _psutil():
    try:
        import psutil
        return psutil
    except ImportError:
        sys.exit("needs psutil: pip install psutil")


def _read(path):
    try:
        return open(path).read().strip()
    except OSError:
        return None


class _Nvidia:
    def __init__(self):
        self.h = None
        try:
            import pynvml
            pynvml.nvmlInit()
            if pynvml.nvmlDeviceGetCount():
                self.nv, self.h = pynvml, pynvml.nvmlDeviceGetHandleByIndex(0)
        except Exception:
            self.h = None

    def read(self):
        if not self.h:
            return {}
        nv, h, out = self.nv, self.h, {}
        for key, fn in (("gpu_temp", lambda: nv.nvmlDeviceGetTemperature(h, nv.NVML_TEMPERATURE_GPU)),
                        ("gpu_usage", lambda: nv.nvmlDeviceGetUtilizationRates(h).gpu),
                        ("gpu_clock", lambda: nv.nvmlDeviceGetClockInfo(h, nv.NVML_CLOCK_GRAPHICS)),
                        ("gpu_mem_clock", lambda: nv.nvmlDeviceGetClockInfo(h, nv.NVML_CLOCK_MEM)),
                        ("gpu_mem_used", lambda: nv.nvmlDeviceGetMemoryInfo(h).used / 2**20)):
            try:
                out[key] = fn()
            except Exception:
                pass
        return out


class _AmdLinux:
    def __init__(self):
        self.dev = next((os.path.dirname(p) for p in glob.glob("/sys/class/drm/card*/device/gpu_busy_percent")), None)
        self.hw = None
        if self.dev:
            self.hw = next(iter(glob.glob(self.dev + "/hwmon/hwmon*")), None)

    def read(self):
        if not self.dev:
            return {}
        out = {}
        busy = _read(self.dev + "/gpu_busy_percent")
        if busy:
            out["gpu_usage"] = int(busy)
        if self.hw:
            t = _read(self.hw + "/temp1_input")
            if t:
                out["gpu_temp"] = int(t) / 1000
            f = _read(self.hw + "/freq1_input")
            if f:
                out["gpu_clock"] = int(f) / 1e6
        vram = _read(self.dev + "/mem_info_vram_used")
        if vram:
            out["gpu_mem_used"] = int(vram) / 2**20
        return out


class _WinGpuCounters:
    """Windows 10+: GPU usage and dedicated VRAM from the OS performance counters (any vendor, no admin),
    the same numbers Task Manager shows. Temperature/clock are not exposed by Windows."""
    def __init__(self):
        self.ok = False
        try:
            import ctypes
            from ctypes import wintypes
            self.ct, self.wt = ctypes, wintypes
            self.pdh = ctypes.WinDLL("pdh")
            for fn in ("PdhOpenQueryW", "PdhAddEnglishCounterW", "PdhCollectQueryData", "PdhGetFormattedCounterArrayW"):
                getattr(self.pdh, fn).restype = ctypes.c_uint32   # PDH status codes are unsigned (0x800007D2 ...)
            self.q = wintypes.HANDLE()
            if self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.q)) != 0:
                return
            self.c_util, self.c_mem = wintypes.HANDLE(), wintypes.HANDLE()
            add = self.pdh.PdhAddEnglishCounterW
            if add(self.q, r"\GPU Engine(*engtype_3D)\Utilization Percentage", None, ctypes.byref(self.c_util)) != 0:
                return
            add(self.q, r"\GPU Adapter Memory(*)\Dedicated Usage", None, ctypes.byref(self.c_mem))
            self.pdh.PdhCollectQueryData(self.q)
            self.ok = True
        except Exception:
            self.ok = False

    def _values(self, counter):
        ct, wt = self.ct, self.wt
        PDH_FMT_DOUBLE, PDH_MORE_DATA = 0x200, 0x800007D2

        class FMT(ct.Structure):
            _fields_ = [("CStatus", wt.DWORD), ("doubleValue", ct.c_double)]

        class ITEM(ct.Structure):
            _fields_ = [("szName", wt.LPWSTR), ("FmtValue", FMT)]

        debug = os.environ.get("SMARTSCREEN_DEBUG")
        size, count = wt.DWORD(0), wt.DWORD(0)
        rc = self.pdh.PdhGetFormattedCounterArrayW(counter, PDH_FMT_DOUBLE, ct.byref(size), ct.byref(count), None)
        if debug:
            print(f"pdh: size query rc=0x{rc & 0xFFFFFFFF:08x} size={size.value} count={count.value}", file=sys.stderr)
        if (rc & 0xFFFFFFFF) != PDH_MORE_DATA or not size.value:
            return []
        buf = (ct.c_byte * size.value)()
        rc = self.pdh.PdhGetFormattedCounterArrayW(counter, PDH_FMT_DOUBLE, ct.byref(size), ct.byref(count), buf)
        if debug:
            print(f"pdh: data rc=0x{rc & 0xFFFFFFFF:08x} count={count.value}", file=sys.stderr)
        if rc != 0:
            return []
        items = ct.cast(buf, ct.POINTER(ITEM))
        vals = []
        for i in range(count.value):
            st, v = items[i].FmtValue.CStatus, items[i].FmtValue.doubleValue
            if debug and i < 8:
                print(f"pdh:   {items[i].szName!r} status=0x{st:x} value={v}", file=sys.stderr)
            if st in (0, 1):   # PDH_CSTATUS_VALID_DATA / PDH_CSTATUS_NEW_DATA
                vals.append(v)
        return vals

    def read(self):
        if not self.ok or self.pdh.PdhCollectQueryData(self.q) != 0:
            return {}
        out = {}
        util = self._values(self.c_util)
        if util:
            out["gpu_usage"] = min(100.0, sum(util))      # sum of the 3D engines' per-process shares
        mem = self._values(self.c_mem)
        if mem:
            out["gpu_mem_used"] = max(mem) / 2**20       # the busiest adapter (the discrete GPU)
        return out


def _cpu_temp_fan_linux(psutil):
    temp = fan = None
    try:
        temps = psutil.sensors_temperatures()
        for chip in ("k10temp", "coretemp", "zenpower", "cpu_thermal", "acpitz"):
            for e in temps.get(chip, []):
                if chip in ("k10temp", "zenpower") and e.label not in ("Tctl", "Tdie", ""):
                    continue
                temp = e.current
                break
            if temp is not None:
                break
    except Exception:
        pass
    try:
        for entries in psutil.sensors_fans().values():
            for e in entries:
                if e.current:
                    fan = e.current
                    break
            if fan:
                break
    except Exception:
        pass
    return temp, fan


class System:
    def __init__(self, disk=None):
        self.ps = _psutil()
        self.ps.cpu_percent(None)
        self.gpus = [_Nvidia()] + ([_AmdLinux()] if LINUX else []) + \
                    ([_WinGpuCounters()] if sys.platform == "win32" else [])
        self.net = (self.ps.net_io_counters(), time.time())
        self.disk = disk or ("C:\\" if sys.platform == "win32" else "/")

    def read(self):
        ps = self.ps
        m = {k: None for k in ("cpu_temp", "cpu_clock", "cpu_usage", "cpu_fan", "gpu_temp", "gpu_clock",
                               "gpu_usage", "gpu_mem_clock", "gpu_mem_used", "volume")}
        m["cpu_usage"] = ps.cpu_percent(None)
        try:
            m["cpu_clock"] = ps.cpu_freq().current
        except Exception:
            pass
        if LINUX:
            m["cpu_temp"], m["cpu_fan"] = _cpu_temp_fan_linux(ps)
        vm = ps.virtual_memory()
        m.update(ram_used=(vm.total - vm.available) / 2**20, ram_free=vm.available / 2**20,
                 ram_total=vm.total / 2**20, ram_usage=vm.percent)
        try:
            du = ps.disk_usage(self.disk)
            m.update(disk_total=du.total / 1e9, disk_used=du.used / 1e9, disk_free=du.free / 1e9,
                     disk_usage=du.percent)
        except Exception:
            pass
        n, t = ps.net_io_counters(), time.time()
        (n0, t0), dt = self.net, max(1e-3, t - self.net[1])
        m["net_up"] = (n.bytes_sent - n0.bytes_sent) / dt / 1024
        m["net_down"] = (n.bytes_recv - n0.bytes_recv) / dt / 1024
        self.net = (n, t)
        for g in self.gpus:  # first GPU source that reports wins
            vals = g.read()
            if vals:
                for k, v in vals.items():
                    if m.get(k) is None:
                        m[k] = v
                break
        return m
