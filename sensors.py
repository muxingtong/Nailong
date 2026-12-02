# -*- coding: utf-8 -*-
"""
环境感知模块（Windows）。

只做只读查询，不修改系统状态、不联网、不读取输入内容：
  · idle_seconds()  —— 用户已经多久没碰键鼠（GetLastInputInfo）
  · battery()       —— 电池电量与是否在充电（GetSystemPowerStatus）
  · time_of_day()   —— 按当前钟点归类为 清晨/上午/中午/下午/傍晚/深夜
  · work_seconds()  —— 本进程启动以来累计的运行秒数（用于久坐提醒）

所有接口在非 Windows 平台或调用失败时都会安静地返回 None，
调用方据此跳过对应功能，不影响桌宠本体运行。
"""

import sys
import time

_IS_WIN = sys.platform == "win32"

if _IS_WIN:
    import ctypes
    from ctypes import wintypes

    class _LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT),
                    ("dwTime", wintypes.DWORD)]

    class _SYSTEM_POWER_STATUS(ctypes.Structure):
        _fields_ = [("ACLineStatus", wintypes.BYTE),
                    ("BatteryFlag", wintypes.BYTE),
                    ("BatteryLifePercent", wintypes.BYTE),
                    ("SystemStatusFlag", wintypes.BYTE),
                    ("BatteryLifeTime", wintypes.DWORD),
                    ("BatteryFullLifeTime", wintypes.DWORD)]


def idle_seconds():
    """用户距离上一次键鼠操作过了多少秒。失败返回 None。"""
    if not _IS_WIN:
        return None
    try:
        info = _LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(info)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        now = ctypes.windll.kernel32.GetTickCount()
        delta = (now - info.dwTime) & 0xFFFFFFFF
        # 系统运行超过 49 天会回绕，这里用 32 位无符号差值已经处理
        return delta / 1000.0
    except Exception:
        return None


def battery():
    """
    返回 dict(percent, charging, no_battery) 或 None。

    percent  —— 0..100，未知时为 None
    charging —— True/False/None
    no_battery —— 台式机（没有电池）时为 True
    """
    if not _IS_WIN:
        return None
    try:
        st = _SYSTEM_POWER_STATUS()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
            return None
        # BatteryFlag 128 = 无电池
        no_batt = bool(st.BatteryFlag & 128)
        pct = st.BatteryLifePercent
        if pct == 255:
            pct = None
        ac = st.ACLineStatus
        charging = None
        if ac == 1:
            charging = True
        elif ac == 0:
            charging = False
        return dict(percent=pct, charging=charging, no_battery=no_batt)
    except Exception:
        return None


def time_of_day(now=None):
    """按钟点返回时段名：dawn/morning/noon/afternoon/evening/night。"""
    h = (now or time.localtime()).tm_hour
    if 5 <= h < 8:
        return "dawn"
    if 8 <= h < 11:
        return "morning"
    if 11 <= h < 13:
        return "noon"
    if 13 <= h < 17:
        return "afternoon"
    if 17 <= h < 22:
        return "evening"
    return "night"


TIME_LABEL = {
    "dawn": "清晨",
    "morning": "上午",
    "noon": "中午",
    "afternoon": "下午",
    "evening": "傍晚",
    "night": "深夜",
}

# 各时段开场白（只在程序启动时说一次，避免刷屏）
TIME_GREETING = {
    "dawn": ["这么早就起来啦，天刚亮呢～", "早安！清晨的空气最好啦～"],
    "morning": ["早上好～今天也要元气满满哦！", "上午好，先喝口水吧～"],
    "noon": ["中午啦，记得吃饭哦！", "该吃午饭咯，别只顾着忙～"],
    "afternoon": ["下午好，来点小零食？", "下午容易犯困，站起来动一动吧～"],
    "evening": ["傍晚啦，今天辛苦啦～", "天色暗了，记得开灯哦～"],
    "night": ["这么晚还没睡呀…注意身体！", "夜深了，早点休息好不好？"],
}


class Uptime(object):
    """记录本进程已运行多久，供久坐提醒使用。"""

    def __init__(self):
        self.start = time.time()

    def seconds(self):
        return time.time() - self.start

    def minutes(self):
        return self.seconds() / 60.0
