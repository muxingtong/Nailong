"""
Windows 桌面宠物 —— 奶龙 / 奶蛋 双形象

功能总览
  · 透明无边框置顶窗口，形象使用官方/原版透明立绘
  · 左键拖拽搬家，松手自由落体并轻微弹跳；地面有柔和影子
  · 分区互动：摸头 → 眯眼笑 + 冒爱心；戳身体 → 弹一下；戳脚 → 跳起来
  · 敲键盘时跟着一起弹跳、左右摇晃，越敲越兴奋
  · 随机走动、呼吸、眨眼、发呆、犯困、伸懒腰、打哈欠
  · 鼠标靠近时会转头看向鼠标；可选「跟随鼠标」
  · 亲密度系统：互动累积好感，等级越高台词越亲昵
  · 喂食 / 陪玩 / 摸头 快捷动作，气泡逐字显示
  · 时间感知：按时段打招呼；久坐提醒；离开自动打瞌睡；低电量提醒
  · 右键菜单：换形象 / 大小 / 透明度 / 置顶 / 走动 / 跟随鼠标 / 跟随键盘
                / 动作 / 说句话 / 陪伴统计 / 回到任务栏 / 隐藏 / 退出
  · 系统托盘常驻，配置自动保存，单实例保护
"""

import json
import math
import os
import random
import subprocess
import sys
import time

from PyQt5.QtCore import (QEasingCurve, QElapsedTimer, QPoint, QPointF,
                          QPropertyAnimation, QRect, QRectF, QSize, Qt,
                          QThread, QTimer, pyqtSignal)
from PyQt5.QtGui import (QColor, QCursor, QFont, QFontMetrics, QIcon,
                         QLinearGradient, QPainter, QPainterPath, QPen,
                         QRadialGradient)
from PyQt5.QtWidgets import (QAction, QActionGroup, QApplication, QMenu,
                             QMessageBox, QSystemTrayIcon, QWidget)

import characters as CH
import keywatch
import sensors
import updater
try:
    from version import __version__ as APP_VERSION
except Exception:
    APP_VERSION = "0.0.0"

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")

DEFAULT_CONFIG = {
    "character": "dragon",
    "scale": 1.0,
    "opacity": 1.0,
    "always_on_top": True,
    "wander": True,
    "follow_mouse": False,
    "react_keys": True,
    "sit_reminder": True,
    "pos_x": None,
    "pos_y": None,
    "say_sound": True,
    "affinity": 0,          # 亲密度点数
    "pet_count": 0,         # 累计摸头次数
    "total_seconds": 0,     # 累计陪伴秒数
    "warp": True,           # 网格形变（关节动画）
    "auto_update": True,    # 后台自动检查更新
    "last_update_check": 0,  # 上次检查更新时间戳（秒）
}

# --------------------------------------------------------------------------- #
# 台词库
# --------------------------------------------------------------------------- #
LINES = {
    "dragon": [
        "我是奶龙～",
        "我的大肚肚，真的很酷酷！",
        "今天也要元气满满哦！",
        "陪我玩一会儿嘛～",
        "摸鱼时间到啦！",
        "你辛苦啦，喝口水吧～",
        "嘿嘿，被你发现啦！",
        "别忘了站起来活动一下～",
        "奶龙最喜欢你啦！",
        "肚肚饿了…有吃的吗？",
    ],
    "egg": [
        "我是奶蛋～",
        "咕噜咕噜…",
        "蛋蛋今天也很圆哦！",
        "要一起晒太阳吗？",
        "悄悄告诉你：我快孵出来啦！",
        "你眨眨眼，我也眨眨眼～",
        "别熬夜啦，早点休息！",
        "嘿咻…我滚过来了！",
        "我是奶式家族的一员哦～",
    ],
}

# 摸头反应，按亲密度分档
PET_LINES = {
    0: ["唔…好舒服～", "嘿嘿，再摸摸嘛！", "头好痒…不过我喜欢！"],
    1: ["最喜欢你摸我头啦！", "唔～今天的摸摸特别温柔", "这样摸下去我会睡着的…"],
    2: ["你一摸我就知道你回来啦！", "唔…这是今天的第几次啦？", "被摸头真好，嘿嘿"],
    3: ["只有你可以这样摸我哦～", "唔…好想一直这样待着", "你手好暖呀…"],
}

FEED_LINES = {
    "dragon": ["哇！好吃的！谢谢！", "咕噜…肚肚满足了～", "这个我最喜欢啦！", "还要还要！"],
    "egg": ["咕嘟…好饱～", "谢谢投喂！蛋蛋充满能量啦", "嗯…味道不错哦", "再来一个嘛～"],
}

PLAY_LINES = ["嘿咻！好开心！", "再来一次！", "我们是最佳搭档～", "玩得我头都晕啦！"]
WAKE_LINES = ["咦？你回来啦！", "啊…我睡着了吗？", "欢迎回来～"]
LOW_BATTERY_LINES = ["电量有点低啦，记得插上电源哦～", "快没电了…你也别太累呀"]

TYPING_LINES = [
    "噼里啪啦…好快呀！",
    "我跟着你的节奏跳舞～",
    "手速真快，佩服佩服！",
    "敲累了就喝口水吧～",
    "咚咚咚…我也有节奏感！",
    "哇，你打字好好听！",
]

# ---- 甩出去 ----
THROW_LINES = [
    "哇——我要飞起来啦！",
    "飞呀飞呀！",
    "啊啊啊慢一点！",
    "看我空中转体三周半！",
    "放我下来呀～",
    "咻——！",
]

# ---- 挠痒痒 ----
TICKLE_LINES = [
    "哈哈哈别挠啦！",
    "痒痒痒——受不了啦！",
    "咯咯咯…住手呀！",
    "再挠我就跳起来了！",
    "哈哈哈哈我笑到没力气了…",
    "那里不行！太痒啦！",
]

# ---- 连点过头 ----
DIZZY_LINES = [
    "别、别点啦…我头晕…",
    "眼冒金星了…",
    "转…转圈圈…",
    "让我缓一缓…",
    "你要把我点穿了！",
]

# ---- 悬停太久 / 躲闪 ----
STARE_LINES = [
    "你…一直盯着我看干嘛？",
    "我脸上有东西吗？",
    "别看了，会害羞的…",
    "看够了吗？嘿嘿",
]
FLINCH_LINES = [
    "哇！吓我一跳！",
    "哎哟！",
    "别突然靠这么近啦！",
    "咦！",
]

# ---- 自娱动作 ----
ROLL_LINES = ["打个滚～", "滚来滚去真舒服！", "看我滚成一团！"]
SPIN_LINES = ["转圈圈！", "原地转三圈～", "看我的舞步！"]
SCRATCH_LINES = ["这里有点痒…", "挠挠～", "嗯…舒服了"]
PEEK_LINES = ["咦，那边有什么？", "让我看看～", "有什么好玩的吗？"]

# ---- 点眼睛 ----
EYE_LINES = ["哎呀！别戳眼睛！", "眼睛眼睛！", "哎哟，我的眼睛～", "看不清啦！"]



GREETINGS = ["你好呀～", "我回来啦！", "换好衣服啦！"]

# 亲密度等级：(所需点数, 称呼, 心里话)
AFFINITY_LEVELS = [
    (0, "初次见面", "有点害羞"),
    (50, "有点熟了", "开始依赖你"),
    (150, "好朋友", "会主动撒娇"),
    (350, "亲密伙伴", "很在意你的情绪"),
    (700, "形影不离", "把你当成全世界"),
    (1200, "命中注定", "没有你就不行"),
]


def affinity_level(points):
    """返回 (等级序号 0..5, 称呼, 心里话, 到下一级进度 0..1)。"""
    lv = 0
    for i, (need, _n, _d) in enumerate(AFFINITY_LEVELS):
        if points >= need:
            lv = i
    need, name, desc = AFFINITY_LEVELS[lv]
    if lv + 1 < len(AFFINITY_LEVELS):
        nxt = AFFINITY_LEVELS[lv + 1][0]
        prog = (points - need) / float(max(1, nxt - need))
        prog = max(0.0, min(1.0, prog))
    else:
        prog = 1.0
    return lv, name, desc, prog


def fmt_duration(sec):
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h:
        return "%d 小时 %d 分" % (h, m)
    if m:
        return "%d 分 %d 秒" % (m, s)
    return "%d 秒" % s


# --------------------------------------------------------------------------- #
# 气泡对话框（逐字显示）
# --------------------------------------------------------------------------- #
class SpeechBubble(QWidget):
    """跟随宠物的小气泡，逐字浮现后自动隐藏。"""

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool |
                         Qt.WindowStaysOnTopHint | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.text = ""
        self.shown = ""
        self.lines = []
        self.font = QFont("Microsoft YaHei", 10)
        self.font.setLetterSpacing(QFont.AbsoluteSpacing, 0.3)
        self.pad_x, self.pad_y = 15, 10
        self.tail = 9
        self.tail_dx = 0.0          # 尖角相对气泡左边缘的位置，由 place_bubble 设定
        self.max_w = 286

        self.reveal_timer = QTimer(self)
        self.reveal_timer.setInterval(34)
        self.reveal_timer.timeout.connect(self._reveal_step)

        # 淡入淡出：气泡不要硬邦邦地出现/消失
        self.fade_in = QPropertyAnimation(self, b"windowOpacity", self)
        self.fade_in.setDuration(150)
        self.fade_in.setStartValue(0.0)
        self.fade_in.setEndValue(1.0)
        self.fade_in.setEasingCurve(QEasingCurve.OutCubic)

        self.fade_out = QPropertyAnimation(self, b"windowOpacity", self)
        self.fade_out.setDuration(200)
        self.fade_out.setStartValue(1.0)
        self.fade_out.setEndValue(0.0)
        self.fade_out.setEasingCurve(QEasingCurve.InCubic)
        self.fade_out.finished.connect(self._after_fade_out)

        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.timeout.connect(self.fade_out_now)

    def _wrap(self, text):
        """按 max_w 手动折行，返回行列表。

        为什么要自己折行而不是交给 Qt 的 TextWordWrap：
        逐字显示时字符串在变长，自动折行会不停重排，看起来文字在跳。
        先按全文算好每一行，再按行逐字揭示，版面就完全稳定了。
        """
        fm = QFontMetrics(self.font)
        avail = self.max_w - self.pad_x * 2
        lines = []
        cur = ""
        i = 0
        n = len(text)
        while i < n:
            ch = text[i]
            # 英文单词整体不拆开
            if ch.isascii() and ch.isalnum():
                j = i
                while j < n and text[j].isascii() and (text[j].isalnum() or text[j] in "-_'"):
                    j += 1
                token = text[i:j]
            else:
                token = ch
                j = i + 1
            if cur and fm.horizontalAdvance(cur + token) > avail:
                lines.append(cur)
                cur = "" if token.strip() == "" else token
            else:
                cur += token
            i = j
        if cur:
            lines.append(cur)
        return lines or [""]

    def measure(self, text=None):
        """返回 (宽, 高)，宽按最长一行，高按行数。"""
        fm = QFontMetrics(self.font)
        t = self.text if text is None else text
        lines = self._wrap(t)
        widest = max(fm.horizontalAdvance(ln) for ln in lines) if lines else 0
        w = max(58, min(self.max_w, widest + self.pad_x * 2))
        h = fm.lineSpacing() * len(lines) + self.pad_y * 2
        return int(w), int(h)

    def say(self, text, msec=2600):
        self.text = text
        self.shown = ""
        self.lines = self._wrap(text)
        w, h = self.measure()          # 按全文预留宽度，避免逐字撑开跳动
        self.resize(int(w), int(h + self.tail))
        self.setWindowOpacity(0.0)
        self.update()
        self.show()
        self.raise_()
        self.fade_out.stop()
        self.fade_in.stop()
        self.fade_in.start()
        self.reveal_timer.start()
        self.hide_timer.start(msec)

    def fade_out_now(self):
        if not self.isVisible():
            return
        self.reveal_timer.stop()
        self.fade_out.stop()
        self.fade_out.start()

    def _after_fade_out(self):
        self.hide()
        self.setWindowOpacity(1.0)

    def _reveal_step(self):
        if len(self.shown) >= len(self.text):
            self.reveal_timer.stop()
            return
        self.shown = self.text[:len(self.shown) + 1]
        self.update()

    def _shape(self):
        """气泡轮廓：圆角矩形 + 尖角，做一次布尔合并。

        以前是把矩形和三角分开画，描边会在接缝处留下一道印子；
        合并成一条路径后，描边是连续的一整圈，尖角根部也有圆润过渡。
        """
        w = float(self.width())
        h = float(self.height() - self.tail)
        x0, y0 = 1.6, 1.6
        x1, y1 = w - 1.6, h - 1.6
        r = 13.0

        body = QPainterPath()
        body.addRoundedRect(QRectF(x0, y0, x1 - x0, y1 - y0), r, r)

        tx = max(x0 + r + 10.0, min(x1 - r - 10.0, float(self.tail_dx)))
        tip_y = h + self.tail - 1.6
        hw = 8.6                     # 尖角根部半宽
        tail = QPainterPath()
        tail.moveTo(tx - hw, y1 - 0.4)
        # 两侧用三次贝塞尔收进尖点，根部自然融进底边
        tail.cubicTo(tx - hw * 0.62, y1 + self.tail * 0.42,
                     tx - 3.0, tip_y - 0.6, tx, tip_y)
        tail.cubicTo(tx + 3.0, tip_y - 0.6,
                     tx + hw * 0.62, y1 + self.tail * 0.42, tx + hw, y1 - 0.4)
        tail.closeSubpath()

        path = body.united(tail)
        return path, tx

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)

        w = self.width()
        h = self.height() - self.tail
        shape, tx = self._shape()

        # 三层递减阴影：越远越淡，边缘更接近真实的软阴影
        p.setPen(Qt.NoPen)
        for dy, alpha in ((5.0, 10), (3.2, 15), (1.6, 21)):
            p.setBrush(QColor(120, 92, 40, alpha))
            p.drawPath(shape.translated(0, dy))

        # 奶白渐变底
        g = QLinearGradient(0, 0, 0, h)
        g.setColorAt(0.0, QColor(255, 255, 253, 252))
        g.setColorAt(0.62, QColor(255, 251, 240, 252))
        g.setColorAt(1.0, QColor(255, 247, 228, 252))
        p.setBrush(g)
        p.setPen(QPen(QColor(255, 198, 96, 205), 1.4))
        p.drawPath(shape)

        # 顶部高光：用一条比气泡窄的内描边，模拟上缘受光
        hl = QPainterPath()
        hl.addRoundedRect(QRectF(4.0, 3.0, w - 8.0, max(6.0, h * 0.40)), 10, 10)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 105))
        p.drawPath(hl)

        p.setFont(self.font)
        p.setPen(QColor("#4A3A2C"))
        # 按预先算好的行逐行绘制，逐字揭示时版面不跳动
        fm = QFontMetrics(self.font)
        avail = w - self.pad_x * 2
        total = len(self.shown)
        ls = fm.lineSpacing()
        ty = self.pad_y
        for ln in self.lines:
            if total <= 0:
                break
            part = ln[:total]
            total -= len(ln)
            if part:
                p.drawText(QRectF(self.pad_x, ty, avail, ls),
                           Qt.AlignLeft | Qt.AlignVCenter, part)
            ty += ls


