# -*- coding: utf-8 -*-
"""
形象模块 —— 使用官方/原版透明立绘，保证与真实形象一致。

与旧版（纯代码矢量绘制）的区别：
  · 形象本体来自 assets/ 下的透明 PNG 立绘，形状、配色、五官与原版完全一致
  · 代码只负责“动起来”：呼吸缩放、眨眼遮罩、视线游移、跳一下
  · 眼睛位置由立绘自动测量，眨眼时在该位置贴一个与肤色一致的“眼皮”

设计坐标系：DESIGN_W x DESIGN_H，脚底基线 y = DESIGN_BASE。
立绘按“高度自适应 + 底部对齐”摆放，因此不同形象的相对大小自然协调。
"""

import json
import math
import os

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import (QColor, QImage, QPainter, QPainterPath, QPen, QPixmap)

import warp

HERE = os.path.dirname(os.path.abspath(__file__))
ASSET_DIR = os.path.join(HERE, "assets")

# 设计坐标系（与旧版保持一致，便于 main.py 无需改动尺寸逻辑）
DESIGN_W = 200.0
DESIGN_H = 220.0
DESIGN_BASE = 210.0


# --------------------------------------------------------------------------- #
# 立绘资源
# --------------------------------------------------------------------------- #
class Sprite(object):
    """一张透明立绘 + 它的眨眼信息。"""

    def __init__(self, path, height, eye_boxes, lid_color, lid_radius):
        self.path = path
        self.image = QImage(path)
        if self.image.isNull():
            raise IOError("无法加载立绘: %s" % path)
        self.pixmap = QPixmap.fromImage(self.image)
        self.height = float(height)
        # 立绘自身像素尺寸，用于把眼睛坐标换算成比例
        self.iw = float(self.image.width())
        self.ih = float(self.image.height())
        # eye_boxes: [(x, y, r), ...] 立绘像素坐标
        self.eye_boxes = eye_boxes
        self.lid_color = QColor(lid_color)
        self.lid_radius = lid_radius


def _blobs(mask):
    """把二值图切成连通域，返回每个域的包围盒与质心。"""
    h, w = len(mask), len(mask[0])
    seen = [[False] * w for _ in range(h)]
    out = []
    for y0 in range(h):
        row = mask[y0]
        for x0 in range(w):
            if not row[x0] or seen[y0][x0]:
                continue
            stack = [(y0, x0)]
            seen[y0][x0] = True
            n = 0
            sx = sy = 0
            xmin, xmax, ymin, ymax = x0, x0, y0, y0
            while stack:
                y, x = stack.pop()
                n += 1
                sx += x
                sy += y
                if x < xmin:
                    xmin = x
                if x > xmax:
                    xmax = x
                if y < ymin:
                    ymin = y
                if y > ymax:
                    ymax = y
                for dy in (-1, 0, 1):
                    ny = y + dy
                    if ny < 0 or ny >= h:
                        continue
                    nrow = mask[ny]
                    for dx in (-1, 0, 1):
                        nx = x + dx
                        if 0 <= nx < w and nrow[nx] and not seen[ny][nx]:
                            seen[ny][nx] = True
                            stack.append((ny, nx))
            out.append(dict(n=n, x0=xmin, x1=xmax, y0=ymin, y1=ymax,
                            cx=sx / float(n), cy=sy / float(n)))
    return out


def _measure_eye_boxes(path, iris=True, dark_thresh=100):
    """
    从立绘中量出两只眼睛的圆心与半径（立绘像素坐标）。

    用连通域而非简单阈值：先找候选团块，再挑“大小接近、左右分开、
    纵向高度接近”的一对，避免把鼻孔/爪尖/阴影误当成眼睛。
    """
    img = QImage(path)
    if img.isNull():
        return []
    img = img.convertToFormat(QImage.Format_RGBA8888)
    w, h = img.width(), img.height()
    ylim = int(h * 0.62)          # 眼睛一定在上半部分

    mask = []
    for y in range(h):
        row = []
        for x in range(w):
            c = img.pixelColor(x, y)
            ok = False
            if c.alpha() >= 200:
                r, g, b = c.red(), c.green(), c.blue()
                if iris:
                    ok = g > 90 and g > r + 22 and g > b + 35
                else:
                    ok = r < dark_thresh and g < dark_thresh and b < dark_thresh
            row.append(ok and y < ylim)
        mask.append(row)

    cand = [b for b in _blobs(mask) if b["n"] >= 25]
    if len(cand) < 2:
        return []
    cand.sort(key=lambda b: -b["n"])
    cand = cand[:6]

    best, best_score = None, None
    for i in range(len(cand)):
        for j in range(i + 1, len(cand)):
            p, q = cand[i], cand[j]
            if abs(p["cx"] - q["cx"]) < w * 0.15:      # 必须左右分开
                continue
            ratio = min(p["n"], q["n"]) / float(max(p["n"], q["n"]))
            dy = abs(p["cy"] - q["cy"]) / float(h)
            score = ratio * 2.0 - dy * 3.0 + (p["n"] + q["n"]) / 4000.0
            if best_score is None or score > best_score:
                best, best_score = (p, q), score
    if not best:
        return []

    boxes = []
    for b in best:
        rx = (b["x1"] - b["x0"] + 1) / 2.0
        ry = (b["y1"] - b["y0"] + 1) / 2.0
        boxes.append((b["cx"], b["cy"], max(rx, ry)))
    boxes.sort(key=lambda t: t[0])
    return boxes


