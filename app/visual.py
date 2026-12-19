"""手势驱动的音乐可视化窗口：AI 生成 VJ 背景 + 反应式粒子叠加。"""
import math
import os
import random
import time
from PySide6 import QtCore, QtGui, QtWidgets
import cv2

# 四指主题色（与骨架一致，但更柔和）
FINGER_COLORS = ((255, 170, 60), (80, 200, 255), (90, 240, 170), (255, 120, 200))

# 和弦性质 -> 主色调 (r,g,b)
QUALITY_COLORS = {
    'minor': (120, 80, 220),      # 紫
    'min7':  (90, 120, 230),      # 蓝紫
    'major': (255, 180, 80),      # 金
    'maj7':  (120, 220, 200),     # 青绿
    'dom7':  (255, 110, 130),     # 玫红
}

ASSETS_DIR = r'D:\events\20261107-COS-AI-TechArt-Night\vj'

# 和弦性质 -> AI 背景图
QUALITY_BG = {
    'minor': 'bg_nebula.jpg',
    'min7':  'bg_nebula.jpg',
    'major': 'bg_golden.jpg',
    'maj7':  'bg_cyan.jpg',
    'dom7':  'bg_golden.jpg',
}


class _Particle:
    __slots__ = ('x', 'y', 'vx', 'vy', 'life', 'max_life', 'size', 'color', 'trail')

    def __init__(self, x, y, color):
        self.x = x
        self.y = y
        a = random.uniform(0, math.tau)
        s = random.uniform(30, 160)
        self.vx = math.cos(a) * s
        self.vy = math.sin(a) * s
        self.max_life = random.uniform(0.8, 1.8)
        self.life = self.max_life
        self.size = random.uniform(1.5, 4.5)
        self.color = color
        self.trail = []


def _lerp(a, b, t):
    return a + (b - a) * t


def _lerp_color(c1, c2, t):
    return (int(_lerp(c1[0], c2[0], t)),
            int(_lerp(c1[1], c2[1], t)),
            int(_lerp(c1[2], c2[2], t)))


