import math
import sys
import ctypes
import traceback
import random
from PyQt6.QtCore import Qt, QTimer, QPointF, QRectF, pyqtSignal
from PyQt6.QtGui import (
    QPainter,
    QColor,
    QRadialGradient,
    QLinearGradient,
    QPen,
    QPainterPath,
    QAction,
    QFont,
    QCursor,
    QPainterPathStroker,
    QTransform,
    QBrush,
    QPolygonF,
    
)
from PyQt6.QtWidgets import QApplication, QWidget, QMenu, QLineEdit

class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    

    



def get_system_idle_seconds() -> float:
    """Returns seconds since the last global keyboard or mouse input on Windows."""
    lii = _LASTINPUTINFO()
    lii.cbSize = ctypes.sizeof(_LASTINPUTINFO)
    if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
        elapsed_ms = (ctypes.windll.kernel32.GetTickCount() - lii.dwTime) & 0xFFFFFFFF
        return elapsed_ms / 1000.0
    return 0.0


class KetaAvatar(QWidget):
    """4-Stage Translucent Cyan-Glass Desktop UI matching Keta's concept sheet."""

    STATES = (
        "badge",
        "active",
        "speaking",
        "card",
        "emo_robot",
        "retro_tv",
        "prompt",
    )


    STATE_LABELS = {
        "badge": "01 Idle Badge",
        "active": "02 Active Assistant",
        "speaking": "03 Voice Interaction",
        "card": "04 Expanded Card",
        "emo_robot": "05 Emo",
        "retro_tv": "06 Retro Tv",
        "prompt": "Ask Questions!"
    }

    STATE_SIZES = {
        "badge": (150, 170),
        "active": (260, 280),
        "speaking": (270, 290),
        "card": (320, 420),
    }
    
    prompt_submitted = pyqtSignal(str)
    mic_toggled = pyqtSignal()
    selection_copied = pyqtSignal(str)

    
    def __init__(self):
            super().__init__()
            self.state = "active"
            self.phase = 0.0
            self.blink_timer = 0.0
            self.audio_level = 0.0
            self._target_audio = 0.0
            self.gaze_x = 0.0
            self.gaze_y = 0.0
            self._drag_offset = None
            self.card_title = "KETA // ACTIVE CONTEXT"
            self.card_lines = [
                "Voice pipeline: Liam + Carlin RVC ready",
                "Monitoring workspace & local context",
                "Right-click to switch UI stages",
            ]
    
            self.setWindowFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
            )
            
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    
            w, h = self.STATE_SIZES[self.state]
            self.setFixedSize(w, h)
    
            screen = QApplication.primaryScreen().availableGeometry()
            self.move(
                screen.x() + (screen.width() - w) // 2,
                screen.y() + (screen.height() - h) // 2,
            )
    
            self.timer = QTimer(self)
            self.timer.timeout.connect(self._tick)
            self.timer.start(16)
            
            # Morphing state (handles any state -> any state automatically)
            self.prev_state = self.state
            self.morph_t = 1.0          # 1.0 = settled, < 1.0 = morphing
            self.morph_duration = 0.42  # seconds per liquid transition
            
            # One-shot fun motion animations (spin, bounce, etc.)
            self.active_anim = None     # e.g. "spin_360"
            self.anim_t = 0.0           # 0.0 -> 1.0
            self.anim_duration = 0.85   # seconds
            self._drag_offset = None
            
            # 0.0 = tucked inside body (hidden), 1.0 = fully orbiting
            self.droplet_t = 1.0 if self.state == "active" else 0.0
            
            # Dynamic gaze controller
            self.gaze_x = 0.0
            self.gaze_y = 0.0
            self.is_engaged = False          # True when actively talking/working on a topic
            self.gaze_mode = "forward"       # "forward" | "screen" | "cursor" | "ambient"
            self.gaze_timer = 3.0            # Seconds until next natural gaze shift
            self.ambient_target = (0.0, 0.0)
            self._last_cursor_pos = QCursor.pos()
            self._cursor_cooldown = 0.0      # Prevents snapping to every tiny mouse twitch
            
            # Global selection watcher state
            self._lmb_was_down = False
            self._sel_start_pos = None
            self._is_selecting = False
            self._selection_focus_pos = None
            
            # Auto-copy selection settings
            self.auto_copy_enabled = True
            self.last_copied_text = ""
            self._skip_copy_classes = {
                "ConsoleWindowClass",              # CMD / PowerShell
                "CASCADIA_HOSTING_WINDOW_CLASS",   # Windows Terminal
                "Progman",                         # Desktop wallpaper
                "WorkerW",                         # Desktop icon layer
                "Shell_TrayWnd",                   # Taskbar
            }

            
            # Active-form liquid hands & gesture engine
            self.gesture = None
            self.gesture_t = 0.0
            self.gesture_duration = 3.2
            self._gesture_is_manual = False
            self.idle_threshold = 45.0                 # Must be idle 45s before any random gesture
            self.random_gesture_timer = random.uniform(60.0, 120.0)
            
            #Text Prompt
            self._base_size = (240, 240)
            self._prompt_size = (540, 240)
    
            # Fine stardust concentrated around Keta -> left side of the bar
            self._sparkles = [
                (
                    random.gauss(125.0, 52.0),           # x: dense near Keta & bridge
                    random.gauss(0.0, 22.0),             # y: soft vertical spread
                    random.uniform(0.6, 1.5),            # tiny pinpoint radius
                    random.uniform(0.0, 6.28),           # twinkle phase
                    random.random() < 0.14,              # ~14% are 4-point star flares
                )
                for _ in range(75)
            ]
    
    
            # Transparent text input overlaid inside the prompt capsule
            self.prompt_input = QLineEdit(self)
            self.prompt_input.setPlaceholderText("Ask me anything...")
            self.prompt_input.setStyleSheet("""
                QLineEdit {
                    background: transparent;
                    border: none;
                    color: #d4fbff;
                    font-size: 16px;
                    font-family: 'Segoe UI';
                    selection-background-color: #1f6f82;
                }
            """)
            self.prompt_input.returnPressed.connect(self._submit_prompt)
            self.prompt_input.hide()
    
            # Clickable icon rects (updated during paint)
            self._mic_rect = QRectF()
            self._send_rect = QRectF()
            
            # Head sticker visual cue for auto-copy
            self._copy_sticker_timer = 0.0
            self._copy_sticker_duration = 2.2
        
    
    
    @staticmethod
    def _ease_in_out_cubic(t: float) -> float:
        return 4 * t * t * t if t < 0.5 else 1 - pow(-2 * t + 2, 3) / 2

    @staticmethod
    def _sample_path(path: QPainterPath, count: int = 96) -> list[QPointF]:
        """Samples N evenly spaced points around any closed QPainterPath."""
        return [path.pointAtPercent(i / count) for i in range(count)]

    @staticmethod
    def _morph_paths(path_a: QPainterPath, path_b: QPainterPath, t: float, count: int = 96) -> QPainterPath:
        """Liquidly interpolates between two shapes into a smooth closed QPainterPath."""
        pts_a = KetaAvatar._sample_path(path_a, count)
        pts_b = KetaAvatar._sample_path(path_b, count)

        lerped = [
            QPointF(
                a.x() + (b.x() - a.x()) * t,
                a.y() + (b.y() - a.y()) * t,
            )
            for a, b in zip(pts_a, pts_b)
        ]

        # Rebuild as a smooth closed quadratic spline (no jagged polygon edges)
        morphed = QPainterPath()
        start_mid = QPointF(
            (lerped[-1].x() + lerped[0].x()) * 0.5,
            (lerped[-1].y() + lerped[0].y()) * 0.5,
        )
        morphed.moveTo(start_mid)
        for i in range(count):
            curr = lerped[i]
            nxt = lerped[(i + 1) % count]
            mid = QPointF((curr.x() + nxt.x()) * 0.5, (curr.y() + nxt.y()) * 0.5)
            morphed.quadTo(curr, mid)
        morphed.closeSubpath()
        return morphed

    
        
    def contextMenuEvent(self, event):
        self._drag_offset = None  # Cancel any active drag before opening menu

        menu = QMenu(self)
        menu.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        menu.setStyleSheet("""
            QMenu { background-color: #0b161d; color: #bdf6ff; border: 1px solid #2ab7ca; }
            QMenu::item:selected { background-color: #16404d; }
        """)

        # Core Stages
        menu.addAction("01 Idle Badge", lambda: self.set_state("badge"))
        menu.addAction("02 Active Assistant", lambda: self.set_state("active"))
        menu.addAction("03 Speaking", lambda: self.set_state("speaking"))
        menu.addAction("04 Interaction Card", lambda: self.set_state("card"))
        menu.addSeparator()

        # Fun Morph Forms
        menu.addAction("Form: EMO Robot", lambda: self.set_state("emo_robot"))
        menu.addAction("Form: Retro CRT TV", lambda: self.set_state("retro_tv"))
        menu.addSeparator()

        # One-Shot Motion Tricks
        menu.addAction("Anim: 360° Vertical Spin", lambda: self.trigger_animation("spin_360"))
        menu.addSeparator()
        
        #Prompt bar
        menu.addAction("05 Prompt Bar", lambda: self.set_state("prompt"))
        
        #Temporary Gaze testing to be DELTETE
        engaged_label = "Mode: Engaged (ON)" if self.is_engaged else "Mode: Engaged (OFF)"
        menu.addAction(engaged_label, lambda: self.set_engaged(not self.is_engaged))

        auto_copy_action = menu.addAction("Auto-Copy on Select")
        auto_copy_action.setCheckable(True)
        auto_copy_action.setChecked(self.auto_copy_enabled)
        auto_copy_action.toggled.connect(
            lambda checked: setattr(self, "auto_copy_enabled", checked)
        )
        menu.addSeparator()

        menu.addAction("Quit Keta", self.close)
        
        g_menu = menu.addMenu("Gestures (Active)")
        g_menu.addAction("Thinking", lambda: self.trigger_gesture("thinking", 3.5))
        g_menu.addAction("Confused", lambda: self.trigger_gesture("confused", 3.5))
        g_menu.addAction("Wave", lambda: self.trigger_gesture("wave", 2.6))
        g_menu.addAction("Shrug", lambda: self.trigger_gesture("shrug", 3.0))
        

        # Keep a reference so Python doesn't garbage-collect the non-blocking menu
        self._active_menu = menu
        menu.popup(event.globalPos())
        event.accept()

    def set_state(self, new_state: str):
        if new_state == self.state:
            return
        old_state = self.state
        self.prev_state = old_state
        self.state = new_state
        self.morph_t = 0.0

        if new_state == "prompt":
            w, h = self._prompt_size
            self.setFixedSize(w, h)
            # Keep bar inside the right edge of the screen
            screen = self.screen()
            if screen is not None:
                s_rect = screen.availableGeometry()
                if self.x() + w > s_rect.right():
                    self.move(max(s_rect.left(), s_rect.right() - w - 16), self.y())

            cy = h / 2.0
            self.prompt_input.setGeometry(155, int(cy - 18), 275, 36)
            self.prompt_input.show()
            self.activateWindow()
            self.prompt_input.setFocus()

        elif old_state == "prompt":
            self.prompt_input.clearFocus()
            self.prompt_input.hide()
            w, h = self._base_size
            self.setFixedSize(w, h)
            self.activateWindow()
            self.setFocus(Qt.FocusReason.OtherFocusReason)
            QTimer.singleShot(0, self.setFocus)
            
    def set_worker_state(self, new_state: str):
        """Handles state changes from LLM/audio workers without closing an open prompt bar."""
        if self.state == "prompt":
            if new_state in ("speaking", "active"):
                self.prompt_input.setPlaceholderText("Ask me anything...")
            return
        self.set_state(new_state)


    def set_audio_level(self, level: float):
        self._target_audio = max(0.0, min(1.0, level))
        
    def trigger_animation(self, name: str, duration: float = 0.85):
        self.active_anim = name
        self.anim_t = 0.0
        self.anim_duration = duration

    def _tick(self):
        self.phase += 0.06
        self.blink_timer = (self.blink_timer + 0.016) % 4.2

        if self.state == "speaking" and self._target_audio == 0.0:
            sim = 0.5 + 0.4 * math.sin(self.phase * 2.1) * math.cos(self.phase * 0.9)
            self.audio_level += (max(0.05, sim) - self.audio_level) * 0.25
        else:
            self.audio_level += (self._target_audio - self.audio_level) * 0.3
            
            
        self._update_gaze(0.016)
        if self._copy_sticker_timer > 0.0:
         self._copy_sticker_timer = max(0.0, self._copy_sticker_timer - 0.016)

            
        if self.morph_t < 1.0:
            self.morph_t = min(1.0, self.morph_t + (0.016 / self.morph_duration))
            
        if self.active_anim is not None:
            self.anim_t += 0.016 / self.anim_duration
            if self.anim_t >= 1.0:
                self.active_anim = None
                self.anim_t = 0.0
        if self.state == "active":
            if self.droplet_t < 1.0:
                self.droplet_t = min(1.0, self.droplet_t + (0.016 / 0.70))
        else:
            if self.droplet_t > 0.0:
                self.droplet_t = max(0.0, self.droplet_t - (0.016 / 0.32))
                
        # Gesture lifecycle: strictly idle-only unless manually triggered
        if self.state == "active" and self.morph_t >= 1.0:
            idle_sec = get_system_idle_seconds()

            if self.gesture is not None:
                # If user starts typing/working during a random gesture, retract smoothly right away
                if not self._gesture_is_manual and idle_sec < 1.0 and self.gesture_t < 0.78:
                    self.gesture_t = 0.78

                self.gesture_t += 0.016 / self.gesture_duration
                if self.gesture_t >= 1.0:
                    self.gesture = None
                    self.gesture_t = 0.0
                    self._gesture_is_manual = False
                    self.random_gesture_timer = random.uniform(60.0, 120.0)
            else:
                # Only count down when user is genuinely away and not in conversation
                if idle_sec >= self.idle_threshold and not self.is_engaged:
                    self.random_gesture_timer -= 0.016
                    if self.random_gesture_timer <= 0.0:
                        pick = random.choice(["thinking", "confused", "wave", "shrug"])
                        self.trigger_gesture(pick, random.uniform(3.0, 4.0), manual=False)
                else:
                    # Keep timer paused while you're actively working
                    self.random_gesture_timer = max(self.random_gesture_timer, 15.0)
        else:
            self.gesture = None
            self.gesture_t = 0.0
            self._gesture_is_manual = False

        self.update()

    # --- Shared Face & Glass Helpers ---
    def _draw_face(self, painter: QPainter, cx: float, cy: float, scale: float = 1.0, show_brows: bool = True):
        blink = 0.15 if 3.95 < self.blink_timer < 4.10 else 1.0

        eye_offset_x = 12.0 * scale
        eye_w = 7.5 * scale
        eye_h = 10.5 * scale * blink

        look_x = math.sin(self.phase * 0.45) * 1.8 * scale
        look_y = math.cos(self.phase * 0.35) * 1.2 * scale

        for sign in (-1, 1):
            ex = cx + sign * eye_offset_x + look_x
            ey = cy + look_y

            glow = QRadialGradient(QPointF(ex, ey), eye_w * 2.2)
            glow.setColorAt(0.0, QColor(80, 245, 255, 170))
            glow.setColorAt(1.0, QColor(0, 210, 255, 0))
            painter.setBrush(glow)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(ex, ey), eye_w * 2.2, eye_w * 2.2)

            painter.setBrush(QColor(155, 252, 255, 250))
            painter.drawEllipse(QPointF(ex, ey), eye_w * 0.58, eye_h * 0.58)

            if show_brows:
                brow_y = ey - 10.5 * scale - (2.0 * scale if self.state == "speaking" else 0.0)
                brow_path = QPainterPath()
                brow_path.moveTo(ex - 6.0 * scale, brow_y + (1.5 * scale if sign == -1 else -1.0 * scale))
                brow_path.quadTo(
                    ex,
                    brow_y - 2.8 * scale,
                    ex + 6.0 * scale,
                    brow_y + (-1.0 * scale if sign == -1 else 1.5 * scale),
                )
                painter.setPen(
                    QPen(
                        QColor(135, 245, 255, 230),
                        2.2 * scale,
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,
                    )
                )
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(brow_path)

