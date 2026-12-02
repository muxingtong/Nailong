# -*- coding: utf-8 -*-
"""
形变场（mesh warp）—— 让一整张平面立绘拥有「关节」。

为什么要这么做
--------------
立绘是一张 PNG，没有骨骼。想让它歪头、摆尾巴、肚子鼓，最直觉的做法是把图
切成几块分别动，但硬切必然在接缝处露馅，与「和官方一模一样」冲突。

这里的做法是不动刀：整张图仍然是一张图，只把绘制区域划成小格，给每一格算
一个位移量，格子各自平移一点点。位移全部为 0 时，格子拼回去就是原图——
逐像素一致，等于没做形变。

所以：
  · 静止（所有参数为 0）→ 调用方直接整图贴，根本不走这里，保证绝对一致
  · 有动作 → 走网格路径，靠位移场做出连续形变，没有接缝

为什么是「平移」而不是「透视」
-----------------------------
试过逐格 quadToQuad（透视变换），720 格要 17ms，撑不住 60fps。
逐格 drawPixmap(dst, pm, src) 只做平移+缩放，720 格只要 1.3ms。
在 28x34 的密度下，相邻格的位移差不到 1 像素，肉眼看是连续形变，
看不出格子感。
"""

from math import cos, radians, sin

from PyQt5.QtCore import QRectF
from PyQt5.QtGui import QTransform

# --------------------------------------------------------------------------- #
# 各形象的「关节」位置（归一化坐标，0..1，相对立绘自身）
#
# 这些数字是对着立绘量出来的，不是随便填的：
#   head      头部椭圆（中心 + 半径）与脖子支点
#   belly     肚子（奶白色那块）中心与半径
#   tail      尾巴根部与影响范围
#   arm_l/r   两只前爪的肩部支点与影响范围
#   cheek     两侧脸颊中心
# --------------------------------------------------------------------------- #
LANDMARKS = {
    # 奶龙：579x847，站立，左前爪举起，尾巴在左下
    "dragon": {
        "head":  {"cx": 0.52, "cy": 0.21, "rx": 0.34, "ry": 0.23, "pivot": (0.52, 0.44)},
        "belly": {"cx": 0.52, "cy": 0.63, "rx": 0.21, "ry": 0.24},
        "tail":  {"root": (0.16, 0.70), "reach": 0.26},
        "arm_l": {"pivot": (0.24, 0.50), "reach": 0.18},   # 画面左侧（举起的那只）
        "arm_r": {"pivot": (0.83, 0.52), "reach": 0.18},   # 画面右侧
        "cheek": [(0.31, 0.31), (0.73, 0.34)],
    },
    # 奶蛋：209x251，蛋形，几乎就是个球
    "egg": {
        "head":  {"cx": 0.50, "cy": 0.22, "rx": 0.34, "ry": 0.22, "pivot": (0.50, 0.42)},
        "belly": {"cx": 0.50, "cy": 0.60, "rx": 0.24, "ry": 0.26},
        "tail":  {"root": (0.50, 0.80), "reach": 0.14},
        "arm_l": {"pivot": (0.18, 0.52), "reach": 0.14},
        "arm_r": {"pivot": (0.82, 0.52), "reach": 0.14},
        "cheek": [(0.30, 0.34), (0.70, 0.34)],
    },
}

# 没有专门量过的形象，就用奶龙的骨架顶着，至少不会崩
_FALLBACK = LANDMARKS["dragon"]


def landmarks_for(key):
    return LANDMARKS.get(key, _FALLBACK)


# --------------------------------------------------------------------------- #
# 工具函数
# --------------------------------------------------------------------------- #
def _clamp01(x):
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def _smoothstep(x):
    """0..1 平滑过渡，两端导数为 0，不会出现折角。"""
    x = _clamp01(x)
    return x * x * (3.0 - 2.0 * x)


def _falloff(dx, dy, rx, ry):
    """椭圆内的衰减：中心 1，边缘 0。"""
    if rx <= 0 or ry <= 0:
        return 0.0
    d = ((dx / rx) ** 2 + (dy / ry) ** 2) ** 0.5
    return _smoothstep(1.0 - d)