# --------------------------------------------------------------------------- #
# 自动更新
# --------------------------------------------------------------------------- #
class UpdateWorker(QThread):
    """在后台线程里做网络请求，避免卡住界面（检查/下载都可能要几秒）。"""

    checked = pyqtSignal(dict)      # 检查结果
    updated = pyqtSignal(dict)      # 下载并应用完成
    failed = pyqtSignal(str)        # 出错（人类可读的中文原因）

    def __init__(self, base_dir, mode="check", remote=None, parent=None):
        super().__init__(parent)
        self.base_dir = base_dir
        self.mode = mode            # "check" | "apply"
        self.remote = remote

    def run(self):
        try:
            if self.mode == "check":
                res = updater.check(self.base_dir)
                self.checked.emit(res)
            else:
                res = updater.download_and_apply(self.base_dir, self.remote)
                self.updated.emit(res)
        except updater.UpdateError as e:
            self.failed.emit(str(e))
        except Exception as e:                       # 兜底，别让线程崩掉整个程序
            self.failed.emit("更新出错：%s" % (e,))


# --------------------------------------------------------------------------- #
# 陪伴统计卡片
# --------------------------------------------------------------------------- #
class StatsCard(QWidget):
    """一张小卡片，展示陪伴时长 / 摸头次数 / 亲密度进度条。"""

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool |
                         Qt.WindowStaysOnTopHint | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.data = {}
        self.resize(258, 176)
        self.t = 0.0
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self._tick)

    def _tick(self):
        self.t += 0.04
        self.update()

    def show_data(self, data, msec=6000):
        self.data = dict(data)
        self.t = 0.0
        self.update()
        self.show()
        self.raise_()
        self.timer.start()
        QTimer.singleShot(msec, self.hide)

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    def paintEvent(self, _):
        d = self.data
        if not d:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)

        w, h = self.width(), self.height()
        body = QPainterPath()
        body.addRoundedRect(QRectF(1.6, 1.6, w - 3.2, h - 3.2), 15, 15)

        # 三层递减阴影，比单层更像真实的悬浮卡片
        p.setPen(Qt.NoPen)
        for dy, alpha in ((4.6, 10), (3.0, 15), (1.5, 20)):
            p.setBrush(QColor(120, 92, 40, alpha))
            p.drawPath(body.translated(0, dy))

        g = QLinearGradient(0, 0, 0, h)
        g.setColorAt(0.0, QColor(255, 255, 252, 252))
        g.setColorAt(0.60, QColor(255, 250, 238, 252))
        g.setColorAt(1.0, QColor(255, 244, 223, 252))
        p.setBrush(g)
        p.setPen(QPen(QColor(255, 198, 96, 208), 1.4))
        p.drawPath(body)

        # 标题
        f_title = QFont("Microsoft YaHei", 11, QFont.Bold)
        p.setFont(f_title)
        p.setPen(QColor("#C98A22"))
        p.drawText(QRectF(16, 12, w - 32, 22), Qt.AlignLeft | Qt.AlignVCenter,
                   "陪伴记录")

        # 右上角等级徽章
        lv = int(d.get("lv", 0))
        badge = "%s" % d.get("level_name", "")
        f_small = QFont("Microsoft YaHei", 9)
        p.setFont(f_small)
        bw = QFontMetrics(f_small).horizontalAdvance(badge) + 16
        bx = w - 16 - bw
        badge_rect = QRectF(bx, 11, bw, 21)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 214, 140))
        p.drawRoundedRect(badge_rect, 10.5, 10.5)
        p.setPen(QColor("#8A5A12"))
        p.drawText(badge_rect, Qt.AlignCenter, badge)

        # 亲密度进度条
        bar_x, bar_y = 16.0, 52.0
        bar_w = w - 32.0
        bar_h = 9.0
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(246, 228, 196))
        p.drawRoundedRect(QRectF(bar_x, bar_y, bar_w, bar_h), 4.5, 4.5)

        prog = max(0.0, min(1.0, float(d.get("progress", 0.0))))
        # 出现时让进度条从小长到大，有点动感
        ease = min(1.0, self.t / 0.45)
        ease = 1.0 - (1.0 - ease) ** 3
        fill = bar_w * prog * ease
        if fill > 1.5:
            gb = QLinearGradient(bar_x, 0, bar_x + bar_w, 0)
            gb.setColorAt(0.0, QColor(255, 196, 92))
            gb.setColorAt(1.0, QColor(255, 132, 108))
            p.setBrush(gb)
            p.drawRoundedRect(QRectF(bar_x, bar_y, fill, bar_h), 4.5, 4.5)
            # 顶部一道高光，让进度条看起来是圆的、有厚度
            if fill > 4:
                p.setBrush(QColor(255, 255, 255, 96))
                p.drawRoundedRect(
                    QRectF(bar_x + 1.2, bar_y + 1.0, max(1.0, fill - 2.4), bar_h * 0.40),
                    2.0, 2.0)

        p.setFont(f_small)
        p.setPen(QColor("#9A8468"))
        p.drawText(QRectF(bar_x, bar_y + 11, bar_w, 16),
                   Qt.AlignLeft | Qt.AlignVCenter,
                   "亲密度 %d" % int(d.get("points", 0)))
        p.drawText(QRectF(bar_x, bar_y + 11, bar_w, 16),
                   Qt.AlignRight | Qt.AlignVCenter,
                   "%d%%" % int(prog * 100))

        # 一条极淡的分隔线，把进度条和明细分开
        p.setPen(QPen(QColor(240, 226, 200, 200), 1))
        p.drawLine(QPointF(16, 78.5), QPointF(w - 16, 78.5))

        # 三行小统计
        f_row = QFont("Microsoft YaHei", 10)
        p.setFont(f_row)
        rows = [("陪伴", d.get("total", "—")),
                ("摸头", "%d 次" % int(d.get("pets", 0))),
                ("心里话", d.get("desc", ""))]
        y = 86.0
        for label, val in rows:
            p.setPen(QColor("#B09A7C"))
            p.drawText(QRectF(16, y, 46, 22), Qt.AlignLeft | Qt.AlignVCenter, label)
            p.setPen(QColor("#4A3A2C"))
            p.drawText(QRectF(62, y, w - 78, 22),
                       Qt.AlignLeft | Qt.AlignVCenter, str(val))
            y += 24.0