#Replaced with _draw_glass_hand and _draw_active_gestures in body_ui/keta_canvas.py with these three methods:
    # def _draw_glass_hand(
    #     self,
    #     painter: QPainter,
    #     x: float,
    #     y: float,
    #     rot_deg: float,
    #     scale: float,
    #     flip_x: bool = False,
    #     opacity: float = 1.0,
    # ):
    #     """Draws a single organic 3D liquid-glass mitten hand."""
    #     if scale <= 0.05 or opacity <= 0.02:
    #         return

    #     # Rounded liquid palm + subtle thumb silhouette
    #     hand = QPainterPath()
    #     hand.moveTo(0.0, -13.0)
    #     hand.cubicTo(8.5, -13.0, 11.0, -4.0, 10.0, 5.0)
    #     hand.cubicTo(9.0, 12.5, 2.0, 14.0, -4.0, 12.5)
    #     # Thumb lobe
    #     hand.cubicTo(-9.5, 11.0, -14.5, 5.5, -12.5, 0.5)
    #     hand.cubicTo(-11.0, -2.5, -7.5, -1.5, -6.5, -4.5)
    #     hand.cubicTo(-6.0, -9.5, -4.5, -13.0, 0.0, -13.0)
    #     hand.closeSubpath()

    #     painter.save()
    #     painter.setOpacity(opacity)
    #     painter.translate(x, y)
    #     painter.rotate(rot_deg)
    #     painter.scale(-scale if flip_x else scale, scale)

    #     # Reuse Keta's 3D Fresnel glass shader so hands match his body
    #     self._render_glass_volume(painter, hand, hand.boundingRect())

    #     # Crisp liquid specular glint on the palm
    #     painter.setBrush(QColor(225, 254, 255, 195))
    #     painter.setPen(Qt.PenStyle.NoPen)
    #     painter.drawEllipse(QPointF(2.5, -6.0), 3.0, 1.8)
    #     painter.restore()

    # def _draw_active_gestures(self, painter: QPainter, cx: float, cy: float):
    #     """Grows hands from Keta's flanks, animates the active gesture, and retracts them."""
    #     if self.gesture is None:
    #         return

    #     t = self.gesture_t
    #     # Smooth grow-in (0..0.22), hold (0.22..0.78), retract (0.78..1.0)
    #     if t < 0.22:
    #         grow = 1.0 - pow(1.0 - (t / 0.22), 3)
    #     elif t > 0.78:
    #         grow = 1.0 - pow(1.0 - ((1.0 - t) / 0.22), 3)
    #     else:
    #         grow = 1.0

    #     # Bud-out origins on Keta's left and right flanks
    #     l_origin = (cx - 46.0, cy + 16.0)
    #     r_origin = (cx + 46.0, cy + 16.0)

    #     # Default hidden state
    #     l_target, l_rot, l_scale = l_origin, 0.0, 0.0
    #     r_target, r_rot, r_scale = r_origin, 0.0, 0.0

    #     if self.gesture == "thinking":
    #         # Right hand rises to chin with a slow thoughtful tap; left hand rests tucked
    #         tap = math.sin(self.phase * 4.0) * 2.0 * grow
    #         r_target = (cx + 12.0, cy + 11.0 + tap)
    #         r_rot = -32.0 + math.sin(self.phase * 4.0) * 5.0
    #         r_scale = 0.92

    #         l_target = (cx - 44.0, cy + 28.0)
    #         l_rot = 22.0
    #         l_scale = 0.78

    #     elif self.gesture == "confused":
    #         # Right hand scratches upper dome; left hand opens outward palm-up
    #         scratch = math.sin(self.phase * 8.0)
    #         r_target = (cx + 46.0 + scratch * 2.5, cy - 34.0 + abs(scratch) * 2.0)
    #         r_rot = -38.0 + scratch * 10.0
    #         r_scale = 0.88

    #         l_target = (cx - 64.0, cy + 4.0 + math.sin(self.phase * 2.5) * 2.0)
    #         l_rot = -62.0
    #         l_scale = 0.90

    #         # Subtle floating glowing '?' next to Keta's head
    #         painter.save()
    #         painter.setOpacity(grow * 0.85)
    #         font = painter.font()
    #         font.setPointSize(16)
    #         font.setBold(True)
    #         painter.setFont(font)
    #         painter.setPen(QColor(135, 250, 255, 235))
    #         q_bob = math.sin(self.phase * 3.0) * 3.0
    #         painter.drawText(QPointF(cx - 52.0, cy - 46.0 + q_bob), "?")
    #         painter.restore()

    #     elif self.gesture == "wave":
    #         # Cheerful right-hand wave
    #         wave_swing = math.sin(self.phase * 11.0)
    #         r_target = (cx + 64.0 + wave_swing * 4.0, cy - 18.0)
    #         r_rot = 20.0 + wave_swing * 26.0
    #         r_scale = 0.95

    #     elif self.gesture == "shrug":
    #         # Both hands lift outward palms-up
    #         lift = math.sin(self.phase * 3.0) * 2.5
    #         l_target = (cx - 64.0, cy + 4.0 + lift)
    #         l_rot = -58.0
    #         l_scale = 0.90

    #         r_target = (cx + 64.0, cy + 4.0 + lift)
    #         r_rot = 58.0
    #         r_scale = 0.90

    #     # Interpolate positions from flanks -> gesture pose
    #     if l_scale > 0.0:
    #         lx = l_origin[0] + (l_target[0] - l_origin[0]) * grow
    #         ly = l_origin[1] + (l_target[1] - l_origin[1]) * grow
    #         self._draw_glass_hand(painter, lx, ly, l_rot * grow, l_scale * (0.25 + 0.75 * grow), flip_x=True, opacity=grow)

    #     if r_scale > 0.0:
    #         rx = r_origin[0] + (r_target[0] - r_origin[0]) * grow
    #         ry = r_origin[1] + (r_target[1] - r_origin[1]) * grow
    #         self._draw_glass_hand(painter, rx, ry, r_rot * grow, r_scale * (0.25 + 0.75 * grow), flip_x=False, opacity=grow)

    @staticmethod
    def _build_five_finger_hand(wrist: QPointF, rot_deg: float, scale: float, flip_x: bool = False) -> QPainterPath:
        """Builds a slimmer, organic 5-fingered hand path anchored at the wrist."""
        local = QPainterPath()
        local.addEllipse(QPointF(0.0, -7.5), 6.8, 7.2)

        # Slimmer finger tips for a cleaner glass silhouette
        fingers = [
            (-5.5,  -9.0, -9.0, -17.5, 1.55),  # Pinky
            (-2.5, -12.0, -3.8, -22.5, 1.65),  # Ring
            ( 0.6, -12.8,  0.6, -24.0, 1.75),  # Middle
            ( 3.6, -11.8,  4.8, -21.5, 1.65),  # Index
            ( 6.0,  -6.0, 11.2, -11.5, 1.85),  # Thumb
        ]

        stroker = QPainterPathStroker()
        stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
        stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

        hand = local
        for bx, by, tx, ty, w in fingers:
            f_line = QPainterPath()
            f_line.moveTo(bx, by)
            f_line.quadTo((bx + tx) * 0.5, (by + ty) * 0.5 - 1.0, tx, ty)
            stroker.setWidth(w * 2.0)
            hand = hand.united(stroker.createStroke(f_line))

        t = QTransform()
        t.translate(wrist.x(), wrist.y())
        t.rotate(rot_deg)
        t.scale(-scale if flip_x else scale, scale)
        return t.map(hand)

    def _draw_connected_arm(
        self,
        painter: QPainter,
        shoulder: QPointF,
        elbow: QPointF,
        wrist: QPointF,
        hand_rot: float,
        scale: float,
        flip_x: bool,
        grow: float,
    ):
        """Draws a muted, translucent liquid-glass arm + hand without harsh neon seams."""
        if grow <= 0.03:
            return

        cur_elbow = QPointF(
            shoulder.x() + (elbow.x() - shoulder.x()) * grow,
            shoulder.y() + (elbow.y() - shoulder.y()) * grow,
        )
        cur_wrist = QPointF(
            shoulder.x() + (wrist.x() - shoulder.x()) * grow,
            shoulder.y() + (wrist.y() - shoulder.y()) * grow,
        )

        arm_line = QPainterPath()
        arm_line.moveTo(shoulder)
        arm_line.quadTo(cur_elbow, cur_wrist)

        stroker = QPainterPathStroker()
        stroker.setWidth(11.5 * (0.45 + 0.55 * grow))
        stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
        stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        arm_body = stroker.createStroke(arm_line)

        hand_path = self._build_five_finger_hand(
            cur_wrist,
            hand_rot * grow,
            scale * (0.35 + 0.65 * grow),
            flip_x=flip_x,
        )
        full_limb = arm_body.united(hand_path)

        # Soft, low-glare translucent shading (blends cleanly with Keta's body)
        painter.save()
        painter.setOpacity(0.68 * grow)

        fill_grad = QLinearGradient(shoulder, cur_wrist)
        fill_grad.setColorAt(0.0, QColor(12, 34, 44, 150))
        fill_grad.setColorAt(0.6, QColor(18, 56, 70, 175))
        fill_grad.setColorAt(1.0, QColor(42, 130, 152, 190))
        painter.setBrush(fill_grad)
        painter.setPen(QPen(QColor(115, 232, 248, 125), 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(full_limb)

        # Subtle inner rim highlight
        painter.setClipPath(full_limb)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(165, 245, 255, 65), 3.0))
        painter.drawPath(full_limb)
        painter.restore()

    def _draw_active_gestures(self, painter: QPainter, cx: float, cy: float):
        """Grows connected liquid arms & 5-fingered hands for expressive gestures."""
        if self.gesture is None:
            return

        t = self.gesture_t
        if t < 0.22:
            grow = 1.0 - pow(1.0 - (t / 0.22), 3)
        elif t > 0.78:
            grow = 1.0 - pow(1.0 - ((1.0 - t) / 0.22), 3)
        else:
            grow = 1.0

        # Anchor shoulders directly inside Keta's left and right flanks
        l_shoulder = QPointF(cx - 40.0, cy + 20.0)
        r_shoulder = QPointF(cx + 38.0, cy + 16.0)

        show_mouth = False

        if self.gesture == "wave":
            # Matches your reference: left arm bends up waving, right arm hangs relaxed
            swing = math.sin(self.phase * 4.5) * 14.0
            self._draw_connected_arm(
                painter,
                shoulder=l_shoulder,
                elbow=QPointF(cx - 58.0, cy + 44.0),
                wrist=QPointF(cx - 32.0 + swing * 0.25, cy + 12.0),
                hand_rot=-12.0 + swing,
                scale=0.92,
                flip_x=False,
                grow=grow,
            )
            self._draw_connected_arm(
                painter,
                shoulder=r_shoulder,
                elbow=QPointF(cx + 62.0, cy + 28.0),
                wrist=QPointF(cx + 66.0, cy + 54.0),
                hand_rot=168.0,
                scale=0.88,
                flip_x=True,
                grow=grow,
            )
            show_mouth = True

        elif self.gesture == "thinking":
            # Left arm bends up to chin with gentle finger tap; right arm relaxed
            tap = math.sin(self.phase * 4.5) * 2.5
            self._draw_connected_arm(
                painter,
                shoulder=l_shoulder,
                elbow=QPointF(cx - 56.0, cy + 42.0),
                wrist=QPointF(cx - 10.0, cy + 14.0 + tap),
                hand_rot=28.0,
                scale=0.86,
                flip_x=False,
                grow=grow,
            )
            self._draw_connected_arm(
                painter,
                shoulder=r_shoulder,
                elbow=QPointF(cx + 56.0, cy + 32.0),
                wrist=QPointF(cx + 58.0, cy + 54.0),
                hand_rot=172.0,
                scale=0.82,
                flip_x=True,
                grow=grow,
            )

        elif self.gesture == "confused":
            # Right arm bends up to scratch head; left arm opens outward
            scratch = math.sin(self.phase * 8.0) * 4.0
            self._draw_connected_arm(
                painter,
                shoulder=r_shoulder,
                elbow=QPointF(cx + 68.0, cy - 6.0),
                wrist=QPointF(cx + 42.0 + scratch * 0.5, cy - 34.0),
                hand_rot=-42.0 + scratch * 2.0,
                scale=0.85,
                flip_x=True,
                grow=grow,
            )
            self._draw_connected_arm(
                painter,
                shoulder=l_shoulder,
                elbow=QPointF(cx - 64.0, cy + 28.0),
                wrist=QPointF(cx - 68.0, cy + 4.0),
                hand_rot=-55.0,
                scale=0.86,
                flip_x=False,
                grow=grow,
            )
            show_mouth = True

        elif self.gesture == "shrug":
            lift = math.sin(self.phase * 3.0) * 3.0
            self._draw_connected_arm(
                painter,
                shoulder=l_shoulder,
                elbow=QPointF(cx - 62.0, cy + 32.0),
                wrist=QPointF(cx - 66.0, cy + 4.0 + lift),
                hand_rot=-58.0,
                scale=0.88,
                flip_x=False,
                grow=grow,
            )
            self._draw_connected_arm(
                painter,
                shoulder=r_shoulder,
                elbow=QPointF(cx + 62.0, cy + 32.0),
                wrist=QPointF(cx + 66.0, cy + 4.0 + lift),
                hand_rot=58.0,
                scale=0.88,
                flip_x=True,
                grow=grow,
            )

        # Expressive glowing cyan oval mouth (matches reference)
        if show_mouth:
            painter.save()
            painter.setOpacity(grow * 0.9)
            mx = cx + self.gaze_x * 9.0
            my = cy - 1.5 + self.gaze_y * 4.0
            painter.setBrush(QColor(115, 248, 255, 235))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(mx, my), 6.2, 3.6)
            painter.restore()

    def _draw_copy_sticker(self, painter: QPainter):
        """Draws an animated sticky-note sticker on Keta's forehead when text is copied."""
        if self._copy_sticker_timer <= 0.0:
            return

        total = self._copy_sticker_duration
        elapsed = total - self._copy_sticker_timer
        remaining = self._copy_sticker_timer

        # 3-phase animation: slap-on bounce -> stuck -> gentle peel-off
        if elapsed < 0.22:
            t = elapsed / 0.22
            # Slight overshoot so it feels like a sticker slapping onto the head
            scale = 0.35 + 0.80 * math.sin(t * math.pi * 0.65)
            opacity = min(1.0, t * 2.2)
            drop_y = (1.0 - t) * -12.0
            extra_rot = (1.0 - t) * -10.0
        elif remaining < 0.35:
            t = remaining / 0.35
            scale = 0.85 + 0.15 * t
            opacity = t
            drop_y = (1.0 - t) * -10.0
            extra_rot = (1.0 - t) * 14.0
        else:
            scale = 1.0
            opacity = 1.0
            drop_y = 0.0
            extra_rot = math.sin(self.phase * 1.4) * 1.8

        # Anchor on Keta's upper-right forehead (adjusted for prompt bar layout)
        bob = math.sin(self.phase * 1.1) * 3.0
        if self.state == "prompt":
            ax = 96.0
            ay = self.height() / 2.0 - 44.0 + drop_y
        else:
            ax = self.width() / 2.0 + 30.0
            ay = self.height() / 2.0 - 48.0 + bob + drop_y

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setOpacity(max(0.0, min(1.0, opacity)))
        painter.translate(ax, ay)
        painter.rotate(14.0 + extra_rot)
        painter.scale(scale, scale)

        s = 15.0     # Half-size (30x30 sticker)
        fold = 7.5   # Curled bottom-right corner size

        # Sticker silhouette with folded corner
        note_path = QPainterPath()
        note_path.moveTo(-s, -s)
        note_path.lineTo(s, -s)
        note_path.lineTo(s, s - fold)
        note_path.lineTo(s - fold, s)
        note_path.lineTo(-s, s)
        note_path.closeSubpath()

        # Neon yellow outer glow halo
        glow_r = s * 2.15
        glow = QRadialGradient(QPointF(0.0, 0.0), glow_r)
        glow.setColorAt(0.0, QColor(238, 255, 20, 150))
        glow.setColorAt(0.55, QColor(225, 255, 0, 55))
        glow.setColorAt(1.0, QColor(225, 255, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(0.0, 0.0), glow_r, glow_r)

        # Soft drop shadow so it sits visibly on top of Keta's head
        painter.save()
        painter.translate(2.0, 3.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(4, 18, 26, 110))
        painter.drawPath(note_path)
        painter.restore()

        # Electric neon yellow fill + bright glowing rim
        note_grad = QLinearGradient(-s, -s, s, s)
        note_grad.setColorAt(0.0, QColor(250, 255, 115, 252))
        note_grad.setColorAt(1.0, QColor(228, 255, 0, 252))
        painter.setBrush(note_grad)
        painter.setPen(QPen(QColor(255, 255, 200, 245), 1.4))
        painter.drawPath(note_path)

        # Top glossy highlight strip
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 240, 140))
        painter.drawRect(QRectF(-s + 1.0, -s + 1.0, (s * 2.0) - 2.0, 4.5))

        # Curled bottom-right corner flap
        flap = QPolygonF([
            QPointF(s, s - fold),
            QPointF(s - fold, s - fold),
            QPointF(s - fold, s),
        ])
        painter.setBrush(QColor(196, 224, 0, 250))
        painter.setPen(QPen(QColor(145, 170, 0, 220), 0.9))
        painter.drawPolygon(flap)

        # High-contrast dark checkmark so it pops against neon yellow
        check_pen = QPen(
            QColor(14, 22, 28, 250),
            3.0,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(check_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        check = QPainterPath()
        check.moveTo(-7.5, 0.5)
        check.lineTo(-2.0, 5.5)
        check.lineTo(7.0, -5.5)
        painter.drawPath(check)

        # Neon yellow pop sparkles right when the sticker lands
        if elapsed < 0.35:
            spark_a = int(245 * (1.0 - elapsed / 0.35))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(242, 255, 45, spark_a))
            painter.drawEllipse(QPointF(s + 5.0, -s - 2.0), 2.5, 2.5)
            painter.drawEllipse(QPointF(-s - 4.0, -s + 3.0), 1.9, 1.9)

        painter.restore()
        
    def _glass_gradient(self, top_left: QPointF, bottom_right: QPointF) -> QLinearGradient:
        grad = QLinearGradient(top_left, bottom_right)
        grad.setColorAt(0.0, QColor(28, 72, 86, 210))
        grad.setColorAt(0.55, QColor(14, 34, 44, 225))
        grad.setColorAt(1.0, QColor(34, 155, 185, 195))
        return grad

    def _render_glass_volume(self, painter: QPainter, path: QPainterPath, bounds: QRectF):
        """Applies feathered 3D Fresnel glass shading to ANY procedural or morphed QPainterPath."""
        cx = bounds.center().x()
        top_y = bounds.top()
        bot_y = bounds.bottom()

        # 1. Deep smoky-teal glass base (smoothly darker in the core)
        core_grad = QRadialGradient(QPointF(cx, bounds.center().y() + 2.0), bounds.height() * 0.65)
        core_grad.setColorAt(0.0, QColor(10, 24, 32, 242))
        core_grad.setColorAt(0.72, QColor(14, 38, 48, 238))
        core_grad.setColorAt(1.0, QColor(32, 118, 140, 225))
        painter.setBrush(core_grad)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(path)

        # 2. Feathered multi-pass Fresnel inner glow (replaces the flat 2D border)
        painter.save()
        painter.setClipPath(path)

        # Vertical light bias: brighter cyan caustic at the bottom, softer at the top
        fresnel_grad = QLinearGradient(QPointF(cx, top_y), QPointF(cx, bot_y))
        fresnel_grad.setColorAt(0.0, QColor(115, 242, 255, 255))
        fresnel_grad.setColorAt(0.45, QColor(52, 215, 242, 190))
        fresnel_grad.setColorAt(1.0, QColor(140, 250, 255, 255))

        # Stacked translucent passes simulate a true Gaussian inner blur
        passes = [
            (24.0, 0.05),
            (18.0, 0.07),
            (13.0, 0.10),
            (8.5,  0.14),
            (4.8,  0.22),
            (2.2,  0.35),
        ]
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for width, opacity in passes:
            painter.setOpacity(opacity)
            pen = QPen(fresnel_grad, width)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.drawPath(path)

        painter.setOpacity(1.0)
        painter.restore()

        # 3. Ultra-subtle outer edge catch-light
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(150, 248, 255, 85), 0.8))
        painter.drawPath(path)
        
    def _draw_active_droplets(self, painter: QPainter, cx: float, cy: float, progress: float):
        """Renders the 6 orbiting glass droplets rising and fading out of Keta's body."""
        if progress <= 0.001:
            return

        droplets = [
            (-50.0, -54.0, 3.2, 3.2,  0.0, 0.0),   # Top-left tiny
            (-60.0, -34.0, 6.8, 8.2, 24.0, 1.1),   # Upper-left oval
            (58.0,  -20.0, 4.4, 4.4,  0.0, 0.7),   # Mid-right small
            (-32.0,  68.0, 6.2, 6.6, 18.0, 2.2),   # Bottom-left medium
            (36.0,   58.0, 6.0, 7.6, 16.0, 2.9),   # Bottom-right medium
            (48.0,   49.0, 2.8, 2.8,  0.0, 3.6),   # Bottom-right tiny
        ]

        stagger_step = 0.055
        active_span = 1.0 - (len(droplets) - 1) * stagger_step

        for idx, (dx, dy, rx, ry, rot, offset) in enumerate(droplets):
            delay = idx * stagger_step
            local_t = max(0.0, min(1.0, (progress - delay) / active_span))
            if local_t <= 0.0:
                continue

            # Ease-out cubic: launches smoothly from the body and settles gently into orbit
            eased = 1.0 - pow(1.0 - local_t, 3)

            # Start tucked inside the body & slightly lower so each bubble rises upward
            start_x = dx * 0.45
            start_y = dy * 0.45 + 18.0
            bob = math.sin(self.phase * 1.35 + offset) * 3.5 * eased

            px = cx + start_x + (dx - start_x) * eased
            py = cy + start_y + (dy + bob - start_y) * eased

            scale = 0.25 + 0.75 * eased
            srx, sry = rx * scale, ry * scale
            alpha = min(1.0, local_t * 1.45)

            painter.save()
            painter.setOpacity(alpha)
            painter.translate(px, py)
            painter.rotate(rot)

            d_grad = QRadialGradient(QPointF(-srx * 0.25, -sry * 0.25), max(srx, sry) * 1.25)
            d_grad.setColorAt(0.0, QColor(20, 56, 68, 205))
            d_grad.setColorAt(0.65, QColor(12, 34, 44, 225))
            d_grad.setColorAt(1.0, QColor(95, 236, 252, 235))
            painter.setBrush(d_grad)
            painter.setPen(QPen(QColor(145, 248, 255, 165), 0.9))
            painter.drawEllipse(QPointF(0.0, 0.0), srx, sry)

            painter.setBrush(QColor(225, 254, 255, 215))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(-srx * 0.30, -sry * 0.32), srx * 0.25, sry * 0.25)
            painter.restore()

        

    def _get_silhouette(self, state: str) -> QPainterPath:
        w, h = self.width(), self.height()
        cx = w / 2.0
        
        if state == "emo_robot":
            # Rounded cubic EMO-style head silhouette
            cy = h * 0.50 + math.sin(self.phase * 1.1) * 3.5
            p = QPainterPath()
            p.addRoundedRect(QRectF(cx - 56.0, cy - 48.0, 112.0, 96.0), 26.0, 26.0)
            return p

        if state == "retro_tv":
            # Classic slightly curved CRT TV box
            cy = h * 0.52 + math.sin(self.phase * 0.9) * 2.5
            p = QPainterPath()
            p.addRoundedRect(QRectF(cx - 64.0, cy - 44.0, 128.0, 92.0), 16.0, 16.0)
            return p

        if state == "badge":
            float_y = math.sin(self.phase * 0.85) * 3.5
            cy = h * 0.56 + float_y
            sway = math.sin(self.phase * 0.75) * 10.0
            tip_x = cx + sway
            tip_y = cy - 58.0 + abs(sway) * 0.22
            bot_y = cy + 42.0
            p = QPainterPath()
            p.moveTo(tip_x, tip_y)
            p.cubicTo(tip_x - sway * 0.35 + 6.0, tip_y + 18.0, cx + 42.0, cy - 6.0, cx + 38.0, cy + 16.0)
            p.cubicTo(cx + 34.0, bot_y + 6.0, cx - 34.0, bot_y + 6.0, cx - 38.0, cy + 16.0)
            p.cubicTo(cx - 42.0, cy - 6.0, tip_x - sway * 0.35 - 6.0, tip_y + 18.0, tip_x, tip_y)
            p.closeSubpath()
            return p

        if state == "active":
            float_y = math.sin(self.phase * 1.05) * 5.5
            cy = h * 0.47 + float_y
            w1 = math.sin(self.phase * 1.15) * 2.2
            w2 = math.cos(self.phase * 1.05) * 2.4
            p = QPainterPath()
            p.moveTo(cx - 2.0, cy - 64.0)
            p.cubicTo(cx + 28.0, cy - 64.0, cx + 42.0, cy - 42.0, cx + 44.0, cy - 18.0)
            p.cubicTo(cx + 46.0, cy - 2.0, cx + 60.0, cy + 12.0 + w1, cx + 54.0, cy + 26.0 + w1)
            p.cubicTo(cx + 50.0, cy + 36.0 + w1, cx + 42.0, cy + 34.0, cx + 35.0, cy + 32.0)
            p.cubicTo(cx + 24.0, cy + 36.0, cx + 24.0, cy + 56.0 - w2, cx + 2.0, cy + 66.0 - w2)
            p.cubicTo(cx - 14.0, cy + 70.0 - w2, cx - 20.0, cy + 62.0, cx - 22.0, cy + 54.0)
            p.cubicTo(cx - 26.0, cy + 50.0, cx - 34.0, cy + 50.0 + w2 * 0.6, cx - 35.0, cy + 40.0 + w2 * 0.6)
            p.cubicTo(cx - 36.0, cy + 30.0, cx - 34.0, cy + 22.0, cx - 42.0, cy + 24.0)
            p.cubicTo(cx - 50.0, cy + 28.0 - w1, cx - 56.0, cy + 36.0 - w1, cx - 62.0, cy + 26.0 - w1)
            p.cubicTo(cx - 68.0, cy + 16.0 - w1, cx - 52.0, cy + 2.0, cx - 48.0, cy - 16.0)
            p.cubicTo(cx - 45.0, cy - 42.0, cx - 30.0, cy - 64.0, cx - 2.0, cy - 64.0)
            p.closeSubpath()
            return p

        if state == "speaking":
            # Audio-reactive liquid orb (pulses with self.audio_level)
            cy = h * 0.50
            base_r = 56.0 + self.audio_level * 14.0
            p = QPainterPath()
            steps = 48
            pts = []
            for i in range(steps):
                ang = (2.0 * math.pi * i) / steps
                ripple = (
                    math.sin(ang * 3 + self.phase * 4.0) * (3.0 + self.audio_level * 8.0)
                    + math.cos(ang * 5 - self.phase * 3.0) * (1.5 + self.audio_level * 5.0)
                )
                r = base_r + ripple
                pts.append(QPointF(cx + math.cos(ang) * r, cy + math.sin(ang) * r))
            p.moveTo(pts[0])
            for pt in pts[1:]:
                p.lineTo(pt)
            p.closeSubpath()
            return p
        
        if state == "emo_robot":
            cy = h * 0.50 + math.sin(self.phase * 1.1) * 3.5
            p = QPainterPath()
            p.addRoundedRect(QRectF(cx - 56.0, cy - 48.0, 112.0, 96.0), 26.0, 26.0)
            return p

        if state == "retro_tv":
            cy = h * 0.52 + math.sin(self.phase * 0.9) * 2.5
            p = QPainterPath()
            p.addRoundedRect(QRectF(cx - 64.0, cy - 44.0, 128.0, 92.0), 16.0, 16.0)
            return p

        if state == "prompt":
            cy = h * 0.50 + math.sin(self.phase * 1.0) * 2.5
            kx = 74.0
            p = QPainterPath()
            # Top dome
            p.moveTo(kx - 4.0, cy - 48.0)
            # Right side sweeping down into the flowing rightward tail
            p.cubicTo(kx + 24.0, cy - 48.0, kx + 32.0, cy - 22.0, kx + 42.0, cy - 6.0)
            p.cubicTo(kx + 50.0, cy + 4.0, kx + 64.0, cy + 4.0, kx + 62.0, cy + 14.0)
            # Underside of tail curving into lower-right belly lobe
            p.cubicTo(kx + 58.0, cy + 24.0, kx + 40.0, cy + 24.0, kx + 34.0, cy + 34.0)
            p.cubicTo(kx + 26.0, cy + 46.0, kx + 4.0, cy + 50.0, kx - 10.0, cy + 42.0)
            # Small dip + rounded bottom-left foot lobe
            p.cubicTo(kx - 16.0, cy + 38.0, kx - 20.0, cy + 44.0, kx - 28.0, cy + 38.0)
            p.cubicTo(kx - 36.0, cy + 30.0, kx - 36.0, cy + 14.0, kx - 36.0, cy - 4.0)
            # Left cheek sweeping back up to the dome
            p.cubicTo(kx - 36.0, cy - 32.0, kx - 24.0, cy - 48.0, kx - 4.0, cy - 48.0)
            p.closeSubpath()
            return p



        # Default: "card" (rounded glass interaction panel)
        p = QPainterPath()
        p.addRoundedRect(QRectF(cx - 88.0, h * 0.5 - 64.0, 176.0, 128.0), 22.0, 22.0)
        return p
    
    def _get_eye_params(self, state: str):
        """Returns (left_pos, right_pos, rx, ry, brow_alpha, visible) for any state."""
        w, h = self.width(), self.height()
        cx = w / 2.0

        if state == "badge":
            float_y = math.sin(self.phase * 0.85) * 3.5
            cy = h * 0.56 + float_y
            ey = cy + 6.5
            return (QPointF(cx - 11.5, ey), QPointF(cx + 11.5, ey), 4.3, 5.4, 0.0, True)

        if state == "active":
            float_y = math.sin(self.phase * 1.05) * 5.5
            cy = h * 0.47 + float_y
            look_x = self.gaze_x * 10.0
            look_y = self.gaze_y * 4.5
            tilt = self.gaze_x * 1.6
            left = QPointF(cx - 13.5 + look_x, cy - 16.5 + look_y + tilt)
            right = QPointF(cx + 13.5 + look_x, cy - 16.5 + look_y - tilt)
            return (left, right, 4.8, 6.2, 1.0, True)

        if state == "speaking":
            cy = h * 0.50
            look_x = self.gaze_x * 6.0
            left = QPointF(cx - 13.0 + look_x, cy - 4.0)
            right = QPointF(cx + 13.0 + look_x, cy - 4.0)
            return (left, right, 4.6, 5.8, 0.0, True)
        
        if state == "emo_robot":
            cy = h * 0.50 + math.sin(self.phase * 1.1) * 3.5
            look_x = self.gaze_x * 8.0
            look_y = self.gaze_y * 4.0
            left = QPointF(cx - 19.0 + look_x, cy + look_y)
            right = QPointF(cx + 19.0 + look_x, cy + look_y)
            return (left, right, 9.0, 11.0, 0.0, True)

        if state == "retro_tv":
            cy = h * 0.52 + math.sin(self.phase * 0.9) * 2.5
            scx = cx - 11.0  # Centered inside the left CRT screen
            left = QPointF(scx - 15.0 + self.gaze_x * 5.0, cy)
            right = QPointF(scx + 15.0 + self.gaze_x * 5.0, cy)
          
        if state == "prompt":
            cy = h * 0.50 + math.sin(self.phase * 1.0) * 2.5
            kx = 74.0
            look_x = self.gaze_x * 6.5
            look_y = self.gaze_y * 3.0
            left = QPointF(kx - 10.5 + look_x, cy - 10.0 + look_y)
            right = QPointF(kx + 10.5 + look_x, cy - 9.0 + look_y)
            return (left, right, 4.4, 5.6, 0.85, True)


        # "card" (no eyes, anchor to center so they fade cleanly)
        cy = h * 0.50
        return (QPointF(cx - 12.0, cy), QPointF(cx + 12.0, cy), 4.0, 5.0, 0.0, False)
    
    # --- 01: IDLE BADGE (3D Fresnel Glass + Morph-Ready) ---
    def _paint_badge(self, painter: QPainter):
        w, h = self.width(), self.height()
        float_y = math.sin(self.phase * 0.85) * 3.5
        cx = w / 2.0
        cy = h * 0.56 + float_y

        # 1. Soft ambient back-aura
        halo = QRadialGradient(QPointF(cx, cy + 4.0), 72.0)
        halo.setColorAt(0.0, QColor(42, 228, 248, 70))
        halo.setColorAt(0.55, QColor(20, 175, 205, 22))
        halo.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(halo)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(cx, cy + 4.0), 72.0, 76.0)

        # 2. Pointy teardrop silhouette with swaying, curving tail
        sway = math.sin(self.phase * 0.85) * 5.0  # Left/right curve amplitude
        tip_x = cx + sway
        tip_y = cy - 58.0 + abs(sway) * 0.32       # Slight arc dip as it bends
        bot_y = cy + 42.0

        drop = QPainterPath()
        drop.moveTo(tip_x, tip_y)
        # Right slope: curves smoothly out of the swaying pointy tip
        drop.cubicTo(
            tip_x - sway * 0.35 + 6.0, tip_y + 18.0,
            cx + 42.0, cy - 6.0,
            cx + 38.0, cy + 16.0,
        )
        # Plump spherical base
        drop.cubicTo(
            cx + 34.0, bot_y + 6.0,
            cx - 34.0, bot_y + 6.0,
            cx - 38.0, cy + 16.0,
        )
        # Left slope: curves cleanly back into the pointy tip
        drop.cubicTo(
            cx - 42.0, cy - 6.0,
            tip_x - sway * 0.35 - 6.0, tip_y + 18.0,
            tip_x, tip_y,
        )
        drop.closeSubpath()
        
        # 3. Apply reusable 3D glass shader
        self._render_glass_volume(painter, drop, drop.boundingRect())

        # 4. Clipped additive specular highlights (Screen blend for realistic glass shine)
        painter.save()
        painter.setClipPath(drop)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)

       # Soft apex volume glow tracking the swaying tip
        apex_glow = QRadialGradient(QPointF(tip_x, tip_y + 8.0), 18.0)
        apex_glow.setColorAt(0.0, QColor(135, 245, 255, 130))
        apex_glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(apex_glow)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(tip_x, tip_y + 8.0), 18.0, 18.0)

        # Upper-left tilted glossy oval
        painter.save()
        painter.translate(cx - 13.5, cy - 19.5)
        painter.rotate(31.0)
        oval_grad = QRadialGradient(QPointF(0.0, 0.0), 9.0)
        oval_grad.setColorAt(0.0, QColor(220, 254, 255, 200))
        oval_grad.setColorAt(0.55, QColor(145, 244, 255, 120))
        oval_grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(oval_grad)
        painter.drawEllipse(QPointF(0.0, 0.0), 3.6, 8.5)
        painter.restore()

        # Specular dot
        dot_grad = QRadialGradient(QPointF(cx - 22.5, cy - 5.5), 2.8)
        dot_grad.setColorAt(0.0, QColor(220, 254, 255, 210))
        dot_grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(dot_grad)
        painter.drawEllipse(QPointF(cx - 22.5, cy - 5.5), 2.8, 2.8)

        # Lower-right curved glass reflection (feathered 2-pass)
        crescent = QPainterPath()
        crescent.moveTo(cx + 25.5, cy + 12.5)
        crescent.quadTo(cx + 22.0, cy + 28.0, cx + 6.5, cy + 33.5)
        c_grad = QLinearGradient(QPointF(cx + 25.5, cy + 12.5), QPointF(cx + 6.5, cy + 33.5))
        c_grad.setColorAt(0.0, QColor(135, 242, 255, 0))
        c_grad.setColorAt(0.5, QColor(185, 252, 255, 170))
        c_grad.setColorAt(1.0, QColor(135, 242, 255, 0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for w_pen, op in ((6.5, 0.35), (3.0, 0.85)):
            painter.setOpacity(op)
            painter.setPen(QPen(c_grad, w_pen, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(crescent)

        painter.restore()

        # 5. Crisp glowing cyan eyes
        blink = 0.15 if 3.95 < self.blink_timer < 4.10 else 1.0
        eye_y = cy + 6.5
        for sign in (-1, 1):
            ex = cx + sign * 11.5
            eye_glow = QRadialGradient(QPointF(ex, eye_y), 9.5)
            eye_glow.setColorAt(0.0, QColor(95, 250, 255, 160))
            eye_glow.setColorAt(0.55, QColor(40, 235, 250, 50))
            eye_glow.setColorAt(1.0, QColor(0, 210, 255, 0))
            painter.setBrush(eye_glow)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(ex, eye_y), 9.5, 9.5)

            painter.setBrush(QColor(130, 252, 255, 255))
            painter.drawEllipse(QPointF(ex, eye_y), 4.3, 5.4 * blink)


    # --- 02: ACTIVE ASSISTANT (Matched to Reference Concept Sheet) ---
    def _paint_active(self, painter: QPainter):
        w, h = self.width(), self.height()
        float_y = math.sin(self.phase * 1.05) * 5.5
        cx = w / 2.0
        cy = h * 0.47 + float_y

        # 1. Clean ground shadow reacting to buoyancy
        height_factor = (float_y + 5.5) / 11.0
        shadow_rx = 46.0 + height_factor * 10.0
        shadow_ry = 5.5 + height_factor * 1.8
        shadow_alpha = int(75 + height_factor * 45)
        shadow = QRadialGradient(QPointF(cx, h - 14.0), shadow_rx)
        shadow.setColorAt(0.0, QColor(0, 12, 18, shadow_alpha))
        shadow.setColorAt(0.7, QColor(0, 12, 18, int(shadow_alpha * 0.45)))
        shadow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(shadow)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(cx, h - 14.0), shadow_rx, shadow_ry)

        # 2. Soft ambient turquoise back-aura
        halo = QRadialGradient(QPointF(cx, cy + 4.0), 92.0)
        halo.setColorAt(0.0, QColor(42, 228, 248, 55))
        halo.setColorAt(0.55, QColor(20, 175, 205, 18))
        halo.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(halo)
        painter.drawEllipse(QPointF(cx, cy + 4.0), 92.0, 96.0)

        # 3. Asymmetric floating liquid silhouette with two bottom-left curves
        w1 = math.sin(self.phase * 1.15) * 2.2
        w2 = math.cos(self.phase * 1.05) * 2.4

        body = QPainterPath()
        # Rounded dome top
        body.moveTo(cx - 2.0, cy - 64.0)
        # Right head & shoulder sweeping into higher right arm
        body.cubicTo(
            cx + 28.0, cy - 64.0,
            cx + 42.0, cy - 42.0,
            cx + 44.0, cy - 18.0,
        )
        body.cubicTo(
            cx + 46.0, cy - 2.0,
            cx + 60.0, cy + 12.0 + w1,
            cx + 54.0, cy + 26.0 + w1,
        )
        # Tuck under right arm sweeping smoothly down into bottom tail
        body.cubicTo(
            cx + 50.0, cy + 36.0 + w1,
            cx + 42.0, cy + 34.0,
            cx + 35.0, cy + 32.0,
        )
        body.cubicTo(
            cx + 24.0, cy + 36.0,
            cx + 24.0, cy + 56.0 - w2,
            cx + 2.0, cy + 66.0 - w2,
        )
        # Rounded bottom tail curving up-left
        body.cubicTo(
            cx - 14.0, cy + 70.0 - w2,
            cx - 20.0, cy + 62.0,
            cx - 22.0, cy + 54.0,
        )
        # Bottom-left Curve 2 (secondary tucked scallop above tail)
        body.cubicTo(
            cx - 26.0, cy + 50.0,
            cx - 34.0, cy + 50.0 + w2 * 0.6,
            cx - 35.0, cy + 40.0 + w2 * 0.6,
        )
        body.cubicTo(
            cx - 36.0, cy + 30.0,
            cx - 34.0, cy + 22.0,
            cx - 42.0, cy + 24.0,
        )
        # Bottom-left Curve 1 (prominent rounded left arm/lobe)
        body.cubicTo(
            cx - 50.0, cy + 28.0 - w1,
            cx - 56.0, cy + 36.0 - w1,
            cx - 62.0, cy + 26.0 - w1,
        )
        body.cubicTo(
            cx - 68.0, cy + 16.0 - w1,
            cx - 52.0, cy + 2.0,
            cx - 48.0, cy - 16.0,
        )
        # Left cheek sweeping cleanly back up to dome top
        body.cubicTo(
            cx - 45.0, cy - 42.0,
            cx - 30.0, cy - 64.0,
            cx - 2.0, cy - 64.0,
        )
        body.closeSubpath()

        # Draw droplets behind the body so they emerge cleanly from the edges
        self._draw_active_droplets(painter, cx, cy, self.droplet_t)

        # 4. Apply reusable 3D Fresnel glass volume shader
        self._render_glass_volume(painter, body, body.boundingRect())

        # 5. Clipped 3D glass reflections (Screen blend)
        painter.save()
        painter.setClipPath(body)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)

        # Broad translucent dome cap sheen (gives top spherical glass depth)
        dome_cap = QRadialGradient(QPointF(cx - 4.0, cy - 48.0), 34.0)
        dome_cap.setColorAt(0.0, QColor(145, 244, 255, 75))
        dome_cap.setColorAt(0.6, QColor(75, 215, 238, 28))
        dome_cap.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(dome_cap)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(cx - 4.0, cy - 48.0), 34.0, 18.0)

        # Crisp upper-left curved highlight ribbon
        top_glint = QPainterPath()
        top_glint.moveTo(cx - 31.0, cy - 42.0)
        top_glint.quadTo(cx - 22.0, cy - 54.0, cx - 10.0, cy - 56.0)
        glint_grad = QLinearGradient(QPointF(cx - 31.0, cy - 42.0), QPointF(cx - 10.0, cy - 56.0))
        glint_grad.setColorAt(0.0, QColor(140, 245, 255, 40))
        glint_grad.setColorAt(0.55, QColor(230, 254, 255, 225))
        glint_grad.setColorAt(1.0, QColor(180, 250, 255, 110))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(glint_grad, 5.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawPath(top_glint)

        # Small specular dot below-left of the ribbon
        dot_grad = QRadialGradient(QPointF(cx - 36.0, cy - 34.5), 3.0)
        dot_grad.setColorAt(0.0, QColor(225, 254, 255, 215))
        dot_grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(dot_grad)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(cx - 36.0, cy - 34.5), 3.0, 3.0)

        # Glossy curved reflection along the right slope of the lower tail
        tail_glint = QPainterPath()
        tail_glint.moveTo(cx + 26.0, cy + 28.0)
        tail_glint.quadTo(cx + 18.0, cy + 48.0 - w2 * 0.5, cx - 2.0, cy + 56.0 - w2 * 0.5)
        t_grad = QLinearGradient(QPointF(cx + 26.0, cy + 28.0), QPointF(cx - 2.0, cy + 56.0))
        t_grad.setColorAt(0.0, QColor(135, 242, 255, 0))
        t_grad.setColorAt(0.55, QColor(180, 250, 255, 130))
        t_grad.setColorAt(1.0, QColor(135, 242, 255, 0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for w_pen, op in ((8.0, 0.25), (3.4, 0.70)):
            painter.setOpacity(op)
            painter.setPen(QPen(t_grad, w_pen, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(tail_glint)

        painter.restore()

        # 6. Screen-aware glowing cyan eyes + expressive arched brows
        blink = 0.15 if 3.95 < self.blink_timer < 4.10 else 1.0
        brow_lift = math.sin(self.phase * 1.05) * 1.2

        look_x = self.gaze_x * 10.0   # Shifts eyes left/right toward screen center
        look_y = self.gaze_y * 4.5    # Subtle vertical gaze shift
        tilt = self.gaze_x * 1.6      # Subtle head-tilt matching gaze direction

        eyes = [
            (cx - 13.5 + look_x, cy - 16.5 + look_y + tilt, -1),
            (cx + 13.5 + look_x, cy - 16.5 + look_y - tilt,  1),
        ]
        for ex, ey, side in eyes:
            eye_glow = QRadialGradient(QPointF(ex, ey), 10.5)
            eye_glow.setColorAt(0.0, QColor(95, 250, 255, 165))
            eye_glow.setColorAt(0.55, QColor(40, 235, 250, 50))
            eye_glow.setColorAt(1.0, QColor(0, 210, 255, 0))
            painter.setBrush(eye_glow)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(ex, ey), 10.5, 10.5)

            painter.setBrush(QColor(125, 252, 255, 255))
            painter.drawEllipse(QPointF(ex, ey), 4.8, 6.2 * blink)

            # Expressive eyebrow tracking the gaze
            brow = QPainterPath()
            by = ey - 13.0 - brow_lift
            
            if self.gesture == "thinking" and side == 1:
                by -= 3.5   # Curious raised right brow
            elif self.gesture == "confused":
                by += -3.5 if side == -1 else 2.5  # One high, one furrowed
            
            if side == -1:
                brow.moveTo(ex - 8.5, by + 2.5)
                brow.quadTo(ex - 1.5, by - 2.2, ex + 6.5, by - 0.8)
            else:
                brow.moveTo(ex - 6.5, by - 0.8)
                brow.quadTo(ex + 1.5, by - 2.2, ex + 8.5, by + 2.5)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(110, 245, 255, 215), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(brow)

        # Very faint friendly mouth sheen tracking gaze
        mouth_x = cx + look_x * 1.1
        mouth_y = cy - 1.5 + look_y
        mouth_glow = QRadialGradient(QPointF(mouth_x, mouth_y), 7.5)
        mouth_glow.setColorAt(0.0, QColor(90, 230, 245, 55))
        mouth_glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(mouth_glow)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(mouth_x, mouth_y), 7.5, 3.5)

        # 7. Exact 6 orbiting 3D glass droplets (matching reference cluster positions)
        droplets = [
            (-50.0, -54.0, 3.2, 3.2,  0.0, 0.0),   # Top-left tiny
            (-60.0, -34.0, 6.8, 8.2, 24.0, 1.1),   # Upper-left oval
            (58.0,  -20.0, 4.4, 4.4,  0.0, 0.7),   # Mid-right small
            (-32.0,  68.0, 6.2, 6.6, 18.0, 2.2),   # Bottom-left medium
            (36.0,   58.0, 6.0, 7.6, 16.0, 2.9),   # Bottom-right medium
            (48.0,   49.0, 2.8, 2.8,  0.0, 3.6),   # Bottom-right tiny
        ]
        
        # 7. Liquid glass hands & expressive gestures
        self._draw_active_gestures(painter, cx, cy)

            
    # --- 03: VOICE INTERACTION (Liquid Waveform Bars) ---
    def _paint_speaking(self, painter: QPainter):
        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0

        bar_offsets = [-84, -67, -50, -33, -16, 0, 16, 33, 50, 67, 84]
        base_heights = [26, 78, 118, 152, 116, 175, 116, 152, 118, 78, 26]

        for idx, (dx, bh) in enumerate(zip(bar_offsets, base_heights)):
            harmonic = math.sin(self.phase * 2.4 + idx * 0.75) * 0.5 + 0.5
            dynamic_h = bh * (0.45 + 0.75 * self.audio_level * harmonic)
            dynamic_h = max(22.0, dynamic_h)
            bar_w = 10.5

            rect = QRectF(cx + dx - bar_w / 2.0, cy - dynamic_h / 2.0, bar_w, dynamic_h)
            grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            grad.setColorAt(0.0, QColor(115, 242, 255, 225))
            grad.setColorAt(0.5, QColor(24, 88, 108, 230))
            grad.setColorAt(1.0, QColor(115, 242, 255, 225))

            painter.setBrush(grad)
            painter.setPen(QPen(QColor(125, 245, 255, 195), 1.3))
            painter.drawRoundedRect(rect, bar_w / 2.0, bar_w / 2.0)

        core_glow = QRadialGradient(QPointF(cx, cy), 44)
        core_glow.setColorAt(0.0, QColor(12, 32, 42, 235))
        core_glow.setColorAt(0.75, QColor(14, 42, 54, 180))
        core_glow.setColorAt(1.0, QColor(14, 42, 54, 0))
        painter.setBrush(core_glow)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(cx, cy), 44, 34)

        self._draw_face(painter, cx, cy, scale=1.1, show_brows=True)

    # --- 04: EXPANDED CARD (Chamfered Translucent HUD) ---
    def _paint_card(self, painter: QPainter):
        w, h = self.width(), self.height()
        pad = 14.0
        cut = 24.0
        x0, y0 = pad, pad
        x1, y1 = w - pad, h - pad

        card = QPainterPath()
        card.moveTo(x0 + 14, y0)
        card.lineTo(x1 - 14, y0)
        card.quadTo(x1, y0, x1, y0 + 14)
        card.lineTo(x1, y1 - cut)
        card.lineTo(x1 - cut, y1)
        card.lineTo(x0 + 14, y1)
        card.quadTo(x0, y1, x0, y1 - 14)
        card.lineTo(x0, y0 + 14)
        card.quadTo(x0, y0, x0 + 14, y0)
        card.closeSubpath()

        bg = QLinearGradient(QPointF(x0, y0), QPointF(x1, y1))
        bg.setColorAt(0.0, QColor(24, 68, 82, 220))
        bg.setColorAt(0.6, QColor(15, 38, 48, 232))
        bg.setColorAt(1.0, QColor(34, 128, 152, 215))

        painter.setBrush(bg)
        painter.setPen(QPen(QColor(115, 240, 255, 210), 1.8))
        painter.drawPath(card)

        box = QRectF(x0 + 18, y0 + 18, 66, 66)
        painter.setBrush(QColor(12, 34, 44, 210))
        painter.setPen(QPen(QColor(105, 235, 250, 180), 1.4))
        painter.drawRoundedRect(box, 12, 12)

        orb_c = box.center()
        painter.setBrush(self._glass_gradient(box.topLeft(), box.bottomRight()))
        painter.drawEllipse(orb_c, 22, 22)
        self._draw_face(painter, orb_c.x(), orb_c.y(), scale=0.62, show_brows=False)

        painter.setPen(QColor(145, 248, 255, 240))
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        painter.drawText(QRectF(x0 + 96, y0 + 22, w - 130, 22), Qt.AlignmentFlag.AlignLeft, self.card_title)

        painter.setBrush(QColor(80, 225, 245, 130))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(QRectF(x0 + 96, y0 + 48, 140, 6), 3, 3)
        painter.drawRoundedRect(QRectF(x0 + 96, y0 + 60, 95, 6), 3, 3)

        painter.setFont(QFont("Segoe UI", 9))
        for i, line in enumerate(self.card_lines):
            row_y = y0 + 115 + i * 74
            node_c = QPointF(x0 + 26, row_y + 8)

            if i < len(self.card_lines) - 1:
                painter.setPen(QPen(QColor(95, 225, 245, 110), 1.4, Qt.PenStyle.DotLine))
                painter.drawLine(QPointF(node_c.x(), node_c.y() + 10), QPointF(node_c.x(), row_y + 72))

            painter.setPen(QPen(QColor(115, 242, 255, 210), 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(node_c, 6, 6)
            painter.setBrush(QColor(135, 250, 255, 240))
            painter.drawEllipse(node_c, 2.5, 2.5)

            painter.setPen(QColor(215, 248, 255, 235))
            painter.drawText(
                QRectF(x0 + 44, row_y - 2, w - 76, 48),
                Qt.TextFlag.TextWordWrap,
                line,
            )

    # --- FUN FORM: EMO ROBOT ---
    def _paint_emo_robot(self, painter: QPainter):
        body = self._get_silhouette("emo_robot")
        rect = body.boundingRect()
        cx, cy = rect.center().x(), rect.center().y()

        # Headphones / side pods
        painter.setBrush(QColor(18, 52, 66, 230))
        painter.setPen(QPen(QColor(115, 245, 255, 190), 1.5))
        painter.drawRoundedRect(QRectF(rect.left() - 10.0, cy - 22.0, 12.0, 44.0), 6.0, 6.0)
        painter.drawRoundedRect(QRectF(rect.right() - 2.0, cy - 22.0, 12.0, 44.0), 6.0, 6.0)

        # Shared 3D Fresnel glass body
        self._render_glass_volume(painter, body, rect)

        # Dark glossy face visor
        visor = QRectF(cx - 44.0, cy - 34.0, 88.0, 68.0)
        painter.setBrush(QColor(6, 16, 22, 235))
        painter.setPen(QPen(QColor(80, 225, 245, 110), 1.2))
        painter.drawRoundedRect(visor, 18.0, 18.0)

        # Expressive EMO digital eyes (reacts to screen gaze + blink)
        blink = 0.12 if 3.95 < self.blink_timer < 4.10 else 1.0
        look_x = self.gaze_x * 8.0
        look_y = self.gaze_y * 4.0
        for sign in (-1, 1):
            ex = cx + sign * 19.0 + look_x
            ey = cy + look_y
            painter.setBrush(QColor(90, 248, 255, 255))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(QRectF(ex - 11.0, ey - 13.0 * blink, 22.0, 26.0 * blink), 7.0, 7.0)

    # --- FUN FORM: OLD CRT TV ---
    def _paint_retro_tv(self, painter: QPainter):
        body = self._get_silhouette("retro_tv")
        rect = body.boundingRect()
        cx, cy = rect.center().x(), rect.center().y()

        # Rabbit-ear antennas on top
        painter.setPen(QPen(QColor(125, 245, 255, 200), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(cx - 8.0, rect.top()), QPointF(cx - 32.0, rect.top() - 26.0))
        painter.drawLine(QPointF(cx + 8.0, rect.top()), QPointF(cx + 32.0, rect.top() - 26.0))
        painter.setBrush(QColor(150, 252, 255, 240))
        painter.drawEllipse(QPointF(cx - 32.0, rect.top() - 26.0), 3.2, 3.2)
        painter.drawEllipse(QPointF(cx + 32.0, rect.top() - 26.0), 3.2, 3.2)

        # Shared 3D Fresnel glass casing
        self._render_glass_volume(painter, body, rect)

        # Inner curved CRT screen + right-side dials
        screen_rect = QRectF(rect.left() + 12.0, rect.top() + 12.0, 82.0, 68.0)
        painter.setBrush(QColor(8, 26, 34, 240))
        painter.setPen(QPen(QColor(95, 235, 250, 140), 1.4))
        painter.drawRoundedRect(screen_rect, 12.0, 12.0)

        # Subtle animated CRT scanlines
        painter.setPen(QPen(QColor(110, 245, 255, 28), 1.0))
        offset = int(self.phase * 12.0) % 6
        y = screen_rect.top() + 4.0 + offset
        while y < screen_rect.bottom() - 4.0:
            painter.drawLine(QPointF(screen_rect.left() + 4.0, y), QPointF(screen_rect.right() - 4.0, y))
            y += 6.0

        # Retro glowing eyes inside the CRT screen
        scx, scy = screen_rect.center().x(), screen_rect.center().y()
        painter.setBrush(QColor(135, 252, 255, 245))
        painter.setPen(Qt.PenStyle.NoPen)
        for sign in (-1, 1):
            painter.drawEllipse(QPointF(scx + sign * 15.0 + self.gaze_x * 5.0, scy), 4.5, 5.5)

        # Two retro tuning dials on the right panel
        dial_x = rect.right() - 16.0
        painter.setBrush(QColor(22, 68, 82, 230))
        painter.setPen(QPen(QColor(130, 248, 255, 190), 1.2))
        painter.drawEllipse(QPointF(dial_x, cy - 14.0), 6.0, 6.0)
        painter.drawEllipse(QPointF(dial_x, cy + 8.0), 6.0, 6.0)


    @staticmethod
    def _draw_star_flare(painter: QPainter, x: float, y: float, size: float, alpha: int):
        """Draws a crisp 4-point starlight flare."""
        p = QPainterPath()
        p.moveTo(x, y - size)
        p.quadTo(x, y, x + size, y)
        p.quadTo(x, y, x, y + size)
        p.quadTo(x, y, x - size, y)
        p.quadTo(x, y, x, y - size)
        p.closeSubpath()
        painter.setBrush(QColor(225, 254, 255, alpha))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(p)

    def _paint_prompt(self, painter: QPainter):
        w, h = self.width(), self.height()
        cy = h * 0.50
        bar_rect = QRectF(112.0, cy - 30.0, w - 134.0, 60.0)

        # 1. Layered glowing nebula mist bridging Keta into the prompt bar
        painter.setPen(Qt.PenStyle.NoPen)
        nebula_puffs = [
            (72.0,  cy - 2.0,  78.0, QColor(55, 232, 250, 75)),
            (132.0, cy - 16.0, 64.0, QColor(90, 240, 235, 58)),
            (178.0, cy + 12.0, 72.0, QColor(45, 215, 245, 42)),
            (230.0, cy - 6.0,  58.0, QColor(65, 228, 248, 26)),
        ]
        for nx, ny, nr, col in nebula_puffs:
            puff = QRadialGradient(QPointF(nx, ny), nr)
            puff.setColorAt(0.0, col)
            puff.setColorAt(0.40, QColor(col.red(), col.green(), col.blue(), int(col.alpha() * 0.45)))
            puff.setColorAt(0.75, QColor(col.red(), col.green(), col.blue(), int(col.alpha() * 0.08)))
            puff.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.setBrush(puff)
            painter.drawEllipse(QPointF(nx, ny), nr, nr * 0.72)


        # 2. Translucent dark glass capsule fill (dissolves cleanly on the left)
        fill_grad = QLinearGradient(bar_rect.left(), cy, bar_rect.right(), cy)
        fill_grad.setColorAt(0.0, QColor(14, 42, 52, 0))
        fill_grad.setColorAt(0.18, QColor(12, 34, 44, 155))
        fill_grad.setColorAt(1.0, QColor(8, 20, 28, 220))
        painter.setBrush(fill_grad)
        painter.drawRoundedRect(bar_rect, 30.0, 30.0)

        # 3. Open-left neon cyan border + soft outer bloom (fades to 0% on left)
        for stroke_w, max_alpha in ((9.0, 22), (5.0, 48), (2.2, 245)):
            border_grad = QLinearGradient(bar_rect.left(), cy, bar_rect.right(), cy)
            border_grad.setColorAt(0.0, QColor(75, 242, 255, 0))
            border_grad.setColorAt(0.16, QColor(75, 242, 255, 0))
            border_grad.setColorAt(0.32, QColor(85, 245, 255, int(max_alpha * 0.85)))
            border_grad.setColorAt(1.0, QColor(120, 250, 255, max_alpha))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QBrush(border_grad), stroke_w))
            painter.drawRoundedRect(bar_rect, 30.0, 30.0)

        # 4. Fine stardust & 4-point star flares
        for sx, sy, sr, phase_off, is_flare in self._sparkles:
            twinkle = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(self.phase * 2.2 + phase_off))
            px = sx + math.sin(self.phase * 0.5 + phase_off) * 3.0
            py = cy + sy
            alpha = int(215 * twinkle)
            if is_flare:
                self._draw_star_flare(painter, px, py, sr * 4.2, alpha)
            else:
                painter.setBrush(QColor(185, 252, 255, int(alpha * 0.75)))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(QPointF(px, py), sr, sr)

        # 5. Mic icon, divider, and Send arrow on the right
        mic_x = bar_rect.right() - 72.0
        send_x = bar_rect.right() - 32.0
        self._mic_rect = QRectF(mic_x - 16.0, cy - 18.0, 32.0, 36.0)
        self._send_rect = QRectF(send_x - 16.0, cy - 18.0, 32.0, 36.0)

        painter.setBrush(QColor(110, 248, 255, 235))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(QRectF(mic_x - 4.0, cy - 11.0, 8.0, 14.0), 4.0, 4.0)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(110, 248, 255, 220), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(QRectF(mic_x - 7.5, cy - 8.0, 15.0, 14.0), 180 * 16, 180 * 16)
        painter.drawLine(QPointF(mic_x, cy + 6.0), QPointF(mic_x, cy + 10.5))

        painter.setPen(QPen(QColor(95, 235, 250, 70), 1.2))
        painter.drawLine(QPointF(bar_rect.right() - 52.0, cy - 12.0), QPointF(bar_rect.right() - 52.0, cy + 12.0))

        arrow = QPainterPath()
        arrow.moveTo(send_x - 8.0, cy - 8.0)
        arrow.lineTo(send_x + 10.0, cy)
        arrow.lineTo(send_x - 8.0, cy + 8.0)
        arrow.lineTo(send_x - 4.0, cy)
        arrow.closeSubpath()
        painter.setBrush(QColor(115, 248, 255, 235))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(arrow)

        # 6. Translucent hollow-core glass ghost (matches concept shading)
        body = self._get_silhouette("prompt")
        rect = body.boundingRect()

        # Soft outer cyan aura behind Keta
        painter.save()
        for w_glow, a_glow in ((14.0, 14), (8.0, 26), (3.5, 45)):
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(70, 240, 255, a_glow), w_glow, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPath(body)
        painter.restore()

        # Deep translucent teal core (brighter near dome & tail, darker behind face)
        core_grad = QRadialGradient(QPointF(rect.left() + 30.0, rect.top() + 36.0), rect.width() * 0.85)
        core_grad.setColorAt(0.0, QColor(24, 96, 118, 175))
        core_grad.setColorAt(0.48, QColor(14, 62, 82, 195))
        core_grad.setColorAt(0.82, QColor(36, 155, 182, 205))
        core_grad.setColorAt(1.0, QColor(95, 238, 255, 225))
        painter.setBrush(core_grad)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(body)

        # Clipped inner Fresnel rim glow (replaces the flat vector outline)
        painter.save()
        painter.setClipPath(body)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for rim_w, rim_a in ((14.0, 28), (8.0, 52), (3.6, 105), (1.4, 185)):
            painter.setPen(QPen(QColor(115, 248, 255, rim_a), rim_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPath(body)

        # Soft tapered glossy highlight on top-left dome
        gloss_grad = QLinearGradient(rect.left() + 10.0, rect.top() + 26.0, rect.left() + 34.0, rect.top() + 6.0)
        gloss_grad.setColorAt(0.0, QColor(220, 254, 255, 40))
        gloss_grad.setColorAt(0.5, QColor(240, 255, 255, 210))
        gloss_grad.setColorAt(1.0, QColor(220, 254, 255, 0))
        gloss = QPainterPath()
        gloss.moveTo(rect.left() + 11.0, rect.top() + 24.0)
        gloss.quadTo(rect.left() + 16.0, rect.top() + 8.0, rect.left() + 33.0, rect.top() + 7.0)
        painter.setPen(QPen(QBrush(gloss_grad), 4.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawPath(gloss)
        painter.restore()

        # 7. Glowing cyan eyes (with soft halo), eyebrows, and live speaking mouth
        l_eye, r_eye, rx, ry, _, _ = self._get_eye_params("prompt")
        blink = 0.15 if 3.95 < self.blink_timer < 4.10 else 1.0
        for pos, side, scale in ((l_eye, -1, 0.90), (r_eye, 1, 1.05)):
            halo = QRadialGradient(pos, 10.0)
            halo.setColorAt(0.0, QColor(115, 252, 255, 145))
            halo.setColorAt(0.6, QColor(55, 235, 252, 40))
            halo.setColorAt(1.0, QColor(0, 210, 255, 0))
            painter.setBrush(halo)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(pos, 10.0, 10.0)

            painter.setBrush(QColor(150, 254, 255, 255))
            painter.drawEllipse(pos, rx * scale, ry * scale * blink)

            brow = QPainterPath()
            by = pos.y() - 10.5
            brow.moveTo(pos.x() - 5.0, by + (1.2 if side == -1 else -0.4))
            brow.quadTo(pos.x(), by - 1.8, pos.x() + 5.0, by + (-0.4 if side == -1 else 1.2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(175, 254, 255, 195), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(brow)

        mx = (l_eye.x() + r_eye.x()) * 0.5
        my = (l_eye.y() + r_eye.y()) * 0.5 + 11.5
        painter.setBrush(QColor(105, 238, 252, 160))
        painter.setPen(Qt.PenStyle.NoPen)
        mouth_w = 4.6 + self.audio_level * 1.4
        mouth_h = 2.5 + self.audio_level * 4.8
        painter.drawEllipse(QPointF(mx, my), mouth_w, mouth_h)
        
    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            if self.active_anim == "spin_360":
                eased_a = self._ease_in_out_cubic(self.anim_t)
                angle = eased_a * 2.0 * math.pi
                scale_x = math.cos(angle)
                # Keep a tiny minimum width at 90°/270° so it looks like thick 3D glass
                if abs(scale_x) < 0.06:
                    scale_x = 0.06 if scale_x >= 0 else -0.06
                hop_y = -math.sin(eased_a * math.pi) * 14.0

                cx, cy = self.width() / 2.0, self.height() / 2.0
                painter.translate(cx, cy + hop_y)
                painter.scale(scale_x, 1.0)
                painter.translate(-cx, -cy)

            painter.setRenderHint(QPainter.RenderHint.Antialiasing)

            if self.morph_t >= 1.0:
                # Settled: render full stage normally
                if self.state == "badge":
                    self._paint_badge(painter)
                elif self.state == "active":
                    self._paint_active(painter)
                elif self.state == "speaking":
                    self._paint_speaking(painter)
                elif self.state == "card":
                    self._paint_card(painter)
                elif self.state == "emo_robot":
                    self._paint_emo_robot(painter)
                elif self.state == "retro_tv":
                    self._paint_retro_tv(painter)
                elif self.state == "prompt":
                    self._paint_prompt(painter)

                self._draw_copy_sticker(painter)
                return

            # Morphing: liquid 3D glass transition between ANY two states
            eased = self._ease_in_out_cubic(self.morph_t)
            path_a = self._get_silhouette(self.prev_state)
            path_b = self._get_silhouette(self.state)
            morphed = self._morph_paths(path_a, path_b, eased, count=96)

            # 1. Soft ambient aura centered on the morphed body
            center = morphed.boundingRect().center()
            halo = QRadialGradient(center, 92.0)
            halo.setColorAt(0.0, QColor(42, 228, 248, 62))
            halo.setColorAt(0.55, QColor(20, 175, 205, 20))
            halo.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.setBrush(halo)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(center, 92.0, 92.0)

            # Droplets smoothly emerge or absorb during morphs
            if self.droplet_t > 0.001:
                self._draw_active_droplets(painter, center.x(), center.y(), self.droplet_t)

            # 2. Render shared 3D Fresnel glass volume on the morphing shape
            self._render_glass_volume(painter, morphed, morphed.boundingRect())

            # 3. Smoothly interpolate eye positions, sizes, gaze, and eyebrows
            l_a, r_a, rx_a, ry_a, brow_a, vis_a = self._get_eye_params(self.prev_state)
            l_b, r_b, rx_b, ry_b, brow_b, vis_b = self._get_eye_params(self.state)

            if vis_a or vis_b:
                eye_alpha = (1.0 if vis_a else 0.0) * (1.0 - eased) + (1.0 if vis_b else 0.0) * eased
                brow_alpha = brow_a + (brow_b - brow_a) * eased
                rx = rx_a + (rx_b - rx_a) * eased
                ry = (ry_a + (ry_b - ry_a) * eased) * (0.15 if 3.95 < self.blink_timer < 4.10 else 1.0)

                left_pos = QPointF(l_a.x() + (l_b.x() - l_a.x()) * eased, l_a.y() + (l_b.y() - l_a.y()) * eased)
                right_pos = QPointF(r_a.x() + (r_b.x() - r_a.x()) * eased, r_a.y() + (r_b.y() - r_a.y()) * eased)
                brow_lift = math.sin(self.phase * 1.05) * 1.2

                painter.save()
                for pos, side in ((left_pos, -1), (right_pos, 1)):
                    painter.setOpacity(eye_alpha)
                    eye_glow = QRadialGradient(pos, 10.0)
                    eye_glow.setColorAt(0.0, QColor(95, 250, 255, 162))
                    eye_glow.setColorAt(0.55, QColor(40, 235, 250, 50))
                    eye_glow.setColorAt(1.0, QColor(0, 210, 255, 0))
                    painter.setBrush(eye_glow)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.drawEllipse(pos, 10.0, 10.0)

                    painter.setBrush(QColor(130, 252, 255, 255))
                    painter.drawEllipse(pos, rx, ry)

                    # Smoothly fade eyebrows in/out during transition
                    if brow_alpha > 0.01:
                        painter.setOpacity(brow_alpha)
                        brow = QPainterPath()
                        by = pos.y() - 13.0 - brow_lift
                        if side == -1:
                            brow.moveTo(pos.x() - 8.5, by + 2.5)
                            brow.quadTo(pos.x() - 1.5, by - 2.2, pos.x() + 6.5, by - 0.8)
                        else:
                            brow.moveTo(pos.x() - 6.5, by - 0.8)
                            brow.quadTo(pos.x() + 1.5, by - 2.2, pos.x() + 8.5, by + 2.5)
                        painter.setBrush(Qt.BrushStyle.NoBrush)
                        painter.setPen(QPen(QColor(110, 245, 255, 215), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                        painter.drawPath(brow)

                painter.restore()

            self._draw_copy_sticker(painter)

        except Exception:
            traceback.print_exc()
        finally:
            if painter.isActive():
                painter.end()



    #For eyes movement
    def set_engaged(self, engaged: bool):
        self.is_engaged = engaged
        if engaged:
            self.gaze_mode = "forward"   # Make eye contact when a conversation starts
            self.gaze_timer = random.uniform(2.5, 4.5)    
            
    def _submit_prompt(self):
        text = self.prompt_input.text().strip()
        if not text:
            return
        self.prompt_submitted.emit(text)
        print(f"[Keta Prompt] {text}")
        self.prompt_input.clear()
        self.prompt_input.setPlaceholderText("Thinking...")
        self.prompt_input.setFocus()

            
    def _update_gaze(self, dt: float):
        w_center = self.frameGeometry().center()
        cursor_pos = QCursor.pos()
        cursor_moved = (cursor_pos - self._last_cursor_pos).manhattanLength() > 14
        self._last_cursor_pos = cursor_pos

        if self._cursor_cooldown > 0.0:
            self._cursor_cooldown -= dt

        # 1. Global Windows left-button check (0x01 = VK_LBUTTON)
        lmb_down = bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)
        dragging_keta = self._drag_offset is not None

        if lmb_down and not self._lmb_was_down:
            # Mouse button just pressed: record start only if outside Keta
            if not self.frameGeometry().contains(cursor_pos):
                self._sel_start_pos = cursor_pos
                self._is_selecting = False

        elif lmb_down and self._sel_start_pos is not None and not dragging_keta:
            # Dragging across text/items -> lock gaze onto the live selection
            if (cursor_pos - self._sel_start_pos).manhattanLength() > 18:
                self._is_selecting = True
                self.gaze_mode = "selection"
                self._selection_focus_pos = cursor_pos
                self.gaze_timer = 2.4  # Keep looking briefly after release

        elif not lmb_down and self._lmb_was_down:
            # Mouse released: if a selection happened, linger on the midpoint & fire hook
            if self._is_selecting and self._sel_start_pos is not None:
                mid_x = (self._sel_start_pos.x() + cursor_pos.x()) // 2
                mid_y = (self._sel_start_pos.y() + cursor_pos.y()) // 2
                self._selection_focus_pos = QPointF(mid_x, mid_y)
                self.gaze_mode = "selection"
                self.gaze_timer = random.uniform(2.0, 3.2)
                self._on_selection_finished(self._sel_start_pos, cursor_pos)
            self._sel_start_pos = None
            self._is_selecting = False

        self._lmb_was_down = lmb_down

        # 2. Selectively notice mouse movement when engaged (if not actively selecting)
        if (
            self.is_engaged
            and cursor_moved
            and self.gaze_mode not in ("cursor", "selection")
            and self._cursor_cooldown <= 0.0
        ):
            if random.random() < 0.45:
                self.gaze_mode = "cursor"
                self.gaze_timer = random.uniform(2.0, 3.8)
            else:
                self._cursor_cooldown = 1.5

        # 3. Natural timer-based mode transitions (paused while actively dragging)
        if not self._is_selecting:
            self.gaze_timer -= dt
            if self.gaze_timer <= 0.0:
                if self.gaze_mode in ("cursor", "selection"):
                    self.gaze_mode = "forward"
                    self.gaze_timer = random.uniform(2.8, 5.0)
                    self._cursor_cooldown = random.uniform(2.0, 4.5)
                elif self.is_engaged:
                    self.gaze_mode = random.choices(
                        ["forward", "ambient", "screen"], weights=[0.65, 0.20, 0.15]
                    )[0]
                    self.gaze_timer = random.uniform(2.4, 4.8)
                else:
                    self.gaze_mode = random.choices(
                        ["forward", "ambient", "screen"], weights=[0.45, 0.35, 0.20]
                    )[0]
                    self.gaze_timer = random.uniform(2.5, 5.5)

                if self.gaze_mode == "ambient":
                    self.ambient_target = self._pick_position_aware_glance()

        # 4. Compute target gaze vector
        target_gx, target_gy = 0.0, 0.0

        if self.gaze_mode == "forward":
            target_gx = math.sin(self.phase * 0.45) * 0.06
            target_gy = math.cos(self.phase * 0.35) * 0.04

        elif self.gaze_mode == "screen":
            screen = self.screen()
            if screen is not None:
                s_rect = screen.availableGeometry()
                dx = (s_rect.center().x() - w_center.x()) / max(1.0, s_rect.width() * 0.45)
                dy = (s_rect.center().y() - w_center.y()) / max(1.0, s_rect.height() * 0.45)
                target_gx = max(-1.0, min(1.0, dx))
                target_gy = max(-1.0, min(1.0, dy))

        elif self.gaze_mode == "cursor":
            dx = (cursor_pos.x() - w_center.x()) / 260.0
            dy = (cursor_pos.y() - w_center.y()) / 220.0
            target_gx = max(-1.0, min(1.0, dx))
            target_gy = max(-1.0, min(1.0, dy))

        elif self.gaze_mode == "selection" and self._selection_focus_pos is not None:
            dx = (self._selection_focus_pos.x() - w_center.x()) / 240.0
            dy = (self._selection_focus_pos.y() - w_center.y()) / 200.0
            target_gx = max(-1.0, min(1.0, dx))
            target_gy = max(-1.0, min(1.0, dy))

        elif self.gaze_mode == "ambient":
            target_gx, target_gy = self.ambient_target

        # Snappier tracking when watching a selection or cursor, smooth glide otherwise
        smooth = 0.22 if self.gaze_mode in ("selection", "cursor") else 0.08
        self.gaze_x += (target_gx - self.gaze_x) * smooth
        self.gaze_y += (target_gy - self.gaze_y) * smooth

    def _pick_position_aware_glance(self) -> tuple[float, float]:
        """Picks a natural up/down/left/right glance biased away from screen edges."""
        screen = self.screen()
        if screen is None:
            return (random.uniform(-0.7, 0.7), random.uniform(-0.6, 0.6))

        s_rect = screen.availableGeometry()
        w_center = self.frameGeometry().center()

        # Normalized position on monitor: 0.0 (left/top) -> 1.0 (right/bottom)
        nx = (w_center.x() - s_rect.left()) / max(1.0, float(s_rect.width()))
        ny = (w_center.y() - s_rect.top()) / max(1.0, float(s_rect.height()))

        # Horizontal bias: avoid staring into the nearest side bezel
        if nx > 0.65:
            gx = random.uniform(-0.85, 0.15)     # Parked right -> mostly look left
        elif nx < 0.35:
            gx = random.uniform(-0.15, 0.85)     # Parked left -> mostly look right
        else:
            gx = random.uniform(-0.75, 0.75)

        # Vertical bias: avoid staring into top edge or taskbar
        if ny < 0.35:
            gy = random.uniform(0.10, 0.85)      # Parked high -> mostly look down
        elif ny > 0.65:
            gy = random.uniform(-0.85, -0.10)    # Parked low -> mostly look up
        else:
            gy = random.uniform(-0.70, 0.70)

        return (gx, gy)

    def _is_safe_to_auto_copy(self) -> bool:
        """Prevents sending Ctrl+C to terminals, the desktop, Keta itself, or while modifiers are held."""
        if not self.auto_copy_enabled or self.isActiveWindow():
            return False

        user32 = ctypes.windll.user32

        # Skip if Ctrl (0x11) or Alt (0x12) is currently pressed
        if (user32.GetAsyncKeyState(0x11) & 0x8000) or (user32.GetAsyncKeyState(0x12) & 0x8000):
            return False

        hwnd = user32.GetForegroundWindow()
        if not hwnd or hwnd == int(self.winId()):
            return False

        cls_buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls_buf, 256)
        if cls_buf.value in self._skip_copy_classes:
            return False

        return True

    def _send_ctrl_c(self):
        """Injects a clean Ctrl+C keypress into the active Windows app."""
        user32 = ctypes.windll.user32
        VK_CONTROL = 0x11
        VK_C = 0x43
        KEYEVENTF_KEYUP = 0x0002

        user32.keybd_event(VK_CONTROL, 0, 0, 0)
        user32.keybd_event(VK_C, 0, 0, 0)
        user32.keybd_event(VK_C, 0, KEYEVENTF_KEYUP, 0)
        user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)

    def _on_selection_finished(self, start_pos, end_pos):
        """Auto-copies highlighted text to the Windows clipboard right after drag-release."""
        if not self._is_safe_to_auto_copy():
            return

        user32 = ctypes.windll.user32
        seq_before = user32.GetClipboardSequenceNumber()

        def _trigger_copy():
            if not self._is_safe_to_auto_copy():
                return
            self._send_ctrl_c()
            QTimer.singleShot(80, lambda: _read_result(seq_before))

        def _read_result(prev_seq: int):
            if user32.GetClipboardSequenceNumber() == prev_seq:
                return  # Nothing was actually selectable (e.g., dragged a window or image)
            text = QApplication.clipboard().text().strip()
            if not text:
                return
            self.last_copied_text = text
            self._copy_sticker_timer = self._copy_sticker_duration

            self.selection_copied.emit(text)
            preview = text.replace("\n", " ")[:80]
            print(f"[Keta Auto-Copy] {preview}{'...' if len(text) > 80 else ''}")

        # Brief 60 ms delay lets the target app finalize its selection after mouse-up
        QTimer.singleShot(60, _trigger_copy)


    def trigger_gesture(self, name: str, duration: float = 3.2, manual: bool = True):
        if self.state != "active":
            return
        self.gesture = name
        self.gesture_t = 0.0
        self.gesture_duration = duration
        self._gesture_is_manual = manual

        def _submit_prompt(self):
            text = self.prompt_input.text().strip()
            if not text:
                return
            self.prompt_submitted.emit(text)
            print(f"[Keta Prompt] {text}")
            self.prompt_input.clear()
            self.prompt_input.setPlaceholderText("Thinking...")
            self.prompt_input.setFocus()


    def mousePressEvent(self, event):
        
        if self.state == "prompt" and event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            if self._send_rect.contains(pos):
                self._submit_prompt()
                return
            if self._mic_rect.contains(pos):
                self.mic_toggled.emit()
                print("[Keta] Mic clicked")
                return

        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        

    def mouseMoveEvent(self, event):
        if (event.buttons() & Qt.MouseButton.LeftButton) and self._drag_offset is not None:
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = None
    
    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.trigger_animation("spin_360")

    def keyPressEvent(self, event):
        key = event.key()

        if key == Qt.Key.Key_Escape and self.state == "prompt":
            self.set_state("active")
            return

        # Ignore form hotkeys while typing inside the prompt bar
        if self.state == "prompt":
            super().keyPressEvent(event)
            return

        key_map = {
            Qt.Key.Key_1: lambda: self.set_state("badge"),
            Qt.Key.Key_2: lambda: self.set_state("active"),
            Qt.Key.Key_3: lambda: self.set_state("speaking"),
            Qt.Key.Key_4: lambda: self.set_state("card"),
            Qt.Key.Key_5: lambda: self.set_state("emo_robot"),
            Qt.Key.Key_6: lambda: self.set_state("retro_tv"),
            Qt.Key.Key_7: lambda: self.set_state("prompt"),
            Qt.Key.Key_Space: lambda: self.trigger_animation("spin_360"),
        }

        action = key_map.get(key)
        if action:
            action()
            event.accept()
        else:
            super().keyPressEvent(event)



if __name__ == "__main__":
    app = QApplication(sys.argv)
    keta = KetaAvatar()
    keta.show()
    sys.exit(app.exec())
