# -*- coding: utf-8 -*-
"""
全局键盘敲击监听（Windows）。

实现方式：用 GetAsyncKeyState 轮询，而不是安装 WH_KEYBOARD_LL 系统钩子。
这样做的原因：
  · 不需要管理员权限，也不会被杀毒软件当成键盘记录器误报
  · 只读取「某个键自上次查询以来是否被按下过」这一个标志位，
    不记录按了什么键、不记录输入内容，隐私上更干净
  · 30ms 的轮询间隔对打字节奏足够灵敏，开销可以忽略

对外的信号只有一个 pressed(vk)，表示「有人敲了一下键盘」。
"""

import sys

from PyQt5.QtCore import QObject, QTimer, pyqtSignal

# 修饰键单独按下不算「打字」（比如只按一下 Shift / Ctrl）
_MODIFIERS = {
    0x10, 0x11, 0x12,        # Shift / Ctrl / Alt
    0x14, 0x5B, 0x5C, 0x5D,  # CapsLock / 左 Win / 右 Win / 菜单键
    0x90, 0x91,              # NumLock / ScrollLock
    0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5,   # 左右 Shift / Ctrl / Alt
}


def _typing_keys():
    """会被当成「敲键盘」的虚拟键码。"""
    keys = [0x08, 0x09, 0x0D, 0x1B, 0x20]          # Backspace Tab Enter Esc Space
    keys += list(range(0x21, 0x2F))                # 方向键 / Home / End / PgUp / PgDn / Insert / Delete
    keys += list(range(0x30, 0x3A))                # 0-9
    keys += list(range(0x41, 0x5B))                # A-Z
    keys += list(range(0x60, 0x70))                # 小键盘
    keys += list(range(0xBA, 0xC1))                # ; = , - . / `
    keys += list(range(0xDB, 0xE0))                # [ \ ] '
    keys.append(0xE2)                              # OEM102
    return [k for k in keys if k not in _MODIFIERS]


TYPING_VKS = _typing_keys()


class KeyWatcher(QObject):
    """敲键盘信号源。不可用的平台上会安静地什么都不做。"""

    pressed = pyqtSignal(int)

    def __init__(self, parent=None, interval_ms=30):
        super().__init__(parent)
        self.enabled = True
        self._user32 = None
        self._ok = False

        if sys.platform == "win32":
            try:
                import ctypes
                u = ctypes.windll.user32
                u.GetAsyncKeyState(0x41)      # 探一下，能用才认为可用
                self._user32 = u
                self._ok = True
            except Exception:
                self._user32 = None
                self._ok = False

        self.timer = QTimer(self)
        self.timer.setInterval(int(interval_ms))
        self.timer.timeout.connect(self._poll)

    # ---------------- 生命周期 ----------------
    def available(self):
        return self._ok

    def start(self):
        if not self._ok:
            return
        self._drain()          # 丢掉启动前残留的「按下过」标志
        self.timer.start()

    def stop(self):
        self.timer.stop()

    # ---------------- 内部 ----------------
    def _drain(self):
        for vk in TYPING_VKS:
            try:
                self._user32.GetAsyncKeyState(vk)
            except Exception:
                return

    def _poll(self):
        if not (self._ok and self.enabled):
            return
        try:
            for vk in TYPING_VKS:
                # 0x0001 = 自上次查询以来被按过；0x8000 = 当前仍按住
                if self._user32.GetAsyncKeyState(vk) & 0x0001:
                    self.pressed.emit(vk)
        except Exception:
            # 接口异常就永久停掉，别在后台反复报错
            self._ok = False
            self.timer.stop()
