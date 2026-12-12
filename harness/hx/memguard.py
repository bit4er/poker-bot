"""Memory limits for long runs: stop SAFELY (after the current batch is committed) instead of being killed mid-write.

Two numbers are checked between batches:
  * available physical memory of the whole machine must stay above `min_free_mb`;
  * this process's working set must stay below `max_rss_mb`.
Both come from config.json "resources" and can be overridden for one command with the environment variables HX_MIN_FREE_MB and
HX_MAX_RSS_MB (the selftest uses that to prove the stop and its exit code). If the platform cannot report a number the check for it is
skipped and `snapshot()` says so, never silently passes as 'fine'.
"""
from __future__ import annotations

import os


class MemoryLow(Exception):
    """Raised between batches when a limit is crossed. run.py turns it into exit code 3; nothing in flight is lost."""


def available_mb():
    """Available physical memory in MiB, or None if unknown."""
    try:
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in (
                "ullTotalPhys", "ullAvailPhys", "ullTotalPageFile", "ullAvailPageFile", "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual")]

        st = Status()
        st.dwLength = ctypes.sizeof(Status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
            return st.ullAvailPhys / 2**20
    except (AttributeError, OSError, ImportError):
        pass
    try:
        with open("/proc/meminfo", encoding="ascii") as handle:
            for line in handle:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 1024
    except OSError:
        pass
    return None


def rss_mb():
    """Working set of this process in MiB, or None if unknown."""
    try:
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [(n, ctypes.c_size_t) for n in (
                "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]

        kernel, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        c = Counters()
        c.cb = ctypes.sizeof(Counters)
        if psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(c), c.cb):
            return c.WorkingSetSize / 2**20
    except (AttributeError, OSError, ImportError):
        pass
    try:
        with open("/proc/self/status", encoding="ascii") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024
    except OSError:
        pass
    return None


def pid_alive(pid: int) -> bool:
    """Is a process with this id still running? (Used to tell a live run lock from the leftover of a killed run.)"""
    try:
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        handle = kernel.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel.CloseHandle(handle)
    except (AttributeError, OSError, ImportError):
        pass
    try:
        os.kill(int(pid), 0)  # POSIX: signal 0 only checks existence
        return True
    except ProcessLookupError:
        return False
    except OSError:
        return True


def limits(cfg: dict) -> dict:
    res = cfg.get("resources", {})
    return {"min_free_mb": float(os.environ.get("HX_MIN_FREE_MB", res.get("min_free_mb", 1500))),
            "max_rss_mb": float(os.environ.get("HX_MAX_RSS_MB", res.get("max_rss_mb", 1500)))}


def snapshot() -> str:
    a, r = available_mb(), rss_mb()
    return f"available {'?' if a is None else f'{a:.0f}'} MiB, this process {'?' if r is None else f'{r:.0f}'} MiB"


def check(cfg: dict, where: str = "") -> None:
    """Raise MemoryLow if a limit is crossed. Called only at safe points (between batches / before a job)."""
    lim = limits(cfg)
    a, r = available_mb(), rss_mb()
    if a is not None and a < lim["min_free_mb"]:
        raise MemoryLow(f"available memory {a:.0f} MiB is below the limit {lim['min_free_mb']:.0f} MiB {where}".strip())
    if r is not None and r > lim["max_rss_mb"]:
        raise MemoryLow(f"this process uses {r:.0f} MiB, above the limit {lim['max_rss_mb']:.0f} MiB {where}".strip())