def _rotate_about(px, py, cx, cy, deg):
    """把点绕 (cx,cy) 转 deg 度，返回旋转后的坐标。"""
    if deg == 0.0:
        return px, py
    r = radians(deg)
    c, s = cos(r), sin(r)
    dx, dy = px - cx, py - cy
    return cx + dx * c - dy * s, cy + dx * s + dy * c


# --------------------------------------------------------------------------- #
# 形变场
# --------------------------------------------------------------------------- #
class WarpField(object):
    """把一组「动画参数」翻译成逐点的位移。

    参数全部是 0 时 active 为 False，调用方应当跳过形变、直接整图贴图。
    """

    # 各自由度的幅度（归一化单位，1.0 约等于整个立绘宽度）
    HEAD_TILT_DEG = 17.0     # 歪头角度
    TAIL_DEG = 30.0          # 尾巴摆角
    ARM_DEG = 26.0           # 手臂摆角
    BELLY_SCALE = 0.155      # 肚子鼓起幅度
    CHEEK_SCALE = 0.115      # 脸颊鼓起幅度

    def __init__(self, key, head_tilt=0.0, belly=0.0, tail=0.0,
                 arm_l=0.0, arm_r=0.0, cheek=0.0):
        self.lm = landmarks_for(key)
        self.head_tilt = head_tilt     # -1..1 → 角度
        self.belly = belly             # -1..1（正=鼓起来）
        self.tail = tail               # -1..1
        self.arm_l = arm_l
        self.arm_r = arm_r
        self.cheek = cheek             # 0..1

    def active(self, eps=1e-4):
        return (abs(self.head_tilt) > eps or abs(self.belly) > eps
                or abs(self.tail) > eps or abs(self.arm_l) > eps
                or abs(self.arm_r) > eps or abs(self.cheek) > eps)

    # -- 各自由度的位移贡献 -------------------------------------------- #
    def _head(self, u, v):
        h = self.lm["head"]
        w = _falloff(u - h["cx"], v - h["cy"], h["rx"], h["ry"])
        if w <= 0.0:
            return 0.0, 0.0
        # 越靠下越贴近脖子，越不该动：用 v 再压一次权重
        neck = _smoothstep((h["pivot"][1] + 0.04 - v) / 0.20)
        w *= neck
        if w <= 0.0:
            return 0.0, 0.0
        px, py = h["pivot"]
        nx, ny = _rotate_about(u, v, px, py,
                               self.head_tilt * self.HEAD_TILT_DEG)
        return (nx - u) * w, (ny - v) * w

    def _belly(self, u, v):
        b = self.lm["belly"]
        w = _falloff(u - b["cx"], v - b["cy"], b["rx"], b["ry"])
        if w <= 0.0:
            return 0.0, 0.0
        # 从中心向外推（正=鼓），横竖幅度不同，肚子更像肚子
        return ((u - b["cx"]) * self.belly * self.BELLY_SCALE * 1.35 * w,
                (v - b["cy"]) * self.belly * self.BELLY_SCALE * 0.85 * w)

    def _tail(self, u, v):
        t = self.lm["tail"]
        rx, ry = t["root"]
        d = ((u - rx) ** 2 + ((v - ry) * 1.6) ** 2) ** 0.5
        if d > t["reach"]:
            return 0.0, 0.0
        # 离根部越远摆得越多
        w = _smoothstep(1.0 - d / t["reach"])
        if w <= 0.0:
            return 0.0, 0.0
        nx, ny = _rotate_about(u, v, rx, ry, self.tail * self.TAIL_DEG)
        return (nx - u) * w, (ny - v) * w

    def _arm(self, u, v, spec, amount):
        if amount == 0.0:
            return 0.0, 0.0
        px, py = spec["pivot"]
        d = ((u - px) ** 2 + (v - py) ** 2) ** 0.5
        if d > spec["reach"]:
            return 0.0, 0.0
        w = _smoothstep(1.0 - d / spec["reach"])
        if w <= 0.0:
            return 0.0, 0.0
        nx, ny = _rotate_about(u, v, px, py, amount * self.ARM_DEG)
        return (nx - u) * w, (ny - v) * w

    def _cheeks(self, u, v):
        if self.cheek == 0.0:
            return 0.0, 0.0
        dx = dy = 0.0
        for cx, cy in self.lm["cheek"]:
            w = _falloff(u - cx, v - cy, 0.13, 0.10)
            if w <= 0.0:
                continue
            dx += (u - cx) * self.cheek * self.CHEEK_SCALE * w
            dy += (v - cy) * self.cheek * self.CHEEK_SCALE * 0.8 * w
        return dx, dy

    def offset(self, u, v):
        """返回 (du, dv)，归一化单位。"""
        ax = ay = 0.0
        for dx, dy in (self._head(u, v), self._belly(u, v), self._tail(u, v),
                       self._arm(u, v, self.lm["arm_l"], self.arm_l),
                       self._arm(u, v, self.lm["arm_r"], self.arm_r),
                       self._cheeks(u, v)):
            ax += dx
            ay += dy
        return ax, ay