def _load_meta():
    p = os.path.join(ASSET_DIR, "sprites.json")
    if os.path.exists(p):
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


_META = _load_meta()


def _make(key, filename, height, lid_color, lid_radius, iris):
    path = os.path.join(ASSET_DIR, filename)
    boxes = _measure_eye_boxes(path, iris=iris)
    return Sprite(path, height, boxes, lid_color, lid_radius)


# --------------------------------------------------------------------------- #
# 注册表
# --------------------------------------------------------------------------- #
# height   —— 立绘在设计坐标系里的高度（脚底对齐 DESIGN_BASE）
# lid_color—— 眨眼时眼皮的颜色（取自立绘脸部肤色，保证遮盖自然）
# --------------------------------------------------------------------------- #
_SPRITES = {}


def get_sprite(key):
    if key in _SPRITES:
        return _SPRITES[key]
    cfg = CHARACTERS[key]
    s = _make(key, cfg["file"], cfg["height"], cfg["lid_color"], cfg["lid_radius"], cfg["iris"])
    _SPRITES[key] = s
    return s


CHARACTERS = {
    "dragon": {
        "name": "奶龙",
        "label": "官方形象",
        "file": "nailong.png",
        "height": 196.0,          # 立绘高 / 设计高 ≈ 0.89
        "lid_color": "#FFD24A",
        "lid_radius": 1.12,
        "iris": True,
    },
    "egg": {
        "name": "奶蛋",
        "label": "二创形象",
        "file": "naidan.png",
        "height": 150.0,
        "lid_color": "#F2CE4E",
        "lid_radius": 1.15,
        "iris": False,
    },
}

ORDER = ["dragon", "egg"]


# --------------------------------------------------------------------------- #
# 高质量缩放缓存
# --------------------------------------------------------------------------- #
# 立绘原始分辨率很高（奶龙 579x847），而屏幕上一帧只需要 200 上下像素。
# 如果每帧都把原图交给 drawPixmap 缩小，Qt 每帧都要做一次双线性降采样，
# 边缘会发虚、细节会糊掉。这里按“设备像素高度”预先缩好一张，
# 之后每帧只是接近 1:1 地贴上去，轮廓和五官明显更锐利。
_SCALED = {}
_SCALED_MAX = 10


def get_pixmap(key, px_scale=1.0):
    """取一张按设备像素预缩放的立绘（带缓存）。

    px_scale —— 1 个设计单位对应多少设备像素（= 窗口缩放 * 屏幕 DPR）。
    """
    sprite = get_sprite(key)
    # 多留 8% 余量：呼吸/伸懒腰会让画面略微放大，避免放大时重新变糊
    h = max(24, int(round(sprite.height * max(0.2, px_scale) * 1.08)))
    ck = (key, h)
    pm = _SCALED.get(ck)
    if pm is not None:
        return pm
    pm = sprite.pixmap.scaledToHeight(h, Qt.SmoothTransformation)
    if len(_SCALED) >= _SCALED_MAX:
        _SCALED.clear()
    _SCALED[ck] = pm
    return pm