class VisualizerWindow(QtWidgets.QWidget):
    # VJ 片段（RunningHub 生成，放在 D:\events\20261107-COS-AI-TechArt-Night\vj）
    # 键 1-8 对应键盘 1-8，演出时随时切换
    VJ_CLIPS = {
        1: 'LR_A_dustroom_8bars_123bpm.mp4',   # 123bpm 8bars，贴音乐
        2: 'LR_B_scanwave_8bars_123bpm.mp4',
        3: 'LR_E_waveterrain_8bars_123bpm.mp4',
        4: 'LR_F_signalloss_2bars_123bpm.mp4',
        5: 'vj_me_01.mp4',                       # 沙漠沙丘（中东风）
        6: 'vj_astro_01.mp4',                    # 宇航员推近
        7: 'vj_astro_02.mp4',                    # 宇航员环绕
        8: 'vj_astro_03.mp4',                    # 宇航员仰拍
    }
    # 新片段缺失时退回旧素材
    VJ_FALLBACK = {1: 'vj_loop_01.mp4', 2: 'vj_loop_02.mp4',
                   3: 'vj_gold.mp4', 4: 'vj_cyan.mp4'}
    VJ_NAMES = {1: 'DUSTROOM', 2: 'SCANWAVE', 3: 'WAVETERRAIN', 4: 'SIGNAL LOSS',
                5: 'DESERT', 6: 'ASTRO PUSH', 7: 'ASTRO ORBIT', 8: 'ASTRO LOW'}

    def __init__(self):
        super().__init__()
        self.setWindowTitle('手势音乐 · VJ 可视化')
        self.resize(1000, 680)
        self.setMinimumSize(560, 420)
        self.setStyleSheet('background:#05060A;')
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.vj_mode = 1
        self.fingers = 0
        self.blackout = False
        self.strobe = 0.0
        self.title = False
        self._swing_side = 0
        self._swing_t = 0.0
        self._swing_cd = 0.0
        self._pan_hist = []
        self._banner_t = -9.0
        self._buf = None
        self.levels = [0.0, 0.0, 0.0, 0.0]
        self.openness = 0.0
        self.pan = 0.5
        self.scene_name = '采样 Piano'
        self.active_notes = []
        self._particles = []
        self._t = 0.0
        self._quality = 'major'
        self._cur_color = QUALITY_COLORS['major']
        self._target_color = QUALITY_COLORS['major']
        # VJ 背景视频（cv2 循环播放，按和弦性质切换）
        self._video_image = None
        self._cap = None
        self._video_map = {   # 和弦性质 -> 视频文件
            'min': 'vj_loop_02.mp4',   # 紫云（RunningHub Seedance 生成）
            'min7': 'vj_loop_02.mp4',
            'maj': 'vj_gold.mp4',      # 鎏金
            'dom7': 'vj_gold.mp4',
            'maj7': 'vj_cyan.mp4',     # 青蓝
        }
        self._cur_video = None
        if not self._open_video(self.VJ_CLIPS[1]):
            self._open_video(self.VJ_FALLBACK[1])
        # 兼容旧字段
        self._cur_bg = None
        self._target_bg = None
        self._prev_bg = None
        self._bg_blend = 1.0
        self._bg = {}
        for fname in set(QUALITY_BG.values()):
            path = os.path.join(ASSETS_DIR, fname)
            if os.path.exists(path):
                pm = QtGui.QPixmap(path)
                if not pm.isNull():
                    self._bg[fname] = pm
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(16)   # ~60fps
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        # 快捷键：不依赖窗口焦点（主窗口的 F 会抢焦点）
        for _seq, _slot in (('F', self._toggle_full), ('F11', self._toggle_full),
                            ('Esc', self.hide), ('B', self._toggle_blackout),
                            ('T', self._toggle_title), ('Space', self._flash),
                            ('1', lambda: self._set_mode(1)), ('2', lambda: self._set_mode(2)),
                            ('3', lambda: self._set_mode(3)), ('4', lambda: self._set_mode(4)),
                            ('5', lambda: self._set_mode(5)), ('6', lambda: self._set_mode(6)),
                            ('7', lambda: self._set_mode(7)), ('8', lambda: self._set_mode(8))):
            _sc = QtGui.QShortcut(QtGui.QKeySequence(_seq), self)
            _sc.setContext(QtCore.Qt.ShortcutContext.WindowShortcut)
            _sc.activated.connect(_slot)
        self._last_emit = [0.0] * 4
        # 节拍反应
        self._kick_t = 0.0
        self._snare_t = 0.0
        self._bpm = 120.0
        self._waves = []          # 底鼓冲击波（出生时间列表）
        self._last_kick_seen = 0.0
        self._frame_acc = 0.0     # 视频按真实帧率播放

    def update_data(self, levels, openness, pan, scene_name, active_notes,
                    kick_t=0.0, snare_t=0.0, bpm=120.0, quality='', fingers=0):
        self.fingers = int(fingers)
        self._kick_t = kick_t
        self._snare_t = snare_t
        self._bpm = bpm
        self.levels = list(levels)
        self.openness = openness
        self.pan = pan
        self._detect_swing(pan)
        if scene_name:
            self.scene_name = scene_name
        self.active_notes = list(active_notes)
        # 根据张开度推断和弦性质配色
        if openness < 0.20:
            self._quality = 'minor'
        elif openness < 0.40:
            self._quality = 'min7'
        elif openness < 0.60:
            self._quality = 'major'
        elif openness < 0.80:
            self._quality = 'maj7'
        else:
            self._quality = 'dom7'
        self._target_color = QUALITY_COLORS.get(self._quality, QUALITY_COLORS['major'])
        fname = QUALITY_BG.get(self._quality)
        pm = getattr(self, '_bg', {}).get(fname) if fname else None
        if pm is not None and pm is not self._target_bg:
            # 切换背景：当前变旧，新目标淡入
            self._prev_bg = self._cur_bg if self._bg_blend >= 0.5 else self._prev_bg
            self._target_bg = pm
            self._bg_blend = 0.0

    def set_keys_visible(self, on):
        """PLAY TRACK 下关掉底部音阶条/卷帘/和弦提示，只留纯 VJ。"""
        self._keys_on = bool(on)
    def set_harmony(self, notes, active=None, name='', fingers=None):
        """和弦内音 + 当前正在弹的音 + 和弦名 + 五指各自的音，用于屏幕提示。"""
        self._harm_notes = list(notes or [])
        self._harm_active = active
        self._harm_name = name or ''
        self._harm_fingers = list(fingers or [])

    def set_roll(self, chords, melody, t, name=''):
        """钢琴卷帘数据：预置和弦块 + 实时旋律块（时间相对伴奏起点）。"""
        self._roll_chords = chords or []
        self._roll_mel = melody or []
        self._roll_t = float(t)
        self._roll_name = name or ''
    def _open_video(self, fname):
        path = os.path.join(ASSETS_DIR, fname)
        if not os.path.exists(path):
            return False
        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            return False
        if self._cap is not None:
            self._cap.release()
        self._cap = cap
        self._cur_video = fname
        self._video_image = None
        return True

    def _switch_for_quality(self, quality):
        fname = self._video_map.get(quality)
        if fname and fname != self._cur_video:
            self._open_video(fname)

    def _read_video_frame(self):
        if self._cap is None or not self._cap.isOpened():
            return
        ret, frame = self._cap.read()
        if not ret:
            self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ret, frame = self._cap.read()
            if not ret:
                return
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        self._video_image = QtGui.QImage(rgb.data, w, h, ch * w, QtGui.QImage.Format_RGB888).copy()

    def _tick(self):
        self._t += 0.016
        if self._cap is not None:
            fps = self._cap.get(cv2.CAP_PROP_FPS) or 24.0
            self._frame_acc += 0.016 * fps
            n = int(self._frame_acc)
            self._frame_acc -= n
            for _ in range(min(n, 3)):
                self._read_video_frame()
        # 颜色平滑过渡
        self._cur_color = _lerp_color(self._cur_color, self._target_color, 0.06)
        # 背景交叉淡入
        if self._target_bg is not None and self._bg_blend < 1.0:
            self._bg_blend = min(1.0, self._bg_blend + 0.02)
            if self._bg_blend >= 1.0:
                self._cur_bg = self._target_bg
                self._prev_bg = None
        elif self._cur_bg is None and self._target_bg is not None:
            self._cur_bg = self._target_bg

        dt = 0.016
        alive = []
        for p in self._particles:
            p.life -= dt
            if p.life <= 0:
                continue
            p.trail.append((p.x, p.y))
            if len(p.trail) > 12:
                p.trail.pop(0)
            p.x += p.vx * dt
            p.y += p.vy * dt
            p.vx *= 0.97
            p.vy *= 0.97
            alive.append(p)
        self._particles = alive[-400:]

        # 高力度手指发射粒子
        for i, lv in enumerate(self.levels):
            if lv > 0.30 and self._t - self._last_emit[i] > 0.05:
                self._last_emit[i] = self._t
                cx = self.width() / 2
                cy = self.height() / 2
                ang = self._t * 0.5 + i * math.tau / 4
                r = 70 + lv * 180
                px = cx + math.cos(ang) * r
                py = cy + math.sin(ang) * r
                self._particles.append(_Particle(px, py, FINGER_COLORS[i]))
        self.update()

    def _draw_cover_background(self, p, pixmap, zoom, pan_x, alpha):
        if pixmap is None or pixmap.isNull():
            return
        w, h = self.width(), self.height()
        iw, ih = pixmap.width(), pixmap.height()
        if iw == 0 or ih == 0:
            return
        scale = max(w / iw, h / ih) * zoom
        dw = iw * scale
        dh = ih * scale
        x = (w - dw) / 2 + pan_x
        y = (h - dh) / 2
        old = p.opacity()
        p.setOpacity(alpha)
        p.drawPixmap(QtCore.QRectF(x, y, dw, dh), pixmap,
                     QtCore.QRectF(0, 0, iw, ih))
        p.setOpacity(old)

    def paintEvent(self, event):
        """VJ 输出层：先把画面渲染到离屏缓冲，再按模式做变换。"""
        w, h = self.width(), self.height()
        if w < 8 or h < 8:
            return
        try:
            if not hasattr(self, '_dbg_n'):
                self._dbg_n = 0
            if self._dbg_n < 6:
                self._dbg_n += 1
                _lp = os.path.join(os.path.expanduser('~'), 'AppData', 'Local', 'HandFollow', 'vj_log.txt')
                os.makedirs(os.path.dirname(_lp), exist_ok=True)
                with open(_lp, 'a', encoding='utf-8') as _f:
                    _f.write('paint %dx%d mode=%d video=%s\n' % (w, h, self.vj_mode, self._video_image is not None))
        except Exception:
            pass
        self.strobe = max(0.0, self.strobe - 0.02)
        if self._buf is None or self._buf.width() != w or self._buf.height() != h:
            self._buf = QtGui.QImage(w, h, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        buf = self._buf
        buf.fill(QtGui.QColor(0, 0, 0))
        _err = None
        try:
            self._render()
        except Exception as _e:
            _err = repr(_e)
        q = QtGui.QPainter(self)
        q.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
        if self.blackout:
            q.fillRect(self.rect(), QtGui.QColor(0, 0, 0))
        elif self.vj_mode == 2:
            half = max(1, w // 2)
            q.drawImage(QtCore.QRectF(0, 0, half, h), buf, QtCore.QRectF(0, 0, half, h))
            q.save(); q.translate(w, 0); q.scale(-1, 1)
            q.drawImage(QtCore.QRectF(0, 0, half, h), buf, QtCore.QRectF(0, 0, half, h))
            q.restore()
        elif self.vj_mode == 3:
            for i, sc in enumerate((1.0, 0.62, 0.34)):
                dw = int(w * sc); dh = int(h * sc)
                q.setOpacity(1.0 if i == 0 else 0.5)
                q.drawImage(QtCore.QRect((w - dw) // 2, (h - dh) // 2, dw, dh), buf)
            q.setOpacity(1.0)
        elif self.vj_mode == 4:
            # 切片错位：12 条竖向切片各自横移，VJ 常见的 glitch 感
            q.fillRect(self.rect(), QtGui.QColor(0, 0, 0))
            n = 12
            sw = w / n
            for i in range(n):
                off = math.sin(self._t * 1.7 + i * 0.8) * (w * 0.02 + 0.06 * w * min(1.0, sum(self.levels)))
                q.drawImage(QtCore.QRectF(i * sw, 0, sw, h),
                            buf, QtCore.QRectF(i * sw - off, 0, sw, h))
        else:
            q.drawImage(0, 0, buf)
        if _err:
            q.fillRect(self.rect(), QtGui.QColor(26, 4, 6))
            q.setPen(QtGui.QColor(255, 130, 130))
            q.setFont(QtGui.QFont('Consolas', 11))
            q.drawText(self.rect().adjusted(24, 24, -24, -24),
                       QtCore.Qt.TextFlag.TextWordWrap, 'VJ RENDER ERROR\n' + _err)
        if self.strobe > 0:
            q.fillRect(self.rect(), QtGui.QColor(255, 255, 255, int(220 * min(1.0, self.strobe / 0.09))))
        if self.title:
            self._draw_title(q, w, h)
        if getattr(self, '_keys_on', True):
            if getattr(self, '_roll_chords', None):
                self._draw_roll(q, w, h)
            else:
                self._draw_keys(q, w, h)
        if time.monotonic() - self._banner_t < 1.4:
            self._draw_banner(q, w, h)
        q.end()

    def _finger_fx(self, p, w, h, cnt, total):
        """1-5 指 = 五种截然不同的画面处理，一眼能看出区别。"""
        cc = self._cur_color
        now = time.monotonic()
        img = self._video_image
        p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_Plus)
        if cnt == 1:
            # 01 SCAN：横向扫描线自上而下滚动
            off = (now * 0.30) % 1.0
            for i in range(9):
                y = ((off + i / 9.0) % 1.0) * h
                g = QtGui.QLinearGradient(0, y - h * 0.035, 0, y + h * 0.035)
                g.setColorAt(0.0, QtGui.QColor(cc[0], cc[1], cc[2], 0))
                g.setColorAt(0.5, QtGui.QColor(cc[0], cc[1], cc[2], 130))
                g.setColorAt(1.0, QtGui.QColor(cc[0], cc[1], cc[2], 0))
                p.fillRect(QtCore.QRectF(0, y - h * 0.035, w, h * 0.07), g)
        elif cnt == 2:
            # 02 MIRROR：右半镜像叠到左半，对称万花筒
            if img is not None and not img.isNull():
                iw, ih = img.width(), img.height()
                p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceOver)
                p.setOpacity(0.62)
                p.save(); p.translate(w, 0); p.scale(-1, 1)
                p.drawImage(QtCore.QRectF(0, 0, w / 2, h), img,
                            QtCore.QRectF(iw / 2, 0, iw / 2, ih))
                p.restore(); p.setOpacity(1.0)
                p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_Plus)
            p.setPen(QtGui.QPen(QtGui.QColor(cc[0], cc[1], cc[2], 90), 1))
            p.drawLine(QtCore.QPointF(w / 2, 0), QtCore.QPointF(w / 2, h))
        elif cnt == 3:
            # 03 TUNNEL：三层镂空矩形向中心收束
            for i in range(3):
                k = ((now * 0.22 + i / 3.0) % 1.0)
                bw = w * (0.92 - 0.72 * k)
                bh = h * (0.92 - 0.72 * k)
                alpha = int(150 * (1.0 - k))
                pen = QtGui.QPen(QtGui.QColor(cc[0], cc[1], cc[2], alpha), 3)
                p.setPen(pen)
                p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
                p.drawRect(QtCore.QRectF((w - bw) / 2, (h - bh) / 2, bw, bh))
        elif cnt == 4:
            # 04 SLICE：整屏横向切片错位（glitch）
            if img is not None and not img.isNull():
                iw, ih = img.width(), img.height()
                p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceOver)
                strips = 12
                sh = ih / strips
                for i in range(strips):
                    off = math.sin(now * 4.0 + i * 1.7) * (w * 0.10)
                    p.drawImage(QtCore.QRectF(off, i * h / strips, w, h / strips + 1), img,
                                QtCore.QRectF(0, i * sh, iw, sh))
                p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_Plus)
            for i in range(3):
                y = (now * 900 + i * 260) % h
                p.fillRect(QtCore.QRectF(0, y, w, 2), QtGui.QColor(cc[0], cc[1], cc[2], 120))
        else:
            # 05 BLOOM：中心强泛光 + 旋转射线
            r = min(w, h) * (0.30 + 0.10 * math.sin(now * 2.0)) + total * 60
            g = QtGui.QRadialGradient(w / 2, h / 2, r)
            g.setColorAt(0.0, QtGui.QColor(cc[0], cc[1], cc[2], 190))
            g.setColorAt(0.55, QtGui.QColor(cc[0], cc[1], cc[2], 70))
            g.setColorAt(1.0, QtGui.QColor(cc[0], cc[1], cc[2], 0))
            p.setPen(QtCore.Qt.PenStyle.NoPen)
            p.setBrush(QtGui.QBrush(g))
            p.drawEllipse(QtCore.QPointF(w / 2, h / 2), r, r)
            p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 60), 2))
            for i in range(12):
                a = now * 0.9 + i * math.tau / 12
                p.drawLine(QtCore.QPointF(w / 2, h / 2),
                           QtCore.QPointF(w / 2 + math.cos(a) * max(w, h),
                                          h / 2 + math.sin(a) * max(w, h)))
        p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceOver)

    def _fx_label(self, p, w, h, cnt):
        """右上角常驻显示：几指 → 什么效果。"""
        names = {1: 'SCAN', 2: 'MIRROR', 3: 'TUNNEL', 4: 'SLICE', 5: 'BLOOM'}
        txt = '%d FINGER%s · %s' % (cnt, 'S' if cnt > 1 else '', names.get(cnt, ''))
        f = QtGui.QFont('Bahnschrift', max(13, int(h * 0.022)), QtGui.QFont.Weight.Bold)
        p.setFont(f)
        fm = QtGui.QFontMetrics(f)
        tw = fm.horizontalAdvance(txt) + 26
        th = fm.height() + 12
        x, y = w - tw - int(w * 0.02), int(h * 0.02)
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor(0, 0, 0, 150))
        p.drawRoundedRect(QtCore.QRectF(x, y, tw, th), 8, 8)
        p.setPen(QtGui.QColor(182, 255, 59))
        p.drawText(QtCore.QRectF(x, y, tw, th), QtCore.Qt.AlignmentFlag.AlignCenter, txt)
        p.setBrush(QtCore.Qt.BrushStyle.NoBrush)

    def _draw_banner(self, p, w, h):
        """切段时的大字提示，让观众知道你换了画面。"""
        name = self.VJ_NAMES.get(self.vj_mode, 'VJ')
        age = time.monotonic() - self._banner_t
        alpha = int(240 * max(0.0, min(1.0, (1.4 - age) / 0.35)))
        p.setPen(QtGui.QColor(0, 0, 0, int(alpha * 0.55)))
        f = QtGui.QFont('Bahnschrift', max(26, int(h * 0.075)), QtGui.QFont.Weight.Black)
        p.setFont(f)
        rect = QtCore.QRect(0, int(h * 0.10) + 3, w, int(h * 0.12))
        p.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, '0%d · %s' % (self.vj_mode, name))
        p.setPen(QtGui.QColor(182, 255, 59, alpha))
        rect.moveTop(int(h * 0.10))
        p.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, '0%d · %s' % (self.vj_mode, name))

    def _draw_roll(self, p, w, h):
        """底部钢琴卷帘：绿色 = 伴奏和弦，白色 = 手势旋律，亮线 = 当前时刻。"""
        chords = getattr(self, '_roll_chords', None) or []
        mel = getattr(self, '_roll_mel', None) or []
        now = getattr(self, '_roll_t', 0.0)
        name = getattr(self, '_roll_name', '')
        rh = min(190, max(120, int(h * 0.27)))
        y0 = h - rh
        p.fillRect(QtCore.QRectF(0, y0, w, rh), QtGui.QColor(4, 6, 10, 225))
        p.setPen(QtGui.QPen(QtGui.QColor(60, 70, 84), 1))
        p.drawLine(0, y0, w, y0)

        top = y0 + 30
        bot = h - 10
        lo, hi = 36, 96
        bar = 4 * 60.0 / 112.0
        view = bar * 4.0                     # 显示 4 小节
        t0 = now - view * 0.28               # 播放头留在左侧

        def y_of(n):
            return top + (hi - max(lo, min(hi, n))) / float(hi - lo) * (bot - top)

        # 八度参考线
        p.setPen(QtGui.QPen(QtGui.QColor(90, 220, 150, 36), 1))
        for n in range(36, 97, 12):
            yy = y_of(n)
            p.drawLine(QtCore.QPointF(0, yy), QtCore.QPointF(w, yy))

        # 小节线
        for k in range(int(math.floor(t0 / bar)) - 1, int((t0 + view) / bar) + 2):
            x = (k * bar - t0) / view * w
            if -2 <= x <= w + 2:
                p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 30), 1))
                p.drawLine(QtCore.QPointF(x, top), QtCore.QPointF(x, bot))

        # 和弦块
        for t, n, d in chords:
            x = (t - t0) / view * w
            bw = d / view * w
            if x > w or x + bw < 0:
                continue
            p.fillRect(QtCore.QRectF(x, y_of(n) - 1.8, max(1.5, bw), 3.6),
                       QtGui.QColor(70, 210, 140, 135))
        # 旋律块
        for t, n, d in mel:
            x = (t - t0) / view * w
            bw = d / view * w
            if x > w or x + bw < 0:
                continue
            p.fillRect(QtCore.QRectF(x, y_of(n) - 2.4, max(2.0, bw), 4.8),
                       QtGui.QColor(240, 248, 255, 225))

        # 播放头
        x = (now - t0) / view * w
        p.setPen(QtGui.QPen(QtGui.QColor(182, 255, 59), 2))
        p.drawLine(QtCore.QPointF(x, top), QtCore.QPointF(x, bot))

        # 顶部：当前和弦 + 图例
        p.setFont(QtGui.QFont('Bahnschrift', max(12, int(rh * 0.14)), QtGui.QFont.Weight.Bold))
        p.setPen(QtGui.QColor(182, 255, 59))
        p.drawText(QtCore.QRectF(10, y0 + 3, w * 0.42, 24),
                   QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                   '伴奏 · %s' % (name or '—'))
        p.setFont(QtGui.QFont('Microsoft YaHei UI', max(9, int(rh * 0.10))))
        p.setPen(QtGui.QColor(140, 150, 166))
        p.drawText(QtCore.QRectF(w * 0.40, y0 + 3, w * 0.6 - 10, 24),
                   QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter,
                   '绿 = 和弦内音 · 白 = 你弹的旋律 · 亮线 = 现在')

    def _draw_keys(self, p, w, h):
        """底部音阶条：高亮当前和弦内音，白块是手正在按的音。"""
        notes = getattr(self, '_harm_notes', None)
        if not notes:
            return
        names = ('C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B')
        chord_pc = {int(n) % 12 for n in notes}
        active = getattr(self, '_harm_active', None)
        active_pc = int(active) % 12 if active is not None else None
        bar_h = 78
        y0 = h - bar_h
        p.fillRect(QtCore.QRectF(0, y0, w, bar_h), QtGui.QColor(4, 6, 10, 210))
        p.setPen(QtGui.QPen(QtGui.QColor(70, 78, 92), 1))
        p.drawLine(0, y0, w, y0)
        # 和弦名 + 五指各弹什么音（七和弦时能一眼看出小指是七音）
        nm = getattr(self, '_harm_name', '')
        fn = getattr(self, '_harm_fingers', None)
        if nm or fn:
            pc = ('C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B')
            lbl = nm
            if fn:
                lbl += '   ' + '  '.join(
                    f'{t}{pc[int(v) % 12]}{int(v) // 12 - 1}'
                    for t, v in zip(('拇', '食', '中', '无名', '小'), fn))
            p.setFont(QtGui.QFont('Microsoft YaHei UI', max(11, int(bar_h * 0.19)), QtGui.QFont.Weight.DemiBold))
            p.setPen(QtGui.QColor(190, 255, 220))
            p.drawText(QtCore.QRectF(14, y0 - 28, w - 28, 24),
                       QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft, lbl)
        cell = w / 12.0
        p.setFont(QtGui.QFont('Consolas', max(9, int(bar_h * 0.20))))
        for i in range(12):
            r = QtCore.QRectF(i * cell + 2, y0 + 8, cell - 4, bar_h - 18)
            if i == active_pc:
                p.fillRect(r, QtGui.QColor(240, 248, 255, 235))
                txt = QtGui.QColor(8, 10, 14)
            elif i in chord_pc:
                p.fillRect(r, QtGui.QColor(60, 220, 130, 120))
                p.setPen(QtGui.QPen(QtGui.QColor(80, 240, 150), 2))
                p.drawRect(r)
                txt = QtGui.QColor(190, 255, 215)
            else:
                p.fillRect(r, QtGui.QColor(30, 36, 46, 170))
                txt = QtGui.QColor(120, 130, 145)
            p.setPen(txt)
            p.drawText(r, QtCore.Qt.AlignmentFlag.AlignCenter, names[i])
        p.setFont(QtGui.QFont('Microsoft YaHei UI', max(9, int(bar_h * 0.18))))
        p.setPen(QtGui.QColor(120, 220, 160))
        p.drawText(QtCore.QRectF(6, y0 - 22, w - 12, 20),
                   QtCore.Qt.AlignmentFlag.AlignLeft,
                   '绿色 = 当前和弦内音 · 白块 = 你正在弹的音（左右选音，上下换八度）')
    def _draw_title(self, p, w, h):
        p.fillRect(QtCore.QRect(0, int(h * 0.54), w, int(h * 0.30)), QtGui.QColor(0, 0, 0, 120))
        p.setPen(QtGui.QColor(255, 255, 255, 235))
        p.setFont(QtGui.QFont('Microsoft YaHei UI', max(22, int(h * 0.055)), QtGui.QFont.Weight.Black))
        p.drawText(QtCore.QRect(0, int(h * 0.57), w, int(h * 0.11)),
                   QtCore.Qt.AlignmentFlag.AlignCenter, 'HAND FOLLOW')
        p.setPen(QtGui.QColor(182, 255, 59, 235))
        p.setFont(QtGui.QFont('Microsoft YaHei UI', max(12, int(h * 0.026)), QtGui.QFont.Weight.DemiBold))
        p.drawText(QtCore.QRect(0, int(h * 0.685), w, int(h * 0.06)),
                   QtCore.Qt.AlignmentFlag.AlignCenter, '灵巧手跟随 · 手势即兴现场')

    def _bg_smoke(self, p, w, h, cx, cy, cc, total, kick, snare):
        """纯代码生成的 VJ 底片：上升烟雾 + 横向光束 + 网格，随力度变亮变快。"""
        t = self._t
        speed = 0.55 + 1.6 * min(1.0, total)
        light = min(1.0, 0.45 + total * 0.8 + kick * 0.5)

        base = QtGui.QRadialGradient(cx, h * 0.5, max(w, h) * 0.9)
        base.setColorAt(0.0, QtGui.QColor(int(14 + 40 * light), int(22 + 28 * light), int(30 + 34 * light)))
        base.setColorAt(0.55, QtGui.QColor(int(6 + 12 * light), 11, 17))
        base.setColorAt(1.0, QtGui.QColor(2, 3, 6))
        p.fillRect(self.rect(), base)

        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_Plus)

        n = 24
        for i in range(n):
            seed = (i * 0.6180339887) % 1.0
            ph = (t * (0.05 + 0.05 * seed) * speed + seed) % 1.0
            yy = h * (1.15 - ph * 1.30)
            xx = w * (0.5 + 0.40 * math.sin(t * 0.22 * speed + i * 1.7) * (0.35 + 0.65 * seed))
            rr = min(w, h) * (0.09 + 0.14 * seed) * (1.0 + 0.45 * kick + 0.35 * total)
            a = int((16 + 44 * light * (0.35 + 0.65 * math.sin(math.pi * ph))) * (0.5 + 0.5 * seed))
            a = max(6, min(88, a))
            g = QtGui.QRadialGradient(xx, yy, rr)
            g.setColorAt(0.0, QtGui.QColor(cc[0], cc[1], cc[2], a))
            g.setColorAt(0.45, QtGui.QColor(cc[0], cc[1], cc[2], int(a * 0.35)))
            g.setColorAt(1.0, QtGui.QColor(cc[0], cc[1], cc[2], 0))
            p.setBrush(QtGui.QBrush(g))
            p.drawEllipse(QtCore.QPointF(xx, yy), rr, rr)

        beams = 5
        for i in range(beams):
            yy = h * ((i + 0.5) / beams) + math.sin(t * 0.6 + i) * h * 0.05
            bh = max(1.0, min(w, h) * 0.006 * (1.0 + 2.5 * kick))
            ba = min(70, int(10 + 32 * snare + 16 * total))
            lg = QtGui.QLinearGradient(0, yy, w, yy)
            lg.setColorAt(0.0, QtGui.QColor(cc[0], cc[1], cc[2], 0))
            lg.setColorAt(0.5, QtGui.QColor(cc[0], cc[1], cc[2], ba))
            lg.setColorAt(1.0, QtGui.QColor(cc[0], cc[1], cc[2], 0))
            p.setBrush(QtGui.QBrush(lg))
            p.drawRect(QtCore.QRectF(0, yy - bh / 2, w, bh))

        p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setPen(QtGui.QPen(QtGui.QColor(120, 190, 200, 16), 1))
        step = max(48, int(min(w, h) / 14))
        for gx in range(0, w, step):
            p.drawLine(gx, 0, gx, h)
        for gy in range(0, h, step):
            p.drawLine(0, gy, w, gy)

    def _render(self):
        """把整幅画面画进离屏缓冲（供模式变换复用）。"""
        w, h = self.width(), self.height()
        cx = w / 2 + (self.pan - 0.5) * w * 0.34
        cy = h / 2
        p = QtGui.QPainter(self._buf)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)

        cc = self._cur_color
        total = sum(self.levels)
        now = time.monotonic()
        kick = math.exp(-max(0.0, now - self._kick_t) * 5.0) if self._kick_t else 0.0
        snare = math.exp(-max(0.0, now - self._snare_t) * 6.0) if self._snare_t else 0.0
        if self._kick_t and self._kick_t != self._last_kick_seen:
            self._last_kick_seen = self._kick_t
            self._waves.append(now)
        self._waves = [t0 for t0 in self._waves if now - t0 < 0.7]

        # ---- 背景：RH 生成的 VJ 视频；无视频时退回代码底片 ----
        p.fillRect(self.rect(), QtGui.QColor(2, 2, 5))
        # 手的位置驱动画面横向位移（pan 0→1 对应 左→右）
        _px = (self.pan - 0.5)
        if self._video_image is not None:
            img = self._video_image
            iw, ih = img.width(), img.height()
            vw, vh = self.width(), self.height()
            scale = max(vw / iw, vh / ih) * (1.15 + 0.10 * self.openness + 0.14 * kick)
            dw = int(iw * scale)
            dh = int(ih * scale)
            dx = int((vw - dw) // 2 + _px * vw * 0.42)
            dy = int((vh - dh) // 2)
            p.drawImage(QtCore.QRect(dx, dy, dw, dh), img)
            # 手所在位置的一道竖向光柱，让左右移动立刻可见
            _bx = self.pan * vw
            _beam = QtGui.QLinearGradient(_bx - vw * 0.22, 0, _bx + vw * 0.22, 0)
            _al = int(24 + self.openness * 40 + total * 18)
            _beam.setColorAt(0.0, QtGui.QColor(cc[0], cc[1], cc[2], 0))
            _beam.setColorAt(0.5, QtGui.QColor(cc[0], cc[1], cc[2], _al))
            _beam.setColorAt(1.0, QtGui.QColor(cc[0], cc[1], cc[2], 0))
            p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_Plus)
            p.fillRect(QtCore.QRectF(0, 0, vw, vh), _beam)
            p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceOver)
        else:
            self._bg_smoke(p, w, h, cx, cy, cc, total, kick, snare)
        # ---- TECHNO 节拍：底鼓瞬间全屏脉冲 + 横向切分线 ----
        if kick > 0.03:
            p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_Plus)
            p.fillRect(self.rect(), QtGui.QColor(cc[0], cc[1], cc[2], int(46 * kick)))
            p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceOver)
            _pen = QtGui.QPen(QtGui.QColor(cc[0], cc[1], cc[2], int(130 * kick)))
            _pen.setWidthF(2.0)
            p.setPen(_pen)
            for _s in (-1, 1):
                _yy = cy + _s * (1.0 - kick) * h * 0.44
                p.drawLine(0, int(_yy), w, int(_yy))
        # ---- 手指数量 → 五种完全不同的 VJ 效果（0 = 握拳，不做任何处理）----
        _cnt = int(getattr(self, 'fingers', 0))
        if _cnt:
            self._finger_fx(p, w, h, _cnt, total)
        # 暗色覆盖，保证前景元素清晰（手势越用力越亮）
        dark = QtGui.QColor(0, 0, 0, max(0, int(42 - total * 20 - kick * 30)))
        p.fillRect(self.rect(), dark)
        # 边缘暗角
        vig = QtGui.QRadialGradient(cx, cy, max(w, h) * 0.55)
        vig.setColorAt(0.6, QtGui.QColor(0, 0, 0, 0))
        vig.setColorAt(1.0, QtGui.QColor(0, 0, 0, 160))
        p.fillRect(self.rect(), vig)
        if _cnt:
            self._fx_label(p, w, h, _cnt)

        # ---- 底鼓冲击波 ----
        p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_Plus)
        for t0 in self._waves:
            age = now - t0
            wr = 40 + age * 620
            wa = int(150 * max(0.0, 1.0 - age / 0.7))
            if wa <= 0:
                continue
            pen = QtGui.QPen(QtGui.QColor(cc[0], cc[1], cc[2], wa))
            pen.setWidthF(2.5)
            p.setPen(pen)
            p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            p.drawEllipse(QtCore.QPointF(cx, cy), wr, wr)
        p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceOver)

        # ---- 外层光环（张开度）----
        aura_r = 100 + self.openness * 220
        aura = QtGui.QRadialGradient(cx, cy, aura_r)
        aura.setColorAt(0, QtGui.QColor(cc[0], cc[1], cc[2], 0))
        aura.setColorAt(0.65, QtGui.QColor(cc[0], cc[1], cc[2], int(self.openness * 55)))
        aura.setColorAt(1, QtGui.QColor(cc[0], cc[1], cc[2], 0))
        p.setBrush(QtGui.QBrush(aura))
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.drawEllipse(QtCore.QPointF(cx, cy), aura_r, aura_r)

        # ---- 旋转几何光环 ----
        p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_Plus)
        ring_count = 4
        for ri in range(ring_count):
            ang = self._t * (0.15 + ri * 0.08) + ri * 0.4
            base_r = 60 + ri * 45 + total * 25 + kick * 26
            sides = 6 + ri * 2
            alpha = int(30 + self.openness * 60 - ri * 12 + kick * 80 + snare * 40)
            if alpha <= 0:
                continue
            pen = QtGui.QPen(QtGui.QColor(cc[0], cc[1], cc[2], max(0, alpha)))
            pen.setWidthF(1.4)
            p.setPen(pen)
            p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            path = QtGui.QPainterPath()
            for si in range(sides + 1):
                a = ang + si * math.tau / sides
                r = base_r * (1.0 + 0.08 * math.sin(self._t * 2 + si + ri))
                x = cx + math.cos(a) * r
                y = cy + math.sin(a) * r
                if si == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
            p.drawPath(path)

        # ---- 中心核（随总力度脉动）----
        pulse = 1.0 + 0.5 * math.sin(self._t * 7) if self.active_notes else 0.5
        core_r = (24 + total * 100) * pulse * (1.0 + 0.7 * kick)
        core = QtGui.QRadialGradient(cx, cy, core_r * 2.5)
        core.setColorAt(0, QtGui.QColor(255, 255, 255, 230))
        core.setColorAt(0.25, QtGui.QColor(cc[0], cc[1], cc[2], 200))
        core.setColorAt(0.6, QtGui.QColor(cc[0], cc[1], cc[2], 80))
        core.setColorAt(1, QtGui.QColor(cc[0], cc[1], cc[2], 0))
        p.setBrush(QtGui.QBrush(core))
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.drawEllipse(QtCore.QPointF(cx, cy), core_r * 2.5, core_r * 2.5)

        # ---- 四指轨道球 ----
        for i, lv in enumerate(self.levels):
            ang = self._t * (0.35 + i * 0.12) + i * math.tau / 4
            r = 70 + lv * 200
            x = cx + math.cos(ang) * r
            y = cy + math.sin(ang) * r
            cr = 5 + lv * 45
            col = FINGER_COLORS[i]
            g = QtGui.QRadialGradient(x, y, cr * 2.6)
            g.setColorAt(0, QtGui.QColor(col[0], col[1], col[2], 255))
            g.setColorAt(0.25, QtGui.QColor(col[0], col[1], col[2], 200))
            g.setColorAt(1, QtGui.QColor(col[0], col[1], col[2], 0))
            p.setBrush(QtGui.QBrush(g))
            p.drawEllipse(QtCore.QPointF(x, y), cr * 2.6, cr * 2.6)
            p.setBrush(QtGui.QBrush(QtGui.QColor(255, 255, 255, 240)))
            p.drawEllipse(QtCore.QPointF(x, y), max(1.5, cr * 0.35), max(1.5, cr * 0.35))

        # ---- 粒子拖尾 ----
        for pt in self._particles:
            life_t = pt.life / pt.max_life
            # 拖尾
            for ti, (tx, ty) in enumerate(pt.trail):
                ta = int(120 * life_t * (ti / len(pt.trail)))
                p.setBrush(QtGui.QBrush(QtGui.QColor(pt.color[0], pt.color[1], pt.color[2], ta)))
                p.setPen(QtCore.Qt.PenStyle.NoPen)
                p.drawEllipse(QtCore.QPointF(tx, ty), pt.size * 0.6, pt.size * 0.6)
            # 粒子本体
            a = int(255 * life_t)
            p.setBrush(QtGui.QBrush(QtGui.QColor(pt.color[0], pt.color[1], pt.color[2], a)))
            p.drawEllipse(QtCore.QPointF(pt.x, pt.y), pt.size, pt.size)

        p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceOver)

        # ---- 底部力度条 ----
        bar_h = 4
        bar_y = h - 18
        bar_w = w - 80
        bar_x = 40
        for i, lv in enumerate(self.levels):
            col = FINGER_COLORS[i]
            seg_w = bar_w / 4
            x = bar_x + i * seg_w + 4
            fill = seg_w - 8
            # 背景
            p.setBrush(QtGui.QBrush(QtGui.QColor(255, 255, 255, 18)))
            p.setPen(QtCore.Qt.PenStyle.NoPen)
            p.drawRoundedRect(QtCore.QRectF(x, bar_y, fill, bar_h), 2, 2)
            # 填充
            p.setBrush(QtGui.QBrush(QtGui.QColor(col[0], col[1], col[2], 220)))
            p.drawRoundedRect(QtCore.QRectF(x, bar_y, fill * lv, bar_h), 2, 2)

        # ---- 场景名 + 和弦 ----
        p.setPen(QtGui.QColor(cc[0], cc[1], cc[2], 220))
        f = QtGui.QFont('Microsoft YaHei UI', 14, QtGui.QFont.Weight.DemiBold)
        p.setFont(f)
        _scene = '' if not self.scene_name or self.scene_name.upper() == 'UNDEFINED' else self.scene_name
        _harm = getattr(self, '_harm_name', '') or ''
        _txt = '  ·  '.join([x for x in (_scene, _harm) if x]) or 'HAND FOLLOW'
        p.drawText(QtCore.QRect(28, 20, w - 56, 26),
                   QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, _txt)
        p.setPen(QtGui.QColor(255, 255, 255, 90))
        p.setFont(QtGui.QFont('Microsoft YaHei UI', 9))
        p.drawText(QtCore.QRect(28, h - 30, w - 56, 14),
                   QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter,
                   'F 全屏 · 1-4 节奏段 · 5 沙漠 · 6-8 宇航 · B 黑场 · 空格 闪白 · T 字幕 · Esc 关闭')
        # 左下角摆幅读数，方便确认手甩幅度够不够
        if self._pan_hist:
            _vals = [v for _, v in self._pan_hist]
            p.setPen(QtGui.QColor(182, 255, 59, 150))
            p.setFont(QtGui.QFont('Consolas', 10))
            p.drawText(QtCore.QRect(28, h - 30, 260, 14),
                       QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                       'PAN %.2f  挥幅 %.2f' % (self.pan, max(_vals) - min(_vals)))
        p.end()

    def _toggle_full(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _toggle_blackout(self):
        self.blackout = not self.blackout

    def _toggle_title(self):
        self.title = not self.title

    def _flash(self):
        self.strobe = 0.09

    def _detect_swing(self, pan):
        """左右甩手切 VJ：看 1 秒内横向摆幅，而不是要求甩到画面绝对边缘。"""
        now = time.monotonic()
        self._pan_hist.append((now, pan))
        while self._pan_hist and now - self._pan_hist[0][0] > 1.0:
            self._pan_hist.pop(0)
        if now < self._swing_cd or len(self._pan_hist) < 4:
            return
        vals = [p for _, p in self._pan_hist]
        lo, hi = min(vals), max(vals)
        if hi - lo < 0.26:
            return
        if pan >= hi - 0.04:
            self._cycle_clip(1)          # 甩到最右：下一段
        elif pan <= lo + 0.04:
            self._cycle_clip(-1)         # 甩到最左：上一段
        else:
            return
        self._swing_cd = now + 0.9
        self._pan_hist.clear()

    def _cycle_clip(self, step):
        keys = sorted(self.VJ_CLIPS)
        try:
            i = keys.index(self.vj_mode)
        except ValueError:
            i = 0
        self._set_mode(keys[(i + step) % len(keys)])
        self._flash_banner()

    def _flash_banner(self):
        self._banner_t = time.monotonic()

    def _set_mode(self, m):
        self.vj_mode = m
        self.blackout = False
        clip = self.VJ_CLIPS.get(m)
        if clip and clip != self._cur_video:
            if not self._open_video(clip):
                alt = self.VJ_FALLBACK.get(m)
                if alt and alt != self._cur_video:
                    self._open_video(alt)

    def showEvent(self, event):
        super().showEvent(event)
        self.raise_(); self.activateWindow(); self.setFocus()

    def mouseDoubleClickEvent(self, event):
        self._toggle_full()

    def keyPressEvent(self, event):
        if event.key() == QtCore.Qt.Key.Key_Escape:
            self.hide()
        elif event.key() in (QtCore.Qt.Key.Key_F, QtCore.Qt.Key.Key_F11):
            if self.isFullScreen():
                self.showNormal()
            else:
                self.showFullScreen()
        elif event.key() == QtCore.Qt.Key.Key_B:
            self.blackout = not self.blackout
        elif event.key() == QtCore.Qt.Key.Key_T:
            self.title = not self.title
        elif event.key() == QtCore.Qt.Key.Key_Space:
            self.strobe = 0.09
        elif event.key() in (QtCore.Qt.Key.Key_1, QtCore.Qt.Key.Key_2, QtCore.Qt.Key.Key_3, QtCore.Qt.Key.Key_4):
            self.vj_mode = {QtCore.Qt.Key.Key_1: 1, QtCore.Qt.Key.Key_2: 2,
                            QtCore.Qt.Key.Key_3: 3, QtCore.Qt.Key.Key_4: 4}[event.key()]
            self.blackout = False
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        if self._cap is not None:
            self._cap.release()
        super().closeEvent(event)
