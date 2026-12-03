"""Cat animation playback and desktop mouse interactions."""
from itertools import cycle
import time
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QPainter
from PySide6.QtWidgets import QApplication, QWidget
from .cat_animation import animations, draw_cat, draw_idle_return, idle_returns, warm_action
from .gaze import gaze_direction, smooth_gaze

ART_WIDTH, ART_HEIGHT = 280, 300
ACTION_LABELS = {
    "idle": "待机", "pet": "摸摸头", "poke": "戳肚子", "tail": "碰尾巴",
    "care": "关心", "remind": "提醒", "encourage": "鼓励", "rest": "蜷睡",
    "walk": "走两步", "stretch": "伸懒腰", "groom": "舔爪洗脸",
}
AMBIENT_INTERVAL = 60.


class PetCanvas(QWidget):
    touched=Signal(str)
    double_clicked=Signal()
    dragged=Signal(QPointF)
    drag_finished=Signal()
    scale_requested=Signal(int)

    def __init__(self,parent=None):
        super().__init__(parent)
        self.setObjectName('catCanvas')
        self.setAccessibleName('猫咪桌宠，点击头部、肚子或尾巴，拖动移动，滚轮缩放')
        self.mood='idle';self.base_mood='idle';self.hovering=False
        self._mood_started=time.monotonic();self._action_until=0.
        self._idle_return=None
        self._last_frame=self._mood_started;self.gaze=(0.,0.)
        self._ambient_at=self._mood_started+AMBIENT_INTERVAL
        self._ambient_moves=cycle(('stretch','groom'))
        self.ambient_enabled=True
        self._origin=None;self._moved=False;self._double_release=False;self._touch_region='body'
        self.drag_enabled=True
        self._click_timer=QTimer(self);self._click_timer.setSingleShot(True)
        self._click_timer.timeout.connect(lambda:self.touched.emit(self._touch_region))
        self.setMouseTracking(True);self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._animation=QTimer(self)
        self._animation.setTimerType(Qt.TimerType.PreciseTimer)
        self._animation.timeout.connect(self.advance);self._animation.start(33)

    def set_action(self, mood, milliseconds=None):
        if mood not in ACTION_LABELS:
            raise ValueError(f'Unknown action {mood}')
        animation = animations()[mood]
        duration = animation.milliseconds if milliseconds is None else milliseconds
        if duration and not animation.loop:
            duration = min(duration, animation.milliseconds)
        warm_action(mood)
        now = time.monotonic()
        self._idle_return = None
        self.mood = mood
        self._mood_started = now
        self._action_until = now + duration / 1000 if duration else float('inf')
        self._ambient_at = now + AMBIENT_INTERVAL
        self.update()
        return duration

    def clear_action(self):
        self._action_until = 0.
        if self.mood != self.base_mood:
            now = time.monotonic()
            old = animations()[self.mood]
            elapsed = now - self._mood_started
            transition = idle_returns().get(self.mood) if self.base_mood == 'idle' and self.isVisible() else None
            self._idle_return = None
            self._mood_started = now
            if transition and elapsed >= (old.frames - 1) / old.fps:
                self._idle_return = (transition, now)
                idle_offset = transition.idle_frame / animations()['idle'].fps
                self._mood_started += transition.duration - idle_offset
            self.mood = self.base_mood
            self.update()

    def set_base_mood(self, mood):
        self.base_mood = mood
        if not self._action_until:
            self.clear_action()

    def advance(self):
        now=time.monotonic()
        if self._action_until and now >= self._action_until:
            self.clear_action()
        if self._idle_return:
            transition, started = self._idle_return
            if now - started >= transition.duration:
                self._idle_return = None
        if (self.ambient_enabled and self.mood == 'idle' and not self._action_until
                and now >= self._ambient_at and self._origin is None and not self.hovering):
            self.set_action(next(self._ambient_moves))
        cursor=self.canonical(self.mapFromGlobal(QCursor.pos()))
        target=gaze_direction(cursor.x(),cursor.y())
        self.gaze=smooth_gaze(self.gaze,target,now-self._last_frame)
        self._last_frame=now;self.update()

    def paintEvent(self,event):
        p=QPainter(self)
        now = time.monotonic()
        bounds = QRectF(self.rect())
        if self._idle_return:
            transition, started = self._idle_return
            elapsed = now - started
            if elapsed < transition.duration and draw_idle_return(p, bounds, transition, elapsed):
                return
        draw_cat(p,bounds,now-self._mood_started,self.mood,self.gaze,self.hovering)

    def enterEvent(self,event):self.hovering=True;self.update()
    def leaveEvent(self,event):self.hovering=False;self.update()

    @staticmethod
    def canvas_size(factor):
        idle = animations()["idle"]
        return round(260 * factor * idle.width / idle.view_width), round(278 * factor * idle.height / idle.view_height)

    @staticmethod
    def bubble_overlap(factor, mood):
        clips = animations()
        idle = clips["idle"]
        extra_top = idle.height - idle.view_height
        if mood is not None:
            extra_top = min(extra_top, clips[mood].bounds[1])
        return int(278 * factor * extra_top / idle.view_height)

    def reference_bounds(self):
        return animations()["idle"].reference_rect(QRectF(self.rect()))

    def canonical(self,point):
        reference = self.reference_bounds()
        return QPointF(
            (point.x() - reference.x()) * ART_WIDTH / max(1, reference.width()),
            (point.y() - reference.y()) * ART_HEIGHT / max(1, reference.height()),
        )

    def cancel_pointer(self):
        self._click_timer.stop();self._origin=None;self._moved=False;self._double_release=False
        self.hovering=False
        if QWidget.mouseGrabber() is self:self.releaseMouse()
        self.setCursor(Qt.CursorShape.OpenHandCursor if self.drag_enabled else Qt.CursorShape.PointingHandCursor)

    def set_drag_enabled(self,enabled):
        self.drag_enabled=bool(enabled);self.cancel_pointer()

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            self._origin=event.globalPosition();self._window_origin=self.window().pos();self._moved=False;self._double_release=False
            point=self.canonical(event.position())
            self._touch_region='tail' if point.x()>186 and point.y()>207 else 'head' if point.y()<169 else 'body'
            self.setCursor(Qt.CursorShape.ClosedHandCursor if self.drag_enabled else Qt.CursorShape.PointingHandCursor);event.accept()

    def mouseMoveEvent(self,event):
        if self._origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
            delta=event.globalPosition()-self._origin
            if delta.manhattanLength()>=QApplication.startDragDistance():
                self._moved=True;self._click_timer.stop()
                if self.drag_enabled:self.dragged.emit(QPointF(self._window_origin)+delta)
        self.update()

    def mouseReleaseEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            if self._origin is not None and not self._double_release:
                if self._moved and self.drag_enabled:self.drag_finished.emit()
                elif self._moved:pass
                else:self._click_timer.start(QApplication.doubleClickInterval()+25)
            self._origin=None
            self.setCursor(Qt.CursorShape.OpenHandCursor if self.drag_enabled else Qt.CursorShape.PointingHandCursor);event.accept()

    def mouseDoubleClickEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            self._click_timer.stop();self._origin=None;self._double_release=True;self.double_clicked.emit();event.accept()

    def wheelEvent(self,event):
        delta=event.angleDelta().y() or event.pixelDelta().y()
        if delta:self.scale_requested.emit(1 if delta>0 else -1)
        event.accept()

    def hideEvent(self,event):
        self._animation.stop();self._idle_return=None;self.cancel_pointer()
    def showEvent(self,event):
        self._last_frame=time.monotonic()
        self._ambient_at=self._last_frame+AMBIENT_INTERVAL
        self._animation.start(33)