# --------------------------------------------------------------------------- #
# 绘制
# --------------------------------------------------------------------------- #
def _draw_lids(painter, sprite, rect, close):
    """在立绘上盖一层眼皮，close: 0(全睁) .. 1(全闭)。"""
    if close <= 0.02:
        return
    for (ex, ey, er) in sprite.eye_boxes:
        # 立绘像素 -> 屏幕坐标
        cx = rect.left() + ex / sprite.iw * rect.width()
        cy = rect.top() + ey / sprite.ih * rect.height()
        rx = er * sprite.lid_radius / sprite.iw * rect.width()
        ry = er * sprite.lid_radius / sprite.ih * rect.height()

        painter.setPen(Qt.NoPen)
        painter.setBrush(sprite.lid_color)
        # 眼皮从上方压下：用一个以眼睛中心为基准的椭圆，按 close 高度裁切
        h = ry * 2.0 * close
        painter.drawEllipse(QPointF(cx, cy - ry + h / 2.0), rx, h / 2.0 + 0.6)

        # 闭眼时画一条眼缝，避免看起来像“糊了一块”
        if close > 0.86:
            painter.setBrush(QColor(120, 92, 40, 110))
            painter.drawEllipse(QPointF(cx, cy + ry * 0.18), rx * 0.72, max(1.0, ry * 0.14))


def _draw_smile_eyes(painter, sprite, rect, amount=1.0, color=QColor(62, 44, 24)):
    """
    把眼睛换成弯弯的月牙（^^），用于被摸头/开心到眯眼。

    做法：先用眼皮色把原来的黑眼珠盖掉，再画一条向上拱的弧线。
    直接画深色弧线是看不出来的——立绘的眼珠本来就是深色。

    amount 0..1 控制过渡：0 时几乎不画，1 时完全变成月牙。
    原来是二值切换（>0.5 才画），会“啪”地一下跳成月牙；
    这里把盖眼和弧线都做成渐进，看起来像眼睛先眯起来、再弯上去。
    """
    if not sprite.eye_boxes or amount <= 0.02:
        return
    w = rect.width()
    h = rect.height()

    # 盖眼：在很短的区间内完成（0..0.22），避免露出黑眼珠
    cover = min(1.0, amount / 0.22)

    # 弧线：几乎同步浮现（0.04 起），避免出现“眼睛全白”的空档
    arc = max(0.0, min(1.0, (amount - 0.04) / 0.96))
    bow = 0.50 + 0.45 * arc          # 起拱高度
    stroke = max(1.8, w * 0.026) * (0.70 + 0.30 * arc)
    alpha = int(255 * (0.60 + 0.40 * arc))
    pen = QPen(QColor(color.red(), color.green(), color.blue(), alpha),
               stroke, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)

    for (ex, ey, er) in sprite.eye_boxes:
        cx = rect.left() + ex / sprite.iw * w
        cy = rect.top() + ey / sprite.ih * h
        r = er / sprite.iw * w

        # 1) 盖掉原眼珠（稍微放大一点，保证边缘不留黑边）
        if cover > 0:
            c = QColor(sprite.lid_color)
            c.setAlpha(int(255 * cover))
            painter.setPen(Qt.NoPen)
            painter.setBrush(c)
            painter.drawEllipse(QPointF(cx, cy), r * 1.18, r * 1.12)

        # 2) 画月牙
        if arc > 0:
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            path = QPainterPath()
            path.moveTo(cx - r * 0.95, cy + r * 0.30)
            path.quadTo(cx, cy - r * bow * 2.0, cx + r * 0.95, cy + r * 0.30)
            painter.drawPath(path)



def _draw_hearts(painter, cx, top, amount, t, w):
    """头顶飘出的爱心，amount 0..1 控制数量与透明度。"""
    if amount <= 0.02:
        return
    painter.setPen(Qt.NoPen)
    for i in range(3):
        phase = (t * 0.55 + i * 0.33) % 1.0
        alpha = int(200 * amount * (1.0 - phase) * min(1.0, phase * 5))
        if alpha <= 4:
            continue
        size = w * (0.030 + 0.012 * i)
        x = cx + math.sin(phase * 6.0 + i * 2.1) * w * 0.16
        y = top + phase * w * 0.22
        painter.setBrush(QColor(255, 108, 138, alpha))
        # 两个圆 + 一个三角，拼成小爱心
        painter.drawEllipse(QPointF(x - size * 0.42, y), size * 0.52, size * 0.52)
        painter.drawEllipse(QPointF(x + size * 0.42, y), size * 0.52, size * 0.52)
        path = QPainterPath()
        path.moveTo(x - size * 0.92, y + size * 0.20)
        path.lineTo(x + size * 0.92, y + size * 0.20)
        path.lineTo(x, y + size * 1.35)
        path.closeSubpath()
        painter.drawPath(path)


