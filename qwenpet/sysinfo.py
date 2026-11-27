# -*- coding: utf-8 -*-
"""Windows 原生系统信息与音频电平监测（纯 ctypes，零第三方依赖）。"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import time
import uuid


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_byte),
        ("BatteryFlag", ctypes.c_byte),
        ("BatteryLifePercent", ctypes.c_byte),
        ("SystemStatusFlag", ctypes.c_byte),
        ("BatteryLifeTime", ctypes.c_ulong),
        ("BatteryFullLifeTime", ctypes.c_ulong),
    ]


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    def __init__(self, s: str):
        u = uuid.UUID(s)
        super().__init__(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))


def _get_cpu_times() -> tuple[int, int]:
    idle = ctypes.c_ulonglong()
    kernel = ctypes.c_ulonglong()
    user = ctypes.c_ulonglong()
    ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
    return idle.value, kernel.value + user.value


class SystemMonitor:
    """无阻塞采样 CPU / 内存 / 电量。"""

    def __init__(self):
        try:
            self._prev_idle, self._prev_tot = _get_cpu_times()
        except Exception:
            self._prev_idle, self._prev_tot = 0, 0

    def sample(self) -> dict:
        try:
            i2, t2 = _get_cpu_times()
            dt = max(1, t2 - self._prev_tot)
            di = max(0, i2 - self._prev_idle)
            self._prev_idle, self._prev_tot = i2, t2
            cpu = max(0.0, min(100.0, (1.0 - di / dt) * 100.0))

            mem = _MEMORYSTATUSEX()
            mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))
            used_gb = (mem.ullTotalPhys - mem.ullAvailPhys) / (1024 ** 3)
            tot_gb = mem.ullTotalPhys / (1024 ** 3)

            pwr = _SYSTEM_POWER_STATUS()
            ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(pwr))
            bat = None
            plugged = True
            if 0 <= pwr.BatteryLifePercent <= 100 and (pwr.BatteryFlag & 128) == 0:
                bat = int(pwr.BatteryLifePercent)
                plugged = pwr.ACLineStatus == 1

            return {
                "ok": True,
                "cpu": cpu,
                "mem_pct": int(mem.dwMemoryLoad),
                "used_gb": used_gb,
                "tot_gb": tot_gb,
                "bat": bat,
                "plugged": plugged,
            }
        except Exception:
            return {"ok": False}


def get_win_sys_status() -> str:
    try:
        i1, t1 = _get_cpu_times()
        time.sleep(0.08)
        i2, t2 = _get_cpu_times()
        dt = max(1, t2 - t1)
        di = max(0, i2 - i1)
        cpu = max(0.0, min(100.0, (1.0 - di / dt) * 100.0))

        mem = _MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))
        used_gb = (mem.ullTotalPhys - mem.ullAvailPhys) / (1024 ** 3)
        tot_gb = mem.ullTotalPhys / (1024 ** 3)

        pwr = _SYSTEM_POWER_STATUS()
        ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(pwr))
        bat_str = ""
        if 0 <= pwr.BatteryLifePercent <= 100 and (pwr.BatteryFlag & 128) == 0:
            chg = "⚡" if pwr.ACLineStatus == 1 else ""
            bat_str = f"\n电量 {pwr.BatteryLifePercent}%{chg}"

        return f"CPU {cpu:.0f}% · 内存 {mem.dwMemoryLoad}% ({used_gb:.1f}/{tot_gb:.0f}G){bat_str}"
    except Exception:
        return f"当前时间 {time.strftime('%H:%M')}"


def _vtbl(ptr, idx: int, restype, *argtypes):
    vt = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vt[idx])


class AudioPeakMonitor:
    """通过 Windows CoreAudio IAudioMeterInformation 实时读取系统输出音量峰值 [0..1]。"""

    def __init__(self):
        self._p_enum = None
        self._p_dev = None
        self._p_meter = None
        self._get_peak = None
        self._peak_arg = ctypes.c_float()
        self._init_com()

    def _init_com(self):
        try:
            ole32 = ctypes.windll.ole32
            ole32.CoInitialize(None)
            clsid_enum = _GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
            iid_enum = _GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
            iid_meter = _GUID("{C02216F6-8C67-4B5B-9D00-D008E73E0064}")

            p_enum = ctypes.c_void_p()
            hr = ole32.CoCreateInstance(ctypes.byref(clsid_enum), None, 1, ctypes.byref(iid_enum), ctypes.byref(p_enum))
            if hr != 0 or not p_enum.value:
                return

            get_ep = _vtbl(p_enum, 4, ctypes.c_long, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))
            p_dev = ctypes.c_void_p()
            if get_ep(p_enum, 0, 1, ctypes.byref(p_dev)) != 0 or not p_dev.value:
                return

            activate = _vtbl(p_dev, 3, ctypes.c_long, ctypes.POINTER(_GUID), wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
            p_meter = ctypes.c_void_p()
            if activate(p_dev, ctypes.byref(iid_meter), 23, None, ctypes.byref(p_meter)) != 0 or not p_meter.value:
                return

            self._p_enum = p_enum
            self._p_dev = p_dev
            self._p_meter = p_meter
            self._get_peak = _vtbl(p_meter, 3, ctypes.c_long, ctypes.POINTER(ctypes.c_float))
        except Exception:
            self._get_peak = None

    def get_peak(self) -> float:
        if self._get_peak is None:
            return 0.0
        try:
            hr = self._get_peak(self._p_meter, ctypes.byref(self._peak_arg))
            if hr == 0:
                return max(0.0, min(1.0, float(self._peak_arg.value)))
        except Exception:
            pass
        return 0.0