# --------------------------------------------------------------------------- #
# 宠物窗口
# --------------------------------------------------------------------------- #
class PetWindow(QWidget):

    def __init__(self, cfg):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool)
        self.cfg = cfg
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setCursor(Qt.OpenHandCursor)
        self.setMouseTracking(True)
        self.setWindowTitle("桌宠")
        self.apply_flags()
        self.setWindowOpacity(float(cfg.get("opacity", 1.0)))

        self.bubble = SpeechBubble()
        self.stats_card = StatsCard()

        # ---- 动画状态 ----
        self.t = 0.0
        self.blink = 0.0
        self.blink_t = 0.0
        self.blink_dur = 0.16
        self.blink_peak = 1.0
        self.blink_again = 0
        self.next_blink = 2.5
        self.mood = "idle"
        self.mood_timer = 0.0
        self.idle_time = 0.0
        self.look = 0.0
        self.look_target = 0.0

        # ---- 一次性小动作 ----
        self.stretch = 0.0
        self.stretch_t = 0.0
        self.yawn = 0.0
        self.yawn_t = 0.0
        self.hearts = 0.0
        self.smile = 0.0
        self.smile_t = 0.0
        self.eat_t = 0.0
        self.hover = 0.0             # 鼠标悬停时的柔光强度 0..1
        self.drag_tilt = 0.0         # 拖动时的惯性倾斜（度）
        self.drag_vx = 0.0           # 拖动横向速度，用于算惯性
        self.drag_vy = 0.0           # 拖动纵向速度，用于「甩出去」
        self.drag_tilt_vel = 0.0     # 倾斜弹簧速度（二阶，松手后会回摆）

        # ---- 平滑过渡状态（避免情绪切换时动作突跳） ----
        self.bob_smooth = 0.0        # 平滑后的上下起伏
        self.sway = 0.0              # 走路时的左右摇摆（度）
        self.walk_phase = 0.0        # 走路步伐相位（频率随速度变化）
        self.sleep_sink = 0.0        # 睡着时身体瘫软下坠 0..1
        self.crouch = 0.0            # 起跳前的预蹲 0..1
        self.crouch_t = 0.0
        self.crouch_dur = 0.0
        self.pending_jump = None     # 预蹲结束后要施加的初速度

        # ---- 位置与物理 ----
        self.vy = 0.0
        self.on_ground = True
        self.bounce = 0.0
        self.bounce_amp = 0.0
        self.bounce_t = 1.0
        self.walk_dir = 0
        self.walk_left = 0.0
        self.walk_speed = 0.0
        self.dust = []               # 落地扬尘微粒 [{x,y,vx,vy,life,age,r}]
        self.ripple_on = False       # 落地冲击波是否在播
        self.ripple_t = 0.0
        self.ripple_amp = 0.0
        self.ripple_dur = 0.42

        # ---- 甩出去（抛出飞行 + 撞墙反弹） ----
        self.air_vx = 0.0            # 飞行横向速度（px/s）
        self.slide_vx = 0.0          # 落地后的滑行速度
        self.air_spin = 0.0          # 飞行时的自转角（度）
        self.air_spin_v = 0.0        # 自转角速度（度/s）
        self.throw_flash = 0.0       # 甩出去瞬间的「哇哦」表情强度 0..1
        self.bounce_left = 0         # 还能再弹几次（防无限弹跳）

        # ---- 挠痒痒（鼠标在身上快速来回划） ----
        self.tickle_heat = 0.0       # 0..1，越高扭得越厉害
        self.tickle_wiggle = 0.0     # 当前扭动位移
        self.tickle_dir = 0          # 上一次横向方向
        self.tickle_last_x = None
        self.tickle_cool = 0.0       # 台词冷却
        self.tickle_reversals = 0    # 方向反转计数
        self.tickle_win = 0.0        # 统计窗口

        # ---- 连点过头 → 晕眩 ----
        self.click_stamps = []       # 最近点击时间戳
        self.dizzy = 0.0             # 晕眩强度 0..1
        self.dizzy_t = 0.0
        self.stars = []              # 头顶绕转的小星星

        # ---- 鼠标感知 / 拟人小反应 ----
        self.hover_time = 0.0        # 连续悬停秒数
        self.flinch = 0.0            # 躲闪强度 0..1
        self.flinch_dir = 0
        self.last_mouse = None
        self.cover_eyes = 0.0        # 捂眼睛 0..1
        self.cover_t = 0.0
        self.hang = 0.0              # 被拎到顶部悬挂 0..1
        self.shiver = 0.0            # 抖动位移（抓痒/冷）

        # ---- 自娱小动作（打滚 / 转圈 / 抓痒 / 探头） ----
        self.roll = 0.0              # 打滚旋转角（度）
        self.roll_t = 0.0
        self.roll_dir = 1
        self.spin = 0.0              # 原地转圈
        self.spin_t = 0.0
        self.scratch = 0.0           # 抓痒 0..1
        self.scratch_t = 0.0
        self.peek = 0.0              # 探头张望 0..1
        self.peek_t = 0.0
        self.peek_dir = 1

        # ---- 网格形变（warp.py）：给平面立绘造出「关节」 ----
        # 目标值由 update_warp() 每帧算，实际值走指数平滑，避免突跳。
        self.w_head = 0.0            # 歪头 -1..1
        self.w_belly = 0.0           # 肚子鼓起 -1..1
        self.w_tail = 0.0            # 尾巴摆动 -1..1
        self.w_arm_l = 0.0           # 左前爪 -1..1
        self.w_arm_r = 0.0           # 右前爪 -1..1
        self.w_cheek = 0.0           # 脸颊鼓起 0..1
        self.w_head_s = 0.0          # 平滑后的实际值
        self.w_belly_s = 0.0
        self.w_tail_s = 0.0
        self.w_arm_l_s = 0.0
        self.w_arm_r_s = 0.0
        self.w_cheek_s = 0.0
        self.warp_on = self.cfg.get("warp", True)   # 总开关（菜单可关）


        # ---- 敲键盘反应 ----
        self.key_hit = 0.0
        self.key_heat = 0.0
        self.key_side = 1
        self.key_count = 0
        self.key_quiet = 0.0
        self.key_tilt = 0.0
        self.key_lift = 0.0
        self.key_wave = 0.0
        self.say_cool = 0.0

        self.watcher = keywatch.KeyWatcher(self)
        self.watcher.pressed.connect(self.on_key_press)
        if self.cfg.get("react_keys", True):
            self.watcher.start()

        # ---- 环境感知 ----
        self.sit_timer = 0.0
        self.batt_timer = 0.0
        self.batt_warned = False
        self.user_was_away = False
        self.idle_check = 0.0
        self.awake_time = 0.0        # 启动后已运行秒数，用于离开检测的保护期

        # ---- 交互 ----
        self.dragging = False
        self.drag_offset = QPoint()
        self.press_pos = QPoint()
        self.moved = False
        self.click_timer = QTimer(self)
        self.click_timer.setSingleShot(True)
        self.click_timer.timeout.connect(self.on_single_click)
        self.press_zone = "body"

        self.scale = float(cfg.get("scale", 1.0))
        self.resize(self.size_for_scale())

        # ---- 计时器 ----
        # 用真实经过时间做步进：系统卡一下动画不会整体变慢；
        # 16ms ≈ 60fps，比原来的 30fps 顺滑得多（低负载时 Qt 会自动合并重绘）
        self.clock = QElapsedTimer()
        self.clock.start()
        self.last_tick = 0
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)

        self.think_timer = QTimer(self)
        self.think_timer.setSingleShot(True)
        self.think_timer.timeout.connect(self.random_action)

        self.save_timer = QTimer(self)
        self.save_timer.timeout.connect(self.save_config)
        self.save_timer.start(30000)      # 半分钟落盘一次，防意外丢失

        # ---- 自动更新 ----
        self.upd_worker = None
        self.upd_state = "idle"       # idle / checking / available / updating
        self.remote_version = None
        self.upd_timer = QTimer(self)
        self.upd_timer.timeout.connect(self.auto_check_update)
        self.upd_timer.start(6 * 60 * 60 * 1000)   # 每 6 小时查一次

    # ---------------- 基础 ----------------
    def apply_flags(self):
        flags = Qt.FramelessWindowHint | Qt.Tool
        if self.cfg.get("always_on_top", True):
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)

    def size_for_scale(self):
        s = CH.DESIGN_W / CH.DESIGN_H
        h = int(CH.DESIGN_H * self.scale)
        return QSize(int(h * s), h)

    def ground_y(self):
        scr = QApplication.screenAt(self.frameGeometry().center()) or \
            QApplication.primaryScreen()
        geo = scr.availableGeometry()
        return geo.bottom() - self.height() + 1

    # ---------------- 主循环 ----------------
    def tick(self):
        # 真实经过时间作为步长；限幅防止卡顿后一帧跳太远
        now = self.clock.elapsed()
        dt = (now - self.last_tick) / 1000.0
        self.last_tick = now
        dt = min(max(dt, 0.001), 0.05)

        self.t += dt
        self.cfg["total_seconds"] = self.cfg.get("total_seconds", 0) + dt

        self.update_blink(dt)
        self.update_mood(dt)
        self.update_physics(dt)
        self.update_walk(dt)
        self.update_key_reaction(dt)
        self.update_gestures(dt)
        self.update_reactions(dt)
        self.update_mouse_awareness(dt)
        self.update_sensors(dt)
        self.update_smoothing(dt)
        self.update_warp(dt)

        if self.bubble.isVisible():
            self.place_bubble()

        self.update()

    def update_warp(self, dt):
        """把当前状态翻译成各「关节」的角度，再平滑到实际值。

        这是让平面立绘看起来有骨骼的关键一步：所有动作都先算成 -1..1 的
        目标值，再统一做指数平滑，避免情绪切换时关节突跳。

        映射原则：
          · 呼吸      → 肚子微微起伏（比整体缩放更像在喘气）
          · 走路      → 身体左右摆、尾巴甩、两只爪子交替前后
          · 敲键盘    → 两只爪子跟着节奏上下敲
          · 挠痒      → 整个人扭，尾巴甩得厉害
          · 晕眩      → 头歪着打转
          · 害羞/开心 → 脸颊鼓、头微微低
          · 睡觉      → 全部归零，只留一点呼吸
        """
        if not self.warp_on:
            self.w_head = self.w_belly = self.w_tail = 0.0
            self.w_arm_l = self.w_arm_r = self.w_cheek = 0.0
            k = 1.0 - math.exp(-10.0 * dt)
            self.w_head_s += (0.0 - self.w_head_s) * k
            self.w_belly_s += (0.0 - self.w_belly_s) * k
            self.w_tail_s += (0.0 - self.w_tail_s) * k
            self.w_arm_l_s += (0.0 - self.w_arm_l_s) * k
            self.w_arm_r_s += (0.0 - self.w_arm_r_s) * k
            self.w_cheek_s += (0.0 - self.w_cheek_s) * k
            return

        t = self.t
        head = 0.0
        belly = 0.0
        tail = 0.0
        arm_l = 0.0
        arm_r = 0.0
        cheek = 0.0

        # ---- 呼吸：肚子轻轻起伏（负=吸气时略收，正=呼气时略鼓）----
        breath_phase = math.sin(t * 2.05 * math.pi)
        belly += breath_phase * 0.20

        # ---- 走路：身体左右摆，尾巴甩，爪子交替 ----
        if self.mood == "walk" and self.on_ground and not self.dragging:
            ph = self.walk_phase
            head += math.sin(ph) * 0.16
            tail += math.sin(ph * 0.5 + 0.6) * 0.55
            arm_l += math.sin(ph) * 0.45
            arm_r += math.sin(ph + math.pi) * 0.45
            belly += math.sin(ph * 2.0) * 0.12

        # ---- 开心：轻微点头 + 尾巴摇得欢 ----
        elif self.mood == "happy":
            head += math.sin(t * 7.5) * 0.22
            tail += math.sin(t * 9.0) * 0.75
            arm_l += math.sin(t * 9.0) * 0.35
            arm_r += math.sin(t * 9.0 + 1.2) * 0.35
            cheek += 0.45

        # ---- 吃东西：头一点一点，肚子鼓 ----
        elif self.mood == "eat":
            head += math.sin(t * 10.0) * 0.18
            belly += 0.25
            cheek += 0.35

        # ---- 睡觉：几乎不动，只留极轻的呼吸 ----
        elif self.mood == "sleep":
            belly = breath_phase * 0.10
            head = -0.05
            tail = 0.0

        # ---- 敲键盘：两只爪子跟着节奏敲 ----
        if self.key_heat > 0.02:
            hit = self.key_hit
            arm_l -= hit * 0.85
            arm_r -= hit * 0.85
            head += hit * 0.10
            belly += hit * 0.10

        # ---- 挠痒：扭得厉害，尾巴乱甩 ----
        if self.tickle_heat > 0.02:
            h = self.tickle_heat
            head += math.sin(t * 24.0) * 0.30 * h
            tail += math.sin(t * 31.0) * 0.85 * h
            belly += math.sin(t * 19.0) * 0.18 * h
            arm_l += math.sin(t * 27.0) * 0.40 * h
            arm_r -= math.sin(t * 27.0) * 0.40 * h

        # ---- 晕眩：头歪着打转 ----
        if self.dizzy > 0.02:
            d = self.dizzy
            head += math.sin(t * 5.2) * 0.55 * d
            tail += math.sin(t * 4.1) * 0.35 * d
            belly -= 0.12 * d

        # ---- 抓痒：局部抖 ----
        if self.scratch > 0.02:
            arm_r -= self.scratch * 0.75
            arm_l += math.sin(t * 40.0) * 0.15 * self.scratch

        # ---- 伸懒腰：肚子先收再鼓，头后仰 ----
        if self.stretch > 0.02:
            belly -= self.stretch * 0.30
            head -= self.stretch * 0.35
            arm_l -= self.stretch * 0.55
            arm_r -= self.stretch * 0.55

        # ---- 打哈欠：肚子鼓起（深吸气），头仰 ----
        if self.yawn > 0.02:
            belly += self.yawn * 0.40
            head -= self.yawn * 0.40

        # ---- 害羞（悬停很久）：脸颊鼓 + 低头 ----
        if self.hover > 0.55:
            cheek += (self.hover - 0.55) / 0.45 * 0.85
            head += 0.18 * (self.hover - 0.55) / 0.45

        # ---- 眯眼笑：脸颊鼓 ----
        if self.smile > 0.02:
            cheek += self.smile * 0.55

        # ---- 被拎起来悬挂：四肢下垂挣扎 ----
        if self.hang > 0.02:
            h = self.hang
            arm_l -= math.sin(t * 6.0) * 0.55 * h
            arm_r -= math.sin(t * 6.0 + 0.8) * 0.55 * h
            tail -= math.sin(t * 7.0) * 0.40 * h

        # ---- 甩出去：四肢张开 ----
        if self.throw_flash > 0.02:
            f = self.throw_flash
            arm_l -= 0.7 * f
            arm_r -= 0.7 * f
            head -= 0.25 * f
            tail += 0.5 * f

        # ---- 躲闪：整个人往后缩 ----
        if self.flinch > 0.02:
            head += self.flinch_dir * 0.25 * self.flinch
            belly -= 0.2 * self.flinch

        # 限幅，防止叠加过头
        def _c(v, lim=1.0):
            return -lim if v < -lim else (lim if v > lim else v)

        head, belly = _c(head), _c(belly)
        tail, arm_l, arm_r = _c(tail), _c(arm_l), _c(arm_r)
        cheek = 0.0 if cheek < 0.0 else (1.0 if cheek > 1.0 else cheek)

        # 平滑（时间常数随帧长自适应）
        k = 1.0 - math.exp(-16.0 * dt)
        self.w_head_s += (head - self.w_head_s) * k
        self.w_belly_s += (belly - self.w_belly_s) * k
        self.w_tail_s += (tail - self.w_tail_s) * k
        self.w_arm_l_s += (arm_l - self.w_arm_l_s) * k
        self.w_arm_r_s += (arm_r - self.w_arm_r_s) * k
        self.w_cheek_s += (cheek - self.w_cheek_s) * k

    def update_smoothing(self, dt):
        """把所有会“突跳”的动画量做二阶或指数平滑。

        原来 bob 由 mood 直接决定，走路→站立时幅度从 4.2 瞬间归零，
        视觉上像掉了一下。这里统一走一个阻尼跟随。
        """
        # 目标值（与 paintEvent 中一致，只是拆出来先算目标再平滑）
        target_bob = 0.0
        target_sway = 0.0
        # 步伐相位：频率跟着实际速度走，走得快步子就密，
        # 不再固定 11Hz（原来不管快慢都是同一个节奏，看着像原地颠）
        if self.mood == "walk" and self.on_ground:
            freq = 6.2 + max(0.0, self.walk_speed) * 0.085
            self.walk_phase += dt * freq * 2.0 * math.pi
            target_bob = -(0.5 - 0.5 * math.cos(self.walk_phase)) * 3.4
            target_sway = math.sin(self.walk_phase) * 1.5
        elif self.mood == "happy":
            target_bob = -(0.5 - 0.5 * math.cos(self.t * 15.0)) * 5.4
        elif self.mood == "eat":
            target_bob = -(0.5 - 0.5 * math.cos(self.t * 20.0)) * 2.2

        # 腾空 / 被拎起来时不该还在“走路颠”，把起伏压掉
        if not self.on_ground or self.dragging:
            target_bob = 0.0
            target_sway = 0.0

        # 指数平滑，时间常数随帧长自适应，帧率变化时观感一致
        k = 1.0 - math.exp(-14.0 * dt)
        self.bob_smooth += (target_bob - self.bob_smooth) * k
        self.sway += (target_sway - self.sway) * k

        # 睡着：身体慢慢瘫软下沉，醒来时慢慢撑起
        want_sink = 1.0 if self.mood == "sleep" else 0.0
        self.sleep_sink += (want_sink - self.sleep_sink) * (1.0 - math.exp(-3.4 * dt))

        # 预蹲：起跳前的下压与蓄力
        if self.crouch_dur > 0:
            self.crouch_t += dt
            u = min(1.0, self.crouch_t / self.crouch_dur)
            # 快速压下、缓慢抬起：下蹲用 ease-out，起跳瞬间释放
            if u < 0.55:
                self.crouch = (u / 0.55) ** 0.6
            else:
                self.crouch = 1.0 - ((u - 0.55) / 0.45) ** 1.6
            if u >= 1.0:
                self.crouch = 0.0
                self.crouch_dur = 0.0
                if self.pending_jump is not None:
                    self.on_ground = False
                    self.vy = self.pending_jump
                    self.pending_jump = None
                    self.set_mood("happy")
        elif self.crouch != 0.0:
            self.crouch = 0.0

        # 拖动倾斜：二阶弹簧，松手后会过冲回摆一下，比一阶衰减有手感
        if self.dragging:
            want = max(-9.0, min(9.0, self.drag_vx * 0.055))
            self.drag_tilt_vel += (want - self.drag_tilt) * 260.0 * dt
        else:
            self.drag_tilt_vel += (0.0 - self.drag_tilt) * 170.0 * dt
        self.drag_tilt_vel *= math.exp(-9.0 * dt)      # 阻尼
        self.drag_tilt += self.drag_tilt_vel * dt
        # 弹簧过冲可能超出目标值，硬限幅避免看起来像要倒了
        if self.drag_tilt > 11.0:
            self.drag_tilt = 11.0
            self.drag_tilt_vel = min(self.drag_tilt_vel, 0.0)
        elif self.drag_tilt < -11.0:
            self.drag_tilt = -11.0
            self.drag_tilt_vel = max(self.drag_tilt_vel, 0.0)
        if not self.dragging and abs(self.drag_tilt) < 0.04 \
                and abs(self.drag_tilt_vel) < 0.6:
            self.drag_tilt = 0.0
            self.drag_tilt_vel = 0.0

    def update_blink(self, dt):
        if self.blink_t > 0:
            self.blink_t -= dt
            prog = 1.0 - max(self.blink_t, 0) / self.blink_dur
            # 用 smootherstep 代替 sin：睁闭的加减速更自然，不会一睁眼就停住
            u = min(max(prog, 0.0), 1.0)
            curve = u * u * u * (u * (u * 6.0 - 15.0) + 10.0)
            self.blink = curve * self.blink_peak
            if self.blink_t <= 0:
                self.blink = 0.0
                if self.blink_again:
                    self.blink_again -= 1
                    self.blink_t = self.blink_dur
        else:
            self.next_blink -= dt
            if self.next_blink <= 0:
                # 眨眼时长随机一点，偶尔半眨，偶尔连眨两下
                self.blink_dur = random.uniform(0.11, 0.18)
                self.blink_peak = random.choice((1.0, 1.0, 1.0, 0.55))
                self.blink_again = 1 if random.random() < 0.18 else 0
                self.blink_t = self.blink_dur
                self.next_blink = random.uniform(2.4, 7.5)

    def update_mood(self, dt):
        self.mood_timer += dt
        self.idle_time += dt

        if self.mood == "happy" and self.mood_timer > 1.1:
            self.set_mood("idle")
        elif self.mood == "eat" and self.mood_timer > 2.2:
            self.set_mood("idle")
        elif self.mood == "idle" and self.idle_time > 90:
            self.set_mood("sleep")

    def set_mood(self, mood):
        if self.mood == mood:
            return
        self.mood = mood
        self.mood_timer = 0.0
        if mood != "sleep":
            self.idle_time = 0.0

    def update_physics(self, dt):
        gy = self.ground_y()
        scr = QApplication.screenAt(self.frameGeometry().center()) or \
            QApplication.primaryScreen()
        geo = scr.availableGeometry()
        left_lim = geo.left() - 12
        right_lim = geo.right() - self.width() + 12
        top_lim = geo.top() - 6

        if not self.on_ground:
            self.vy += 2400 * dt
            y = self.y() + self.vy * dt
            x = self.x() + self.air_vx * dt

            # 撞左右边缘 → 反弹（横向速度反向并衰减），顺便弹一下挤压
            if x < left_lim:
                x = left_lim
                if self.air_vx < -40:
                    self.air_vx = -self.air_vx * 0.58
                    self.air_spin_v = -self.air_spin_v * 0.5
                    self.kick_bounce(0.35)
            elif x > right_lim:
                x = right_lim
                if self.air_vx > 40:
                    self.air_vx = -self.air_vx * 0.58
                    self.air_spin_v = -self.air_spin_v * 0.5
                    self.kick_bounce(0.35)

            # 撞顶部 → 撞头，落回来
            if y < top_lim:
                y = top_lim
                if self.vy < 0:
                    self.vy = -self.vy * 0.42
                    self.air_vx *= 0.86

            if y >= gy:
                y = gy
                impact = min(1.0, abs(self.vy) / 950.0)
                self.vy = 0.0
                self.on_ground = True
                # 落地挤压：按冲击力度给幅度，之后用阻尼余弦回弹一次
                self.bounce_amp = 0.28 + 0.62 * impact
                self.bounce_t = 0.0
                self.bounce = self.bounce_amp
                self.spawn_dust(impact)
                self.spawn_ripple(impact)
                # 落地后横向速度转成地面滑行，慢慢摩擦停下
                self.slide_vx = self.air_vx * 0.55
                self.air_vx = 0.0
                self.air_spin_v = 0.0
                self.set_mood("idle")
            self.move(int(x), int(y))
        elif self.bounce_t < 0.62:
            # 阻尼余弦：压扁 → 轻微拉长 → 归位，比线性衰减有弹性
            self.bounce_t += dt
            k = math.exp(-7.4 * self.bounce_t)
            self.bounce = self.bounce_amp * k * math.cos(self.bounce_t * 17.0)
            if self.bounce_t >= 0.62 or abs(self.bounce) < 0.004:
                self.bounce = 0.0
                self.bounce_t = 1.0
        elif self.bounce != 0.0:
            self.bounce = 0.0

        # 地面滑行：甩出去落地后还会滑一段，像真的摩擦减速
        if self.on_ground and abs(self.slide_vx) > 6.0 and not self.dragging:
            nx = self.x() + self.slide_vx * dt
            if nx < left_lim:
                nx = left_lim
                self.slide_vx = -self.slide_vx * 0.45
            elif nx > right_lim:
                nx = right_lim
                self.slide_vx = -self.slide_vx * 0.45
            self.move(int(nx), self.y())
            self.slide_vx *= math.exp(-3.2 * dt)
            if abs(self.slide_vx) <= 6.0:
                self.slide_vx = 0.0
            self.walk_dir = 1 if self.slide_vx > 0 else -1

        # 飞行自转
        if abs(self.air_spin_v) > 0.5 or abs(self.air_spin) > 0.5:
            self.air_spin += self.air_spin_v * dt
            if self.on_ground:
                # 落地后转正
                self.air_spin += (0.0 - self.air_spin) * (1.0 - math.exp(-9.0 * dt))
                if abs(self.air_spin) < 0.6:
                    self.air_spin = 0.0
                    self.air_spin_v = 0.0

        # 扬尘微粒
        if self.dust:
            alive = []
            for d in self.dust:
                d["age"] += dt
                if d["age"] >= d["life"]:
                    continue
                d["vy"] += 210.0 * dt
                d["x"] += d["vx"] * dt
                d["y"] += d["vy"] * dt
                if d["y"] > CH.DESIGN_BASE - 0.5:
                    d["y"] = CH.DESIGN_BASE - 0.5
                    d["vy"] *= -0.32
                    d["vx"] *= 0.62
                alive.append(d)
            self.dust = alive

        # 落地冲击波：一圈快速扩散、迅速淡掉的椭圆光环
        if self.ripple_on:
            self.ripple_t += dt
            if self.ripple_t >= self.ripple_dur:
                self.ripple_on = False

    def kick_bounce(self, amp=0.6):
        """手动触发一次挤压回弹（戳身体、回到任务栏落地等）。"""
        self.bounce_amp = max(0.08, min(1.0, amp))
        self.bounce_t = 0.0
        self.bounce = self.bounce_amp

    def jump(self, v=-430.0):
        """带预蹲的起跳：先下压蓄力 ~0.16s，再释放向上的初速度。

        原来点一下脚就瞬间腾空，看着轻飘飘的没有重量；
        加了预蹲后有个明显的「嘿咻」发力过程。
        """
        if self.dragging or self.pending_jump is not None or not self.on_ground:
            return False
        self.crouch_t = 0.0
        self.crouch_dur = 0.16
        self.pending_jump = v
        return True

    def spawn_ripple(self, impact=1.0):
        """落地时地面上向外扩散的一圈光晕，强调「砸实了」。"""
        if impact < 0.18:
            return
        self.ripple_t = 0.0
        self.ripple_amp = max(0.0, min(1.0, impact))
        self.ripple_on = True

    def spawn_dust(self, impact=1.0):
        """落地/起跳时脚下扬起的小尘点，向外扩散后淡掉。"""
        sprite = CH.get_sprite(self.cfg.get("character", "dragon"))
        w = sprite.height * sprite.iw / sprite.ih
        cx = CH.DESIGN_W / 2.0
        n = int(3 + 6 * impact)
        for i in range(n):
            side = -1.0 if i % 2 == 0 else 1.0
            self.dust.append({
                "x": cx + side * random.uniform(0.0, w * 0.22),
                "y": CH.DESIGN_BASE - random.uniform(0.0, 2.4),
                "vx": side * random.uniform(12.0, 44.0) * (0.6 + impact * 0.7),
                "vy": -random.uniform(6.0, 26.0) * (0.6 + impact * 0.6),
                "life": random.uniform(0.42, 0.78),
                "age": 0.0,
                "r": random.uniform(0.9, 2.1) * (0.8 + impact * 0.5),
            })

    def update_walk(self, dt):
        if self.dragging or not self.on_ground:
            return
        # 正在跟着键盘蹦跶时先站住，别一边走一边跳显得乱
        if self.key_heat > 0.35 and self.walk_left > 0:
            self.walk_left = 0
            self.set_mood("idle")
            self.schedule_think()
        if self.cfg.get("follow_mouse", False):
            self._follow_mouse(dt)
            return
        if not self.cfg.get("wander", True):
            return

        if self.walk_left > 0:
            self.walk_left -= dt
            nx = self.x() + self.walk_dir * self.walk_speed * dt
            scr = QApplication.screenAt(self.frameGeometry().center()) or \
                QApplication.primaryScreen()
            geo = scr.availableGeometry()
            if nx < geo.left() - 10 or nx > geo.right() - self.width() + 10:
                self.walk_dir *= -1
                nx = max(geo.left() - 10,
                         min(nx, geo.right() - self.width() + 10))
            self.move(int(nx), self.y())
            if self.mood != "walk":
                self.set_mood("walk")
            if self.walk_left <= 0:
                self.set_mood("idle")
                self.schedule_think()
        elif self.mood == "walk":
            self.set_mood("idle")

    def _follow_mouse(self, dt):
        """跟随鼠标：横向保持在鼠标下方，慢慢挪过去。"""
        cur = QCursor.pos()
        target_x = cur.x() - self.width() // 2
        dx = target_x - self.x()
        if abs(dx) < 12:
            if self.mood == "walk":
                self.set_mood("idle")
            return
        step = min(abs(dx), 130 * dt) * (1 if dx > 0 else -1)
        nx = self.x() + step
        scr = QApplication.screenAt(self.frameGeometry().center()) or \
            QApplication.primaryScreen()
        geo = scr.availableGeometry()
        nx = max(geo.left() - 10, min(nx, geo.right() - self.width() + 10))
        self.move(int(nx), self.y())
        self.walk_dir = 1 if step > 0 else -1
        if self.mood != "walk":
            self.set_mood("walk")

    def schedule_think(self):
        if not self.think_timer.isActive():
            self.think_timer.start(random.randint(4000, 11000))

    def random_action(self):
        if self.dragging:
            self.schedule_think()
            return
        r = random.random()
        if self.cfg.get("wander", True) and r < 0.34:
            self.walk_dir = random.choice((-1, 1))
            self.walk_left = random.uniform(0.9, 2.4)
            self.walk_speed = random.uniform(38, 72)
            self.set_mood("walk")
        elif r < 0.44:
            self.set_mood("happy")
        elif r < 0.53:
            self.start_stretch()
        elif r < 0.61:
            self.start_yawn()
        elif r < 0.70:
            self.start_roll()
        elif r < 0.78:
            self.start_spin()
        elif r < 0.86:
            self.start_scratch()
        elif r < 0.94:
            self.start_peek()
        else:
            self.start_smile(1.2)
        self.schedule_think()

    # ---------------- 一次性小动作 ----------------
    def start_stretch(self):
        self.stretch_t = 0.9
        self.stretch = 0.01

    def start_yawn(self):
        self.yawn_t = 1.1
        self.yawn = 0.01

    def start_roll(self):
        """打个滚：绕自身转 360°，方向随机。"""
        self.roll_t = 0.95
        self.roll = 0.0
        self.roll_dir = random.choice((-1, 1))
        self.say(random.choice(ROLL_LINES), 1800)

    def start_spin(self):
        """原地转圈（左右摇摆着转两圈，不真的翻过去）。"""
        self.spin_t = 1.3
        self.spin = 0.0

    def start_scratch(self):
        """抓痒：身体小幅抖动 + 眯眼。"""
        self.scratch_t = 1.0
        self.scratch = 0.01
        self.start_smile(1.0)
        self.say(random.choice(SCRATCH_LINES), 1800)

    def start_peek(self):
        """探头张望：身体往一边探出去，眼睛看那边。"""
        self.peek_t = 1.4
        self.peek = 0.0
        self.peek_dir = random.choice((-1, 1))
        self.say(random.choice(PEEK_LINES), 1800)


    def start_smile(self, dur=1.4):
        # 只设持续时间，具体强度由 update_gestures 平滑跟随，
        # 这样眼睛是慢慢弯起来的，不会瞬间跳成月牙
        self.smile_t = max(self.smile_t, dur)

    def burst_hearts(self, amount=1.0):
        self.hearts = min(1.0, self.hearts + amount)

    def update_gestures(self, dt):
        if self.stretch_t > 0:
            self.stretch_t -= dt
            total = 0.9
            prog = min(1.0 - max(self.stretch_t, 0) / total, 1.0)
            # 缓入缓出：原来直接用 sin(prog*π)，起步斜率最大，一上来就“弹”出去；
            # 这里用 smootherstep 包一层，拉伸有加速段，收势也更柔和
            e = prog * prog * prog * (prog * (prog * 6.0 - 15.0) + 10.0)
            self.stretch = math.sin(e * math.pi)
            if self.stretch_t <= 0:
                self.stretch = 0.0

        if self.yawn_t > 0:
            self.yawn_t -= dt
            total = 1.1
            prog = min(1.0 - max(self.yawn_t, 0) / total, 1.0)
            e = prog * prog * prog * (prog * (prog * 6.0 - 15.0) + 10.0)
            self.yawn = math.sin(e * math.pi)
            if self.yawn_t <= 0:
                self.yawn = 0.0

        if self.smile_t > 0:
            self.smile_t -= dt
        # 眯眼笑改为「缓入 + 缓出」的跟随，而不是瞬间跳到 1.0 再线性淡出。
        # 原来一点头就“啪”地变成月牙，现在眼睛是慢慢弯起来的。
        target = 1.0 if self.smile_t > 0 else 0.0
        rate = 13.0 if target > self.smile else 7.0
        self.smile += (target - self.smile) * (1.0 - math.exp(-rate * dt))
        if target == 0.0 and self.smile < 0.004:
            self.smile = 0.0

        if self.hearts > 0:
            self.hearts = max(0.0, self.hearts - dt * 0.55)

        if self.eat_t > 0:
            self.eat_t -= dt

        # 悬停柔光：靠近时亮起，移开时缓慢淡出
        target = 1.0 if self.underMouse() else 0.0
        self.hover += (target - self.hover) * (1.0 - math.exp(-6.0 * dt))
        if self.hover < 0.002:
            self.hover = 0.0

        # ---- 打滚：整圈旋转，缓入缓出 ----
        if self.roll_t > 0:
            self.roll_t -= dt
            total = 0.95
            prog = min(1.0 - max(self.roll_t, 0) / total, 1.0)
            e = prog * prog * (3.0 - 2.0 * prog)     # smoothstep
            self.roll = e * 360.0 * self.roll_dir
            if self.roll_t <= 0:
                self.roll = 0.0
        else:
            self.roll = 0.0

        # ---- 原地转圈：左右摇摆的韵律 ----
        if self.spin_t > 0:
            self.spin_t -= dt
            total = 1.3
            prog = min(1.0 - max(self.spin_t, 0) / total, 1.0)
            env = math.sin(prog * math.pi)                 # 淡入淡出包络
            self.spin = math.sin(prog * math.pi * 4.0) * 16.0 * env
            if self.spin_t <= 0:
                self.spin = 0.0
        else:
            self.spin = 0.0

        # ---- 抓痒：高频小幅抖动 ----
        if self.scratch_t > 0:
            self.scratch_t -= dt
            total = 1.0
            prog = min(1.0 - max(self.scratch_t, 0) / total, 1.0)
            env = math.sin(prog * math.pi)
            self.scratch = env
            self.shiver = math.sin(self.t * 42.0) * 1.5 * env
            if self.scratch_t <= 0:
                self.scratch = 0.0
                self.shiver = 0.0
        elif self.scratch <= 0.0:
            self.shiver = 0.0

        # ---- 探头张望：身体往一边探，带一点仰头感 ----
        if self.peek_t > 0:
            self.peek_t -= dt
            total = 1.4
            prog = min(1.0 - max(self.peek_t, 0) / total, 1.0)
            # 探出去、停一下、收回来
            if prog < 0.28:
                self.peek = (prog / 0.28) ** 0.7
            elif prog < 0.72:
                self.peek = 1.0
            else:
                self.peek = 1.0 - ((prog - 0.72) / 0.28) ** 1.3
            if self.peek_t <= 0:
                self.peek = 0.0
        else:
            self.peek = 0.0

    # ---------------- 鼠标感知 ----------------
    def update_reactions(self, dt):
        """挠痒热度衰减、晕眩、星星、躲闪、捂眼等「被逗」反应的推进。"""
        # 挠痒热度：不划了会慢慢退下去
        if self.tickle_heat > 0:
            self.tickle_heat = max(0.0, self.tickle_heat - dt * 0.75)
        if self.tickle_cool > 0:
            self.tickle_cool = max(0.0, self.tickle_cool - dt)
        # 反转计数在停手后清零（不划了就重新数）
        self.tickle_win += dt
        if self.tickle_win > 1.2:
            self.tickle_win = 0.0
            self.tickle_reversals = max(0, self.tickle_reversals - 1)

        # 扭动位移：热度越高扭得越厉害，频率也越快
        if self.tickle_heat > 0.02:
            amp = 2.4 * self.tickle_heat
            self.tickle_wiggle = math.sin(self.t * (26.0 + 18.0 * self.tickle_heat)) * amp
        else:
            self.tickle_wiggle = 0.0

        # 晕眩：衰减 + 星星绕转
        if self.dizzy_t > 0:
            self.dizzy_t -= dt
            self.dizzy = max(0.0, min(1.0, self.dizzy_t / 2.6))
            for s in self.stars:
                s["ang"] += s["speed"] * dt
                # 半径由小到大再收一点，形成螺旋
                s["r"] = min(1.0, s["r"] + dt * 1.8)
            if self.dizzy_t <= 0:
                self.dizzy = 0.0
                self.stars = []
        elif self.stars:
            self.stars = []

        # 甩出去时的惊讶表情衰减
        if self.throw_flash > 0:
            self.throw_flash = max(0.0, self.throw_flash - dt * 2.2)

        # 躲闪：鼠标突然靠得很快时，往后缩一下
        if self.flinch > 0:
            self.flinch = max(0.0, self.flinch - dt * 2.6)

        # 捂眼：点眼睛后揉一揉
        if self.cover_t > 0:
            self.cover_t -= dt
            self.cover_eyes = min(1.0, self.cover_eyes + dt * 6.0)
            if self.cover_t <= 0:
                self.cover_eyes = 0.0
        else:
            self.cover_eyes = max(0.0, self.cover_eyes - dt * 5.0)

        # 被拎到屏幕顶端：悬挂挣扎
        gy_top = 0
        scr = QApplication.screenAt(self.frameGeometry().center()) or \
            QApplication.primaryScreen()
        gy_top = scr.availableGeometry().top()
        want_hang = 0.0
        if self.dragging and self.y() <= gy_top + 12:
            want_hang = 1.0
        self.hang += (want_hang - self.hang) * (1.0 - math.exp(-10.0 * dt))

    def update_mouse_awareness(self, dt):

        if self.mood == "sleep" or self.dragging:
            return
        cur = QCursor.pos()
        center = self.frameGeometry().center()
        dx = cur.x() - center.x()
        dy = cur.y() - center.y()
        dist = math.hypot(dx, dy)
        # 鼠标在附近时看过去，越近越明显
        if dist < self.width() * 2.6 and dy < self.height():
            self.look_target = max(-1.0, min(1.0, dx / (self.width() * 1.6)))
        else:
            self.look_target = math.sin(self.t * 0.55) * 0.6
        self.look += (self.look_target - self.look) * min(1.0, dt * 5.0)

        # ---- 鼠标快速逼近 → 吓一跳往后缩 ----
        if self.last_mouse is not None:
            mdx = cur.x() - self.last_mouse[0]
            mdy = cur.y() - self.last_mouse[1]
            approach = math.hypot(mdx, mdy) / max(dt, 0.001)   # px/s
            near = dist < self.width() * 0.95
            # 之前离得远、现在一下冲到身上
            if near and approach > 2600 and self.flinch < 0.1 \
                    and self.mood != "sleep":
                self.flinch = 1.0
                self.flinch_dir = 1 if dx > 0 else -1
                self.kick_bounce(0.3)
                if random.random() < 0.55:
                    self.say(random.choice(FLINCH_LINES), 1500)
        self.last_mouse = (cur.x(), cur.y())

        # ---- 一直盯着它看 → 不好意思 ----
        if self.underMouse():
            self.hover_time += dt
            if self.hover_time > 7.5:
                self.hover_time = 0.0
                if self.mood != "sleep":
                    self.start_smile(1.3)
                    self.burst_hearts(0.3)
                    self.say(random.choice(STARE_LINES), 2200)
        else:
            self.hover_time = 0.0


    # ---------------- 环境感知 ----------------
    def update_sensors(self, dt):
        self.awake_time += dt
        # 用户离开 → 打瞌睡；回来 → 打招呼
        self.idle_check += dt
        if self.idle_check >= 2.0:
            self.idle_check = 0.0
            idle = sensors.idle_seconds()
            if idle is not None:
                # 刚启动的前 2 分钟不做离开判定：
                # 否则如果用户已经空闲很久才打开桌宠，它一出现就睡着了
                if (idle > 300 and self.awake_time > 120
                        and self.mood != "sleep" and not self.dragging):
                    self.set_mood("sleep")
                    self.user_was_away = True
                elif idle < 3 and self.user_was_away:
                    self.user_was_away = False
                    self.set_mood("idle")
                    self.say(random.choice(WAKE_LINES))

        # 久坐提醒
        if self.cfg.get("sit_reminder", True):
            self.sit_timer += dt
            if self.sit_timer >= 45 * 60:
                self.sit_timer = 0.0
                self.set_mood("happy")
                self.say("已经坐了好久啦，起来走走、喝口水吧～")

        # 低电量提醒
        self.batt_timer += dt
        if self.batt_timer >= 60:
            self.batt_timer = 0.0
            b = sensors.battery()
            if b and not b["no_battery"] and b["percent"] is not None:
                low = b["percent"] <= 20 and not b["charging"]
                if low and not self.batt_warned:
                    self.batt_warned = True
                    self.say(random.choice(LOW_BATTERY_LINES))
                elif not low:
                    self.batt_warned = False

    # ---------------- 敲键盘反应 ----------------
    def on_key_press(self, vk):
        if not self.cfg.get("react_keys", True):
            return
        if self.mood == "sleep":
            self.set_mood("idle")
            self.idle_time = 0.0

        self.key_count += 1
        self.key_quiet = 0.0
        self.key_side = -self.key_side
        self.key_hit = min(1.0, self.key_hit + 0.85)
        self.key_heat = min(1.0, self.key_heat + 0.30)
        self.key_wave = 0.0

        if self.key_count >= 18 and self.say_cool <= 0 and not self.bubble.isVisible():
            self.say(random.choice(TYPING_LINES))
            self.say_cool = 26.0
            self.key_count = 0

    def update_key_reaction(self, dt):
        self.key_quiet += dt
        if self.say_cool > 0:
            self.say_cool = max(0.0, self.say_cool - dt)

        if self.key_heat > 0:
            self.key_heat = max(0.0, self.key_heat - dt * (0.85 if self.key_quiet > 0.5 else 0.35))
        if self.key_hit > 0:
            self.key_hit = max(0.0, self.key_hit - dt * 5.2)
        if self.key_quiet > 1.6:
            self.key_count = 0

        amp = 3.2 + 7.6 * self.key_heat
        self.key_wave += dt * 13.0
        ease = self.key_hit ** 1.35
        self.key_lift = -ease * amp * (0.55 + 0.45 * abs(math.sin(self.key_wave)))

        tilt_amp = 2.0 + 5.5 * self.key_heat
        self.key_tilt = self.key_side * ease * tilt_amp + \
            math.sin(self.t * 9.0) * 0.6 * self.key_heat

    # ---------------- 绘制 ----------------
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform |
                         QPainter.TextAntialiasing)

        s = self.height() / CH.DESIGN_H
        p.scale(s, s)
        # 一个设计单位对应多少设备像素，用于挑一张最贴合的立绘尺寸
        px_scale = s * max(1.0, float(self.devicePixelRatioF()))

        # 呼吸：两个不同频率的正弦叠加，比单一正弦更像真的在喘气
        breath = 1.0 + 0.011 * math.sin(self.t * 2.05) \
            + 0.005 * math.sin(self.t * 4.63 + 1.1)
        if self.mood == "sleep":
            breath = 1.0 + 0.028 * math.sin(self.t * 1.25) \
                + 0.006 * math.sin(self.t * 2.5)

        # 上下起伏取平滑值：情绪切换时不会瞬间跳变
        bob = self.bob_smooth
        bob += self.key_lift

        # 预蹲：整体下压（同时配合挤压，见 squash）
        squash = self.bounce
        if self.crouch > 0.001:
            bob += self.crouch * 3.6
            squash = max(squash, self.crouch * 0.30)

        # 挠痒痒：身体扭来扭去 + 轻微抖动
        if self.tickle_heat > 0.02:
            bob += self.tickle_wiggle * 0.5
            squash = max(squash, self.tickle_heat * 0.06)

        # 躲闪：往后缩一下（整体下沉 + 压扁）
        if self.flinch > 0.01:
            bob += self.flinch * 2.2
            squash = max(squash, self.flinch * 0.10)

        # 悬挂挣扎：被拎到屏幕顶端时，身体拉长、轻微摆动
        if self.hang > 0.01:
            bob += self.hang * 3.0

        if self.key_heat > 0.02:
            breath *= 1.0 + 0.012 * self.key_heat * math.sin(self.t * 15.0)

        self.draw_shadow(p, bob)
        self.draw_ripple(p)
        self.draw_dust(p)
        self.draw_backlight(p)

        # 水平位移：挠痒扭动 / 探头张望 / 躲闪
        dx = self.tickle_wiggle + self.shiver
        dx += self.peek * self.peek_dir * 12.0
        dx -= self.flinch * self.flinch_dir * 5.0
        # 探头时视线跟着探出去的方向看
        look = self.look + self.peek * self.peek_dir * 1.6

        CH.draw_character(p, self.cfg.get("character", "dragon"),
                          mood=self.mood, blink=self.blink,
                          look=look, t=self.t,
                          breath=breath, bob=bob, squash=squash,
                          tilt=(self.key_tilt + self.drag_tilt + self.sway
                                + self.spin + self.hang * math.sin(self.t * 3.4) * 5.0),
                          stretch=self.stretch + self.hang * 0.16,
                          smile_eyes=self.smile, hearts=self.hearts,
                          yawn=self.yawn, px_scale=px_scale,
                          sleep_sink=self.sleep_sink,
                          dx=dx, roll=self.roll,
                          cover_eyes=self.cover_eyes,
                          dizzy=self.dizzy,
                          head_tilt=self.w_head_s,
                          belly=self.w_belly_s,
                          tail=self.w_tail_s,
                          arm_l=self.w_arm_l_s,
                          arm_r=self.w_arm_r_s,
                          cheek=self.w_cheek_s)


        if self.hover > 0.02:
            self.draw_hover_ring(p)

        if self.mood == "sleep":
            self.draw_zzz(p)

        if self.eat_t > 0:
            self.draw_snack(p)

        if self.stars:
            self.draw_stars(p)

    def draw_stars(self, p):
        """晕眩时头顶绕圈转的小星星（五角星），越转越高越淡。"""
        if not self.stars:
            return
        sprite = CH.get_sprite(self.cfg.get("character", "dragon"))
        w = sprite.height * sprite.iw / sprite.ih
        cx = CH.DESIGN_W / 2.0
        cy = CH.DESIGN_BASE - sprite.height - w * 0.06
        p.setPen(Qt.NoPen)
        for s in self.stars:
            ang = s["ang"]
            rr = s["r"] * w * 0.30
            x = cx + math.cos(ang) * rr
            y = cy + math.sin(ang) * rr * 0.34 - s["r"] * 5.0
            a = int(235 * self.dizzy * min(1.0, s["r"] * 2.0))
            if a <= 3:
                continue
            size = w * 0.030 * s["size"]
            p.setBrush(QColor(255, 214, 92, a))
            self._star_path(p, x, y, size, 5, ang * 0.6)
            # 一点暖色描边让星星更跳
            p.setPen(QPen(QColor(255, 240, 180, a), max(0.6, size * 0.16)))
            p.setBrush(Qt.NoBrush)
            self._star_path(p, x, y, size, 5, ang * 0.6)
            p.setPen(Qt.NoPen)

    @staticmethod
    def _star_path(p, cx, cy, r, n=5, rot=0.0):
        path = QPainterPath()
        inner = r * 0.44
        for i in range(n * 2):
            ang = rot + i * math.pi / n - math.pi / 2.0
            rad = r if i % 2 == 0 else inner
            x = cx + math.cos(ang) * rad
            y = cy + math.sin(ang) * rad
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        path.closeSubpath()
        p.drawPath(path)

    def draw_ripple(self, p):
        """落地冲击波：贴地快速扩散的光环，前段快、后段慢，透明度迅速衰减。"""
        if not self.ripple_on:
            return
        sprite = CH.get_sprite(self.cfg.get("character", "dragon"))
        w = sprite.height * sprite.iw / sprite.ih
        u = min(1.0, self.ripple_t / self.ripple_dur)
        # 前段快速铺开（ease-out），后段几乎停住，符合冲击波观感
        grow = 1.0 - (1.0 - u) ** 2.6
        k = (1.0 - u) ** 1.7
        rx = w * (0.22 + 0.44 * grow) * (0.7 + 0.3 * self.ripple_amp)
        ry = max(1.6, rx * 0.20)
        cx = CH.DESIGN_W / 2.0
        cy = CH.DESIGN_BASE - ry * 0.35
        a = int(64 * k * (0.45 + 0.55 * self.ripple_amp))
        if a <= 2:
            return
        pen = QPen(QColor(232, 206, 158, a), max(0.9, 2.0 * k), Qt.SolidLine)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(cx, cy), rx, ry)

    def draw_dust(self, p):
        """落地扬尘：几粒暖灰小点向外扩散、边升边淡。"""
        if not self.dust:
            return
        p.setPen(Qt.NoPen)
        for d in self.dust:
            k = 1.0 - d["age"] / d["life"]
            if k <= 0:
                continue
            a = int(96 * k * k)
            if a <= 2:
                continue
            r = d["r"] * (0.55 + 0.75 * (1.0 - k))
            p.setBrush(QColor(168, 148, 116, a))
            p.drawEllipse(QPointF(d["x"], d["y"]), r, r * 0.82)

    def draw_hover_ring(self, p):
        """鼠标悬停时脚下的一圈暖光，暗示「可以点我」。"""
        sprite = CH.get_sprite(self.cfg.get("character", "dragon"))
        w = sprite.height * sprite.iw / sprite.ih
        cx = CH.DESIGN_W / 2.0
        cy = CH.DESIGN_BASE - 1.0
        rx = w * 0.42
        ry = rx * 0.26
        a = int(70 * self.hover)
        g = QRadialGradient(QPointF(cx, cy), rx)
        g.setColorAt(0.0, QColor(255, 206, 120, 0))
        g.setColorAt(0.55, QColor(255, 206, 120, a))
        g.setColorAt(1.0, QColor(255, 206, 120, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawEllipse(QPointF(cx, cy), rx, ry)

    def draw_zzz(self, p):
        """睡觉时飘出的三个 z，大小递增、缓缓上浮。

        z 的节奏跟着睡眠呼吸走：呼气末刚好飘出一个，看起来像随着呼吸冒出来。
        """
        # 呼吸相位（与 paintEvent 中睡眠呼吸同频）
        breath_ph = self.t * 1.25
        for i in range(3):
            phase = ((self.t * 0.45 + i * 0.34
                      + 0.06 * math.sin(breath_ph)) % 1.0)
            a = int(210 * (1.0 - phase) * min(1.0, phase * 4.0))
            if a <= 3:
                continue
            # 大小随上浮过程微微放大
            size = 9 + i * 4 + phase * 2.0
            x = 148 + phase * 16 + i * 3 + math.sin(phase * 4.0 + i) * 1.6
            y = 30 - phase * 24 - i * 4
            p.setFont(QFont("Microsoft YaHei", int(size), QFont.Bold))
            p.setPen(QColor(120, 130, 150, a))
            p.drawText(QRectF(x, y, 26, 22), Qt.AlignLeft | Qt.AlignVCenter, "z")

    def draw_backlight(self, p):
        """身后一层极淡的暖光，让立绘从背景里"浮"出来。

        平时几乎看不见（强度随悬停/开心/敲键盘热度提升），
        但在深色壁纸上会让形象边缘更清楚。
        """
        sprite = CH.get_sprite(self.cfg.get("character", "dragon"))
        w = sprite.height * sprite.iw / sprite.ih
        strength = 0.35 + 0.65 * max(self.hover,
                                     0.5 if self.mood == "happy" else 0.0,
                                     self.key_heat)
        if strength < 0.05:
            return
        cx = CH.DESIGN_W / 2.0
        cy = CH.DESIGN_BASE - sprite.height * 0.52
        rx = w * 0.62
        ry = sprite.height * 0.56
        a = int(30 * strength)
        g = QRadialGradient(QPointF(cx, cy), max(rx, ry))
        g.setColorAt(0.0, QColor(255, 244, 214, a))
        g.setColorAt(0.55, QColor(255, 244, 214, int(a * 0.45)))
        g.setColorAt(1.0, QColor(255, 244, 214, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawEllipse(QPointF(cx, cy), rx, ry)

    def draw_shadow(self, p, bob):
        """地面柔和影子：跳得越高越淡越小；两层叠加，边缘更柔。"""
        sprite = CH.get_sprite(self.cfg.get("character", "dragon"))
        w = sprite.height * sprite.iw / sprite.ih
        lift = max(0.0, -bob)
        k = max(0.35, 1.0 - lift / 26.0)
        cx = CH.DESIGN_W / 2.0
        p.setPen(Qt.NoPen)

        # 外层：大而淡的扩散影
        rx1 = w * 0.46 * k
        ry1 = max(2.6, rx1 * 0.22)
        cy1 = CH.DESIGN_BASE - ry1 * 0.25
        g1 = QRadialGradient(QPointF(cx, cy1), rx1)
        a1 = int(20 * k)
        g1.setColorAt(0.0, QColor(90, 70, 30, a1))
        g1.setColorAt(1.0, QColor(90, 70, 30, 0))
        p.setBrush(g1)
        p.drawEllipse(QPointF(cx, cy1), rx1, ry1)

        # 内层：贴地的实影
        rx = w * 0.30 * k
        ry = max(1.8, rx * 0.19)
        cy = CH.DESIGN_BASE - ry * 0.45
        g = QRadialGradient(QPointF(cx, cy), rx)
        alpha = int(48 * k)
        g.setColorAt(0.0, QColor(60, 44, 20, alpha))
        g.setColorAt(0.55, QColor(60, 44, 20, int(alpha * 0.45)))
        g.setColorAt(1.0, QColor(60, 44, 20, 0))
        p.setBrush(g)
        p.drawEllipse(QPointF(cx, cy), rx, ry)

    def draw_snack(self, p):
        """嘴边画一颗小饼干，配合咀嚼动画，带碎屑。"""
        sprite = CH.get_sprite(self.cfg.get("character", "dragon"))
        w = sprite.height * sprite.iw / sprite.ih
        cx = CH.DESIGN_W / 2.0 + w * 0.30
        cy = CH.DESIGN_BASE - sprite.height * 0.52
        bite = abs(math.sin(self.t * 12.0))
        r = w * 0.058 * (1.0 - 0.22 * bite)

        # 柔光底
        p.setPen(Qt.NoPen)
        g = QRadialGradient(QPointF(cx, cy), r * 2.6)
        g.setColorAt(0.0, QColor(255, 226, 160, 90))
        g.setColorAt(1.0, QColor(255, 226, 160, 0))
        p.setBrush(g)
        p.drawEllipse(QPointF(cx, cy), r * 2.6, r * 2.6)

        # 饼干本体（两段渐变模拟烤色）
        gb = QRadialGradient(QPointF(cx - r * 0.3, cy - r * 0.3), r * 1.6)
        gb.setColorAt(0.0, QColor(238, 194, 126))
        gb.setColorAt(1.0, QColor(206, 154, 88))
        p.setBrush(gb)
        p.drawEllipse(QPointF(cx, cy), r, r * 0.92)

        # 巧克力豆
        p.setBrush(QColor(122, 82, 44))
        p.drawEllipse(QPointF(cx - r * 0.34, cy - r * 0.30), r * 0.17, r * 0.17)
        p.drawEllipse(QPointF(cx + r * 0.31, cy + r * 0.08), r * 0.15, r * 0.15)
        p.drawEllipse(QPointF(cx - r * 0.05, cy + r * 0.40), r * 0.12, r * 0.12)

        # 掉落碎屑
        for i in range(3):
            ph = (self.t * 1.6 + i * 0.33) % 1.0
            a = int(180 * (1.0 - ph))
            if a <= 4:
                continue
            p.setBrush(QColor(206, 154, 88, a))
            sx = cx + (i - 1) * r * 0.7 + math.sin(ph * 5 + i) * r * 0.2
            sy = cy + r * 0.9 + ph * r * 2.2
            p.drawEllipse(QPointF(sx, sy), r * 0.10, r * 0.10)

    # ---------------- 气泡 ----------------
    def place_bubble(self):
        w = self.bubble.width()
        h = self.bubble.height()
        cx = self.x() + self.width() // 2
        x = cx - w // 2
        y = self.y() - h + 3
        scr = QApplication.screenAt(self.frameGeometry().center()) or \
            QApplication.primaryScreen()
        geo = scr.availableGeometry()
        x = max(geo.left() + 2, min(x, geo.right() - w - 2))
        y = max(geo.top() + 2, y)
        self.bubble.tail_dx = float(cx - x)     # 尖角始终指向宠物
        self.bubble.move(int(x), int(y))
        self.bubble.update()

    def say(self, text=None, msec=2600):
        key = self.cfg.get("character", "dragon")
        if text is None:
            text = random.choice(LINES.get(key, LINES["dragon"]))
        self.place_bubble()
        self.bubble.say(text, msec)
        self.place_bubble()

    # ---------------- 亲密度 ----------------
    def add_affinity(self, points):
        old_lv = affinity_level(self.cfg.get("affinity", 0))[0]
        self.cfg["affinity"] = self.cfg.get("affinity", 0) + points
        new_lv = affinity_level(self.cfg["affinity"])[0]
        if new_lv > old_lv:
            _lv, name, _desc, _p = affinity_level(self.cfg["affinity"])
            self.burst_hearts(1.0)
            QTimer.singleShot(1400, lambda: self.say("我们变成「%s」啦！" % name))
        self.save_config()

    # ---------------- 分区互动 ----------------
    def zone_at(self, pos):
        """按点击位置判断部位：eye / head / body / feet。

        眼睛单独判断：在立绘测得的眼睛位置上点，会去揉眼睛。
        """
        sprite = CH.get_sprite(self.cfg.get("character", "dragon"))
        h = float(self.height())
        w = float(self.width())
        # 立绘在窗口内的摆放：高度撑满、底部对齐 DESIGN_BASE
        s = h / CH.DESIGN_H
        dh = sprite.height * s
        dw = dh * sprite.iw / sprite.ih
        top = (CH.DESIGN_BASE - sprite.height) * s
        left = w / 2.0 - dw / 2.0
        for (ex, ey, er) in sprite.eye_boxes:
            cx = left + ex / sprite.iw * dw
            cy = top + ey / sprite.ih * dh
            r = max(er / sprite.iw * dw * 1.9, 10.0)
            if (pos.x() - cx) ** 2 + (pos.y() - cy) ** 2 <= r * r:
                return "eye"

        y = pos.y() / max(1.0, h)
        if y < 0.42:
            return "head"
        if y > 0.86:
            return "feet"
        return "body"

    def react_zone(self, zone):
        if zone == "eye":
            # 点眼睛 → 捂眼揉一揉
            self.cover_t = 0.9
            self.start_smile(0.8)
            self.set_mood("happy")
            self.kick_bounce(0.3)
            self.say(random.choice(EYE_LINES), 1800)
            self.add_affinity(1)
            return
        if zone == "head":

            self.cfg["pet_count"] = self.cfg.get("pet_count", 0) + 1
            lv = affinity_level(self.cfg.get("affinity", 0))[0]
            pool = PET_LINES.get(min(lv, 3), PET_LINES[3])
            self.start_smile(1.5)
            self.burst_hearts(0.85)
            self.set_mood("happy")
            self.say(random.choice(pool))
            self.add_affinity(2)
        elif zone == "feet":
            self.jump(-430)
            self.set_mood("happy")
            self.burst_hearts(0.3)
            self.say(random.choice(["痒！", "别戳脚啦～", "嘿咻！"]))
            self.add_affinity(1)
        else:
            self.kick_bounce(0.7)
            self.set_mood("happy")
            self.start_smile(0.9)
            self.say()
            self.add_affinity(1)

    # ---------------- 快捷动作 ----------------
    def do_pet(self):
        self.react_zone("head")

    def do_feed(self):
        key = self.cfg.get("character", "dragon")
        self.set_mood("eat")
        self.eat_t = 2.0
        self.burst_hearts(0.5)
        self.say(random.choice(FEED_LINES.get(key, FEED_LINES["dragon"])))
        self.add_affinity(3)

    def do_play(self):
        if not self.jump(-520):
            # 已在空中/拖动中：退化成一次挤压回弹，不至于毫无反馈
            self.kick_bounce(0.7)
        self.set_mood("happy")
        self.burst_hearts(0.6)
        self.say(random.choice(PLAY_LINES))
        self.add_affinity(3)

    def show_stats(self):
        a = self.cfg.get("affinity", 0)
        lv, name, desc, prog = affinity_level(a)
        self.stats_card.show_data({
            "lv": lv,
            "level_name": name,
            "desc": desc,
            "progress": prog,
            "points": a,
            "pets": self.cfg.get("pet_count", 0),
            "total": fmt_duration(self.cfg.get("total_seconds", 0)),
        })
        # 卡片贴在宠物头顶上方
        cw, chh = self.stats_card.width(), self.stats_card.height()
        cx = self.x() + self.width() // 2
        x = cx - cw // 2
        y = self.y() - chh - 6
        scr = QApplication.screenAt(self.frameGeometry().center()) or \
            QApplication.primaryScreen()
        geo = scr.availableGeometry()
        x = max(geo.left() + 4, min(x, geo.right() - cw - 4))
        y = max(geo.top() + 4, y)
        self.stats_card.move(int(x), int(y))

    # ---------------- 交互 ----------------
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.dragging = True
            self.moved = False
            self.drag_vx = 0.0
            self.press_pos = e.globalPos()
            self.press_zone = self.zone_at(e.pos())
            self.drag_offset = e.globalPos() - self.frameGeometry().topLeft()
            self.setCursor(Qt.ClosedHandCursor)
            self.vy = 0.0
            e.accept()

    def mouseMoveEvent(self, e):
        if self.dragging:
            if (e.globalPos() - self.press_pos).manhattanLength() > 4:
                self.moved = True
            old_x = self.x()
            old_y = self.y()
            self.move(e.globalPos() - self.drag_offset)
            # 记下速度矢量，用于拖动倾斜 + 松手「甩出去」
            self.drag_vx = (self.x() - old_x) * 60.0
            self.drag_vy = (self.y() - old_y) * 60.0
            if self.bubble.isVisible():
                self.place_bubble()
            e.accept()
            return

        # 没在拖：鼠标在它身上划来划去 → 挠痒痒
        self._track_tickle(e.pos())
        e.accept()

    def _track_tickle(self, pos):
        """挠痒痒判定：鼠标在身上快速来回划动，方向反转足够多次就笑。

        QQ 企鹅那种「拿鼠标来回蹭它」的互动。这里不要求按住，
        只要指针在形象上移动，左右反复横跳就算在挠它。
        """
        x = pos.x()
        if self.tickle_last_x is None:
            self.tickle_last_x = x
            return
        dx = x - self.tickle_last_x
        self.tickle_last_x = x
        if abs(dx) < 1.2:
            return

        # 方向反转计数
        d = 1 if dx > 0 else -1
        if self.tickle_dir != 0 and d != self.tickle_dir:
            self.tickle_reversals += 1
            self.tickle_win += 0.0
        self.tickle_dir = d

        # 划得越快越痒
        speed = abs(dx)
        self.tickle_heat = min(1.0, self.tickle_heat + speed * 0.012)

        if (self.tickle_reversals >= 5 and self.tickle_cool <= 0
                and self.mood != "sleep"):
            self.tickle_reversals = 0
            self.tickle_cool = 4.5
            self.start_smile(1.2)
            self.burst_hearts(0.45)
            self.set_mood("happy")
            self.say(random.choice(TICKLE_LINES))
            self.add_affinity(1)
            self.kick_bounce(0.35)


    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.dragging:
            self.dragging = False
            self.setCursor(Qt.OpenHandCursor)
            gy = self.ground_y()
            if self.y() < gy - 2:
                self.on_ground = False
                self.vy = 0.0
                self.set_mood("idle")
            if not self.moved:
                self.click_timer.start(230)
            else:
                # 松手时如果甩得够快 → 把它扔出去
                self.try_throw()
            self.save_pos()
            e.accept()

    def try_throw(self):
        """松手时按拖动速度决定是否「扔出去」。

        QQ 企鹅的手感核心之一：用力一甩，它会飞出去、撞墙反弹、滑一段再停。
        这里把松手瞬间的速度转成飞行速度，并给它一点自转和惊讶表情。
        """
        vx = self.drag_vx
        vy = self.drag_vy
        speed = math.hypot(vx, vy)
        # 阈值：太快才算「扔」，否则只是普通放下
        if speed < 420 or self.y() >= self.ground_y() - 4:
            return False

        # 速度限幅，别飞出屏幕外
        cap = 2400.0
        if speed > cap:
            k = cap / speed
            vx *= k
            vy *= k
            speed = cap

        self.on_ground = False
        self.vy = vy * 0.62            # 竖向分量给一部分，重力接管
        self.air_vx = vx * 0.85
        self.slide_vx = 0.0
        # 自转方向跟着横向速度走，越快转得越猛
        self.air_spin_v = max(-620.0, min(620.0, vx * 0.30))
        self.throw_flash = 1.0
        self.set_mood("happy")
        self.say(random.choice(THROW_LINES))
        self.add_affinity(1)
        self.save_pos()
        return True

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.click_timer.stop()
            self.switch_character()
            e.accept()

    def on_single_click(self):
        # 记录点击时间戳，用来判断「是不是点得太狠了」
        self.click_stamps.append(self.t)
        self.click_stamps = [s for s in self.click_stamps if self.t - s <= 2.6]

        if len(self.click_stamps) >= 7 and self.dizzy <= 0.05:
            self.click_stamps = []
            self.start_dizzy()
            return

        self.react_zone(self.press_zone)

    def start_dizzy(self):
        """连点过头 → 眼冒金星、身体打晃、说晕。"""
        self.dizzy_t = 2.6
        self.dizzy = 1.0
        self.set_mood("happy")
        self.say(random.choice(DIZZY_LINES))
        self.add_affinity(1)
        # 头顶生成一圈星星
        self.stars = []
        n = 5
        for i in range(n):
            self.stars.append({
                "ang": i * (2.0 * math.pi / n),
                "r": 0.0,
                "speed": 3.1 + random.uniform(-0.35, 0.35),
                "size": random.uniform(0.85, 1.25),
            })


    def switch_character(self, key=None):
        cur = self.cfg.get("character", "dragon")
        if key is None:
            idx = CH.ORDER.index(cur) if cur in CH.ORDER else 0
            key = CH.ORDER[(idx + 1) % len(CH.ORDER)]
        self.cfg["character"] = key
        self.set_mood("happy")
        self.idle_time = 0.0
        self.burst_hearts(0.4)
        self.say(random.choice(GREETINGS) + " " + CH.CHARACTERS[key]["name"])
        self.save_config()
        self.update()

    def contextMenuEvent(self, e):
        menu = QMenu(self)
        menu.setStyleSheet(CTX_QSS)

        # 顶部信息条：当前形象 + 亲密度等级
        a = self.cfg.get("affinity", 0)
        lv, lv_name, _d, prog = affinity_level(a)
        info = menu.addAction("%s ｜ %s %d%%" % (
            CH.CHARACTERS[self.cfg.get("character", "dragon")]["name"],
            lv_name, int(prog * 100)))
        info.setEnabled(False)

        menu.addSeparator()

        grp = QActionGroup(menu)
        grp.setExclusive(True)
        for k in CH.ORDER:
            act = QAction("换形象 · " + CH.CHARACTERS[k]["name"], menu, checkable=True)
            act.setChecked(self.cfg.get("character") == k)
            act.triggered.connect(lambda _c=False, kk=k: self.switch_character(kk))
            grp.addAction(act)
            menu.addAction(act)

        menu.addSeparator()

        act_head = menu.addAction("摸头")
        act_head.triggered.connect(self.do_pet)
        act_feed = menu.addAction("喂食")
        act_feed.triggered.connect(self.do_feed)
        act_play = menu.addAction("陪它玩")
        act_play.triggered.connect(self.do_play)

        menu.addSeparator()

        size_menu = menu.addMenu("大小")
        size_menu.setStyleSheet(CTX_QSS)
        sgrp = QActionGroup(size_menu)
        sgrp.setExclusive(True)
        for label, val in (("小", 0.65), ("中", 1.0), ("大", 1.45), ("特大", 1.9)):
            act = QAction(label, size_menu, checkable=True)
            act.setChecked(abs(self.scale - val) < 0.01)
            act.triggered.connect(lambda _c=False, v=val: self.set_scale(v))
            sgrp.addAction(act)
            size_menu.addAction(act)

        op_menu = menu.addMenu("透明度")
        op_menu.setStyleSheet(CTX_QSS)
        ogrp = QActionGroup(op_menu)
        ogrp.setExclusive(True)
        for label, val in (("不透明", 1.0), ("稍淡", 0.85), ("半透明", 0.65), ("很淡", 0.45)):
            act = QAction(label, op_menu, checkable=True)
            act.setChecked(abs(float(self.cfg.get("opacity", 1.0)) - val) < 0.01)
            act.triggered.connect(lambda _c=False, v=val: self.set_opacity(v))
            ogrp.addAction(act)
            op_menu.addAction(act)

        # 开关类收进「行为」子菜单，主菜单更紧凑
        beh = menu.addMenu("行为")
        beh.setStyleSheet(CTX_QSS)

        top = QAction("总在最前", beh, checkable=True)
        top.setChecked(self.cfg.get("always_on_top", True))
        top.triggered.connect(self.toggle_top)
        beh.addAction(top)

        wander = QAction("自由走动", beh, checkable=True)
        wander.setChecked(self.cfg.get("wander", True))
        wander.triggered.connect(self.toggle_wander)
        beh.addAction(wander)

        follow = QAction("跟随鼠标", beh, checkable=True)
        follow.setChecked(self.cfg.get("follow_mouse", False))
        follow.triggered.connect(self.toggle_follow_mouse)
        beh.addAction(follow)

        keys = QAction("跟着敲键盘", beh, checkable=True)
        keys.setChecked(self.cfg.get("react_keys", True))
        keys.setEnabled(self.watcher.available())
        keys.triggered.connect(self.toggle_react_keys)
        beh.addAction(keys)

        warp_act = QAction("关节形变", beh, checkable=True)
        warp_act.setChecked(self.cfg.get("warp", True))
        warp_act.triggered.connect(self.toggle_warp)
        beh.addAction(warp_act)

        sit = QAction("久坐提醒", beh, checkable=True)
        sit.setChecked(self.cfg.get("sit_reminder", True))
        sit.triggered.connect(self.toggle_sit_reminder)
        beh.addAction(sit)

        menu.addSeparator()

        say = QAction("说句话", menu)
        say.triggered.connect(lambda: self.say())
        menu.addAction(say)

        stats = QAction("陪伴统计", menu)
        stats.triggered.connect(self.show_stats)
        menu.addAction(stats)

        # 版本号直接显示在菜单里，一眼看出本地是哪一版
        upd_label = "检查更新 · v%s" % APP_VERSION
        if self.upd_state == "available" and self.remote_version:
            upd_label = "发现新版本 v%s → 点击更新" % self.remote_version
        upd = QAction(upd_label, menu)
        upd.triggered.connect(self.on_menu_update)
        menu.addAction(upd)

        home = QAction("回到任务栏", menu)
        home.triggered.connect(self.go_home)
        menu.addAction(home)

        hide = QAction("隐藏到托盘", menu)
        hide.triggered.connect(self.hide)
        menu.addAction(hide)

        menu.addSeparator()
        quit_act = QAction("退出", menu)
        quit_act.triggered.connect(QApplication.quit)
        menu.addAction(quit_act)

        menu.exec_(e.globalPos())

    # ---------------- 设置 ----------------
    def set_scale(self, v):
        center = self.frameGeometry().center()
        self.scale = float(v)
        self.resize(self.size_for_scale())
        self.move(center.x() - self.width() // 2, center.y() - self.height() // 2)
        gy = self.ground_y()
        if self.y() > gy:
            self.move(self.x(), gy)
        self.save_config()

    def set_opacity(self, v):
        self.cfg["opacity"] = float(v)
        self.setWindowOpacity(float(v))
        self.save_config()

    def toggle_top(self, checked):
        self.cfg["always_on_top"] = bool(checked)
        self.apply_flags()
        self.show()
        self.save_config()

    def toggle_wander(self, checked):
        self.cfg["wander"] = bool(checked)
        if not checked:
            self.walk_left = 0
            if self.mood == "walk":
                self.set_mood("idle")
        self.save_config()

    def toggle_follow_mouse(self, checked):
        self.cfg["follow_mouse"] = bool(checked)
        if checked:
            self.cfg["wander"] = True
        self.save_config()

    def toggle_react_keys(self, checked):
        self.cfg["react_keys"] = bool(checked)
        if checked:
            self.watcher.start()
        else:
            self.watcher.stop()
            self.key_hit = 0.0
            self.key_heat = 0.0
            self.key_tilt = 0.0
            self.key_lift = 0.0
            self.key_count = 0
        self.save_config()

    def toggle_sit_reminder(self, checked):
        self.cfg["sit_reminder"] = bool(checked)
        self.sit_timer = 0.0
        self.save_config()

    def go_home(self):
        scr = QApplication.primaryScreen()
        geo = scr.availableGeometry()
        self.move(geo.right() - self.width() - 60, self.ground_y())
        self.on_ground = True
        self.kick_bounce(0.5)
        self.save_pos()

    # ---------------- 显示 / 隐藏 ----------------
    def hideEvent(self, e):
        self.watcher.stop()          # 藏起来了就不用再监听键盘
        self.bubble.hide()
        self.stats_card.hide()
        super().hideEvent(e)

    def showEvent(self, e):
        super().showEvent(e)
        if self.cfg.get("react_keys", True):
            self.watcher.start()

    # ---------------- 配置 ----------------
    def save_pos(self):
        self.cfg["pos_x"] = self.x()
        self.cfg["pos_y"] = self.y()
        self.save_config()

    # ---------------- 自动更新 ----------------
    def auto_check_update(self, silent=True):
        """后台检查更新。silent=True 时不弹窗（只在发现新版本时提示）。"""
        if self.upd_worker is not None and self.upd_worker.isRunning():
            return
        self.cfg["last_update_check"] = int(time.time())
        self.upd_state = "checking"
        self.upd_worker = UpdateWorker(HERE, mode="check", parent=self)
        self.upd_worker.checked.connect(self.on_update_checked)
        self.upd_worker.failed.connect(
            lambda msg: self.on_update_failed(msg, silent))
        self.upd_worker.finished.connect(self._upd_cleanup)
        self.upd_worker.start()

    def _upd_cleanup(self):
        w = self.upd_worker
        self.upd_worker = None
        if w is not None:
            w.deleteLater()

    def on_update_checked(self, res):
        self.upd_state = "idle"
        status = res.get("status")
        if status == "available":
            self.upd_state = "available"
            self.remote_version = res.get("remote")
            self.prompt_update(res.get("local"), res.get("remote"))
        elif status == "up_to_date":
            self.remote_version = None
            self.say("已经是最新版本啦（v%s）" % res.get("local"), 2200)
        else:
            self.say("版本信息读不到，暂时没法自动更新", 2400)

    def on_update_failed(self, msg, silent=True):
        self.upd_state = "idle"
        if not silent:
            QMessageBox.information(self, "检查更新失败", msg)
        else:
            print("[update]", msg)

    def prompt_update(self, local, remote):
        """发现新版本 → 问用户要不要更新。"""
        box = QMessageBox(self)
        box.setWindowTitle("发现新版本")
        box.setIcon(QMessageBox.Question)
        box.setText("桌宠有新版本啦：v%s → v%s" % (local, remote))
        box.setInformativeText(
            "更新会替换程序文件，并先把旧文件备份到 _backup_v%s 文件夹。\n"
            "你的设置和亲密度记录（config.json）不会被改动。\n\n"
            "更新完成后需要重启桌宠才会生效。" % (local,))
        btn_yes = box.addButton("立即更新", QMessageBox.AcceptRole)
        box.addButton("以后再说", QMessageBox.RejectRole)
        box.exec_()
        if box.clickedButton() is btn_yes:
            self.start_update()
        else:
            self.say("好吧，下次再说～", 1800)

    def start_update(self):
        if self.upd_state == "updating":
            return
        self.upd_state = "updating"
        self.say("正在下载更新，稍等一下…", 4000)
        self.upd_worker = UpdateWorker(HERE, mode="apply",
                                       remote=self.remote_version, parent=self)
        self.upd_worker.updated.connect(self.on_update_applied)
        self.upd_worker.failed.connect(lambda msg: self.on_update_failed(msg, False))
        self.upd_worker.finished.connect(self._upd_cleanup)
        self.upd_worker.start()

    def on_update_applied(self, res):
        self.upd_state = "idle"
        ver = res.get("version")
        n = len(res.get("written") or [])
        self.say("更新完成！v%s，共 %d 个文件，重启后生效～" % (ver, n), 5000)
        box = QMessageBox(self)
        box.setWindowTitle("更新完成")
        box.setIcon(QMessageBox.Information)
        box.setText("已更新到 v%s" % ver)
        box.setInformativeText(
            "共更新 %d 个文件。\n旧文件已备份到：\n%s\n\n现在重启桌宠吗？"
            % (n, res.get("backup_dir") or "（无备份）"))
        btn_now = box.addButton("立即重启", QMessageBox.AcceptRole)
        box.addButton("稍后手动重启", QMessageBox.RejectRole)
        box.exec_()
        if box.clickedButton() is btn_now:
            self.restart_app()

    def restart_app(self):
        """重启自己：启动新进程，然后退出当前进程。"""
        try:
            args = [sys.executable] + sys.argv
            # 用 DETACHED_PROCESS，避免新进程跟着旧的控制台一起退出
            flags = 0
            if os.name == "nt":
                flags = 0x00000008      # DETACHED_PROCESS
            subprocess.Popen(args, cwd=HERE, close_fds=True,
                             creationflags=flags)
        except Exception as e:
            QMessageBox.warning(self, "重启失败", "请手动关闭后重新打开：\n%s" % e)
            return
        QApplication.quit()

    def show_update_dialog(self):
        """菜单里的「检查更新」：手动触发，失败要弹窗。"""
        if self.upd_state == "checking":
            self.say("正在检查…", 1500)
            return
        self.say("正在检查更新…", 2000)
        self.auto_check_update(silent=False)

    def on_menu_update(self):
        """菜单点击：已知有新版本就直接更新，否则先检查。"""
        if self.upd_state == "available" and self.remote_version:
            self.prompt_update(APP_VERSION, self.remote_version)
        else:
            self.show_update_dialog()

    def toggle_warp(self, checked):
        """开关网格形变。关掉后回到「整张图整体动」，省一点 CPU。"""
        self.warp_on = bool(checked)
        self.cfg["warp"] = self.warp_on
        self.save_config()
        if not self.warp_on:
            # 立刻归零，避免关掉的瞬间还残留变形
            self.w_head_s = self.w_belly_s = self.w_tail_s = 0.0
            self.w_arm_l_s = self.w_arm_r_s = self.w_cheek_s = 0.0
        self.say("关节动画已开启" if self.warp_on else "关节动画已关闭", 1800)

    def save_config(self):
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, ensure_ascii=False, indent=2)
        except Exception:
            pass


CTX_QSS = """
QMenu {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FFFDF8, stop:1 #FFF6E4);
    border: 1px solid #F0DCAE;
    border-radius: 12px;
    padding: 7px 6px;
    font-family: "Microsoft YaHei";
    font-size: 12px;
    color: #4A3A2C;
}
QMenu::item {
    padding: 5px 24px 5px 24px;
    border-radius: 7px;
    margin: 1px 3px;
}
QMenu::item:selected {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FFEFC4, stop:1 #FFE0A4);
    color: #8A5A12;
}
QMenu::item:disabled {
    color: #C0AE92;
    background: transparent;
}
QMenu::separator {
    height: 1px;
    background: #F1E3C6;
    margin: 6px 12px;
}
QMenu::indicator {
    width: 14px;
    height: 14px;
    left: 7px;
}
QMenu::indicator:unchecked {
    background: transparent;
    border: 1px solid #E6D2A8;
    border-radius: 4px;
}
QMenu::indicator:checked {
    background: qradialgradient(cx:0.5, cy:0.5, radius:0.5,
                                stop:0 #FFC24E, stop:1 #FF9E3D);
    border: 1px solid #E8963A;
    border-radius: 4px;
}
QMenu::right-arrow {
    width: 9px;
    height: 9px;
    margin-right: 8px;
}
QMenu::scroller {
    height: 18px;
}
"""


# --------------------------------------------------------------------------- #
# 托盘
# --------------------------------------------------------------------------- #
def make_icon(key):
    return QIcon(CH.preview_pixmap(key, 64))


def main():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    # 单实例保护：避免重复双击启动出多个桌宠
    from PyQt5.QtCore import QSharedMemory
    guard = QSharedMemory("XiaoYiDesktopPet_SingleInstance_v1")
    if not guard.create(1):
        guard.attach()
        guard.detach()
        if not guard.create(1):
            return
    app._pet_guard = guard

    cfg = dict(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception:
            pass

    pet = PetWindow(cfg)

    # 初始位置
    if cfg.get("pos_x") is None or cfg.get("pos_y") is None:
        geo = QApplication.primaryScreen().availableGeometry()
        pet.move(geo.right() - pet.width() - 80, pet.ground_y())
    else:
        pet.move(int(cfg["pos_x"]), int(cfg["pos_y"]))
        gy = pet.ground_y()
        if pet.y() > gy:
            pet.move(pet.x(), gy)
    pet.show()
    pet.raise_()
    pet.save_pos()

    # 托盘
    tray = QSystemTrayIcon(make_icon(cfg.get("character", "dragon")), app)
    tray.setToolTip("桌宠 · " + CH.CHARACTERS[cfg.get("character", "dragon")]["name"])

    tmenu = QMenu()
    tmenu.setStyleSheet(CTX_QSS)

    a_show = QAction("显示 / 隐藏", tmenu)
    a_show.triggered.connect(lambda: (pet.show(), pet.raise_(), pet.activateWindow())
                             if not pet.isVisible() else pet.hide())
    tmenu.addAction(a_show)

    a_switch = QAction("切换形象", tmenu)
    a_switch.triggered.connect(pet.switch_character)
    tmenu.addAction(a_switch)

    a_pet = QAction("摸头", tmenu)
    a_pet.triggered.connect(pet.do_pet)
    tmenu.addAction(a_pet)

    a_feed = QAction("喂食", tmenu)
    a_feed.triggered.connect(pet.do_feed)
    tmenu.addAction(a_feed)

    a_say = QAction("说句话", tmenu)
    a_say.triggered.connect(lambda: pet.say())
    tmenu.addAction(a_say)

    a_home = QAction("回到任务栏", tmenu)
    a_home.triggered.connect(pet.go_home)
    tmenu.addAction(a_home)

    a_upd = QAction("检查更新 · v%s" % APP_VERSION, tmenu)
    a_upd.triggered.connect(pet.on_menu_update)
    tmenu.addAction(a_upd)

    a_keys = QAction("跟着敲键盘", tmenu, checkable=True)
    a_keys.setChecked(cfg.get("react_keys", True))
    a_keys.setEnabled(pet.watcher.available())
    a_keys.triggered.connect(pet.toggle_react_keys)
    tmenu.addAction(a_keys)

    tmenu.addSeparator()
    a_quit = QAction("退出", tmenu)
    a_quit.triggered.connect(app.quit)
    tmenu.addAction(a_quit)

    tray.setContextMenu(tmenu)

    def on_tray(reason):
        if reason == QSystemTrayIcon.Trigger:
            pet.set_mood("happy")
            pet.say()

    tray.activated.connect(on_tray)
    tray.show()

    # 形象切换时同步托盘图标
    _orig_switch = pet.switch_character

    def switch_and_sync(key=None):
        _orig_switch(key)
        k = pet.cfg.get("character", "dragon")
        tray.setIcon(make_icon(k))
        tray.setToolTip("桌宠 · " + CH.CHARACTERS[k]["name"])

    pet.switch_character = switch_and_sync

    pet.schedule_think()

    # 启动问候：结合时段与亲密度
    def greet():
        tod = sensors.time_of_day()
        pool = sensors.TIME_GREETING.get(tod, [])
        name = CH.CHARACTERS[cfg.get("character", "dragon")]["name"]
        lv = affinity_level(cfg.get("affinity", 0))[0]
        if pool:
            text = random.choice(pool)
            if lv >= 2:
                text = "%s～我是%s，我们又见面啦！" % (text, name)
            pet.say(text)
        else:
            pet.say("你好呀～我是" + name)

    QTimer.singleShot(900, greet)

    # 上次自动更新过 → 告诉用户新版本已生效
    def announce_update():
        info = updater.consume_marker(HERE)
        if info and info.get("to"):
            pet.say("更新到 v%s 啦，看看有什么新变化～" % info["to"], 4200)

    QTimer.singleShot(2600, announce_update)

    # 启动后延迟自动检查更新（先让形象出来，别抢启动动画）
    def kick_update():
        if not cfg.get("auto_update", True):
            return
        # 24 小时内查过就不再查，避免频繁启动时反复请求
        last = int(cfg.get("last_update_check") or 0)
        if time.time() - last < 24 * 3600:
            return
        pet.auto_check_update(silent=True)

    QTimer.singleShot(7000, kick_update)

    # 退出时保存位置与状态
    def on_quit():
        pet.save_pos()
        try:
            tray.hide()
        except Exception:
            pass

    app.aboutToQuit.connect(on_quit)

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