def draw_character(painter, key, mood="idle", blink=0.0, look=0.0, t=0.0,
                   breath=1.0, bob=0.0, squash=0.0, tilt=0.0,
                   stretch=0.0, smile_eyes=0.0, hearts=0.0, yawn=0.0,
                   px_scale=1.0, sleep_sink=0.0,
                   dx=0.0, roll=0.0, cover_eyes=0.0, dizzy=0.0,
                   head_tilt=0.0, belly=0.0, tail=0.0,
                   arm_l=0.0, arm_r=0.0, cheek=0.0):
    """
    在设计坐标系（DESIGN_W x DESIGN_H，脚底 y=DESIGN_BASE）中绘制形象。

    breath     —— 呼吸缩放（1.0 = 原样）
    bob        —— 上下起伏（设计坐标单位，负值向上）
    squash     —— 落地挤压量 0..1（落地瞬间横向撑开、纵向压扁）
    tilt       —— 以脚底为支点的左右倾斜角度（度，正数向右倒）
    stretch    —— 伸懒腰拉伸 0..1（纵向拉长、横向收窄）
    smile_eyes —— 眯眼笑 0..1（把眼睛换成月牙）
    hearts     —— 头顶爱心 0..1
    yawn       —— 打哈欠 0..1（会轻微眯眼并仰头）
    sleep_sink —— 睡着瘫软 0..1（整体下沉、横向摊开一点）
    dx         —— 整体横向偏移（设计坐标单位；扭动 / 探头 / 躲闪）
    roll       —— 打滚旋转角（度，绕身体中心）
    cover_eyes —— 捂眼睛 0..1（用爪/翅膀挡住眼睛）
    dizzy      —— 晕眩 0..1（眼睛变成转圈圈）

    以下为「网格形变」参数，用来给平面立绘造出关节（见 warp.py）。
    全部为 0 时直接整图贴图，结果与原图逐像素一致：
    head_tilt  —— 歪头 -1..1
    belly      —— 肚子鼓起 / 收回 -1..1
    tail       —— 尾巴摆动 -1..1
    arm_l/r    —— 左 / 右前爪挥动 -1..1
    cheek      —— 脸颊鼓起 0..1
    """
    sprite = get_sprite(key)
    h = sprite.height
    w = h * sprite.iw / sprite.ih

    cx = DESIGN_W / 2.0
    # 睡着时重心下沉，贴着地面摊下去一点，像真的放松了
    base = DESIGN_BASE + bob + sleep_sink * h * 0.035

    # 呼吸：以脚底为支点做竖向缩放，横向轻微反向补偿，显得 Q 弹
    sy = breath * (1.0 + squash * 0.10)
    sx = (1.0 + (1.0 - breath) * 0.55) * (1.0 - squash * 0.07)

    # 睡着：略压扁、略放宽，视觉上“卸了力”
    if sleep_sink > 0:
        sy *= 1.0 - sleep_sink * 0.045
        sx *= 1.0 + sleep_sink * 0.035

    # 伸懒腰：明显拉长变瘦，配合轻微仰头
    if stretch > 0:
        sy *= 1.0 + stretch * 0.13
        sx *= 1.0 - stretch * 0.075

    # 打哈欠：身体略沉一点
    if yawn > 0:
        sy *= 1.0 - yawn * 0.03


    painter.save()
    painter.translate(cx + dx, base)
    if tilt:
        painter.rotate(tilt)          # 以脚底为支点左右摇晃
    if stretch > 0:
        painter.rotate(-stretch * 2.2)   # 伸懒腰时稍微后仰
    painter.scale(sx, sy)
    painter.translate(-cx, -base)

    # 打滚：绕身体中心转一整圈（以脚底为支点会看着像倒了，所以换中心）
    if roll:
        body_cy = base - h * 0.5
        painter.translate(cx, body_cy)
        painter.rotate(roll)
        painter.translate(-cx, -body_cy)

    rect = QRectF(cx - w / 2.0, base - h, w, h)

    # 视线游移：整体轻微横向位移
    if look:
        painter.translate(look * w * 0.012, 0)

    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
    # 用预缩放的立绘贴图：几乎 1:1，边缘不发虚
    pm = get_pixmap(key, px_scale)

    # 网格形变：只有在真的需要变形时才走网格路径。
    # 参数全 0 时走下面的整图贴图 —— 那条路径和以前完全一样，
    # 所以静止状态的像素结果不会有任何改变。
    field = warp.WarpField(key, head_tilt=head_tilt, belly=belly, tail=tail,
                           arm_l=arm_l, arm_r=arm_r, cheek=cheek)
    if field.active():
        warp.draw_warped(painter, pm, rect, field)
    else:
        painter.drawPixmap(rect, pm, QRectF(pm.rect()))

    # 眨眼 / 眯眼（盖眼皮）
    close = 0.0
    if mood == "sleep":
        close = 1.0
    elif blink > 0.02:
        close = min(1.0, blink)

    # 晕眩优先：眼睛变成转圈圈（@@ 效果）
    if dizzy > 0.02 and mood != "sleep":
        _draw_dizzy_eyes(painter, sprite, rect, dizzy, t)
    elif cover_eyes > 0.02 and mood != "sleep":
        # 捂眼：眼睛闭上，再画两只爪子盖上去
        _draw_lids(painter, sprite, rect, max(close, cover_eyes))
        _draw_cover_paws(painter, sprite, rect, cover_eyes)
    # 眯眼笑优先于眼皮：直接把眼睛换成月牙（amount 控制过渡，不再二值跳变）
    elif smile_eyes > 0.02 and mood != "sleep":
        _draw_smile_eyes(painter, sprite, rect, smile_eyes)
    elif yawn > 0.3 and mood != "sleep":
        # 打哈欠：眼睛眯到一半
        _draw_lids(painter, sprite, rect, max(close, yawn * 0.85))
    elif close > 0:
        _draw_lids(painter, sprite, rect, close)

    # 爱心
    if hearts > 0.02:
        _draw_hearts(painter, cx, base - h - w * 0.02, hearts, t, w)

    painter.restore()


