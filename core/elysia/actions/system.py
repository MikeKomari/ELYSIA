"""Read-only system facts and the screen lock, through the Windows API (no extra packages, no LLM).

Each function returns plain data; the wording lives in orchestrator/quick.py.
"""
from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Battery:
    percent: int
    plugged_in: bool


@dataclass(frozen=True)
class Memory:
    used_percent: int
    used_gb: float
    total_gb: float


def battery() -> Battery | None:
    """None when there is no battery (a desktop) or it can't be read."""
    if sys.platform != "win32":
        return None

    class SystemPowerStatus(ctypes.Structure):
        _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                    ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                    ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]

    status = SystemPowerStatus()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):  # type: ignore[attr-defined]
        return None
    if status.BatteryFlag & 128 or status.BatteryLifePercent == 255:          # 128 = no system battery
        return None
    return Battery(int(status.BatteryLifePercent), status.ACLineStatus == 1)


def memory() -> Memory | None:
    if sys.platform != "win32":
        return None

    class MemoryStatusEx(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    status = MemoryStatusEx()
    status.dwLength = ctypes.sizeof(MemoryStatusEx)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):  # type: ignore[attr-defined]
        return None
    gb = 1024 ** 3
    total = status.ullTotalPhys / gb
    return Memory(int(status.dwMemoryLoad), round(total - status.ullAvailPhys / gb, 1), round(total, 1))


def lock_screen() -> bool:
    if sys.platform != "win32":
        return False
    return bool(ctypes.windll.user32.LockWorkStation())  # type: ignore[attr-defined]