# --------------------------------------------------------------------------- #
# 网格绘制
# --------------------------------------------------------------------------- #
DEFAULT_COLS = 20
DEFAULT_ROWS = 24


def draw_warped(painter, pm, rect, field, cols=DEFAULT_COLS, rows=DEFAULT_ROWS):
    """把 pm 按 rect 铺开，并按 field 的位移场逐格仿射贴图。

    为什么用「仿射」而不是「整格平移」：
    只平移的话，相邻格位移不同就会在边界拉开一条缝，位移大的地方会出现横向
    条纹（尾巴、肚子最先崩）。改成按四角位移算仿射矩阵，格子的边界会跟着一
    起移动、彼此仍然贴合，看起来才是连续的形变。

    性能：20x24=480 格，440px 高约 3.6ms/帧，60fps 下占 1/4 预算，可接受。

    rect 是目标矩形（设计坐标系），pm 是（可能已预缩放的）立绘贴图。
    调用前 painter 的变换（呼吸缩放、倾斜等）保持不变，这里只负责网格。
    """
    x0, y0 = rect.x(), rect.y()
    w, h = rect.width(), rect.height()
    pw, ph = pm.width(), pm.height()

    sw = pw / float(cols)
    sh = ph / float(rows)
    dw = w / float(cols)
    dh = h / float(rows)

    # 源格多取半像素，目标格多画一点，双保险盖住亚像素缝
    sx = sw + 0.5
    sy = sh + 0.5

    for cy in range(rows):
        v0 = cy / float(rows)
        v1 = (cy + 1) / float(rows)
        for cx in range(cols):
            u0 = cx / float(cols)
            u1 = (cx + 1) / float(cols)

            # 三个角的位移（左上、右上、左下）足以确定仿射矩阵
            d00 = field.offset(u0, v0)
            d10 = field.offset(u1, v0)
            d01 = field.offset(u0, v1)

            ax = x0 + (cx + d00[0] * cols) * dw
            ay = y0 + (cy + d00[1] * rows) * dh
            bx = x0 + (cx + 1 + d10[0] * cols) * dw
            by = y0 + (cy + d10[1] * rows) * dh
            cx2 = x0 + (cx + d01[0] * cols) * dw
            cy2 = y0 + (cy + 1 + d01[1] * rows) * dh

            if (abs(bx - ax - dw) < 1e-9 and abs(by - ay) < 1e-9
                    and abs(cx2 - ax) < 1e-9 and abs(cy2 - ay - dh) < 1e-9):
                # 这一格没动，走最便宜的路径
                painter.drawPixmap(
                    _rect(ax, ay, dw + 0.35, dh + 0.35),
                    pm,
                    _rect(cx * sw, cy * sh, sx, sy))
                continue

            t = QTransform((bx - ax) / sw, (by - ay) / sw,
                           (cx2 - ax) / sh, (cy2 - ay) / sh,
                           ax, ay)
            painter.save()
            painter.setTransform(t, True)
            painter.drawPixmap(_rect(0, 0, sx, sy),
                               pm, _rect(cx * sw, cy * sh, sx, sy))
            painter.restore()


def _rect(x, y, w, h):
    return QRectF(x, y, w, h)