def _draw_dizzy_eyes(painter, sprite, rect, amount, t):
    """晕眩：把眼睛换成两个转圈圈的螺旋（卡通里常见的 @@）。"""
    if not sprite.eye_boxes:
        return
    w = rect.width()
    h = rect.height()
    for (ex, ey, er) in sprite.eye_boxes:
        cx = rect.left() + ex / sprite.iw * w
        cy = rect.top() + ey / sprite.ih * h
        r = er / sprite.iw * w

        # 先盖掉原眼珠
        painter.setPen(Qt.NoPen)
        painter.setBrush(sprite.lid_color)
        painter.drawEllipse(QPointF(cx, cy), r * 1.18, r * 1.12)

        # 螺旋线
        pen = QPen(QColor(96, 74, 42), max(1.2, w * 0.017),
                   Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        path = QPainterPath()
        turns = 2.1
        steps = 26
        spin = t * 7.0 * (1 if amount > 0 else 0)
        for i in range(steps + 1):
            u = i / float(steps)
            ang = u * turns * 2.0 * math.pi + spin
            rad = r * 0.92 * u
            x = cx + math.cos(ang) * rad
            y = cy + math.sin(ang) * rad
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        painter.drawPath(path)


def _draw_cover_paws(painter, sprite, rect, amount):
    """捂眼：在两只眼睛上各画一只圆滚滚的小爪子。"""
    if not sprite.eye_boxes:
        return
    w = rect.width()
    h = rect.height()
    color = QColor(sprite.lid_color)
    darker = color.darker(112)
    for (ex, ey, er) in sprite.eye_boxes:
        cx = rect.left() + ex / sprite.iw * w
        cy = rect.top() + ey / sprite.ih * h
        r = er / sprite.iw * w
        rr = r * 1.55 * (0.72 + 0.28 * amount)
        painter.setPen(Qt.NoPen)
        # 爪心
        painter.setBrush(color)
        painter.drawEllipse(QPointF(cx, cy), rr, rr * 0.94)
        # 三个小指头
        painter.setBrush(darker)
        for k in (-1, 0, 1):
            fx = cx + k * rr * 0.52
            fy = cy - rr * 0.72
            painter.drawEllipse(QPointF(fx, fy), rr * 0.26, rr * 0.30)



def preview_pixmap(key, size=160):
    """给托盘 / 预览用的方形图标。"""
    sprite = get_sprite(key)
    pm = sprite.pixmap.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    out = QPixmap(size, size)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    p.drawPixmap((size - pm.width()) // 2, (size - pm.height()) // 2, pm)
    p.end()
    return out


def sprite_size(key):
    """立绘宽高比，供布局参考。"""
    s = get_sprite(key)
    return s.iw, s.ih
