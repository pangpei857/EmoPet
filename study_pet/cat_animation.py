"""Paint aligned cat sprite sheets without decoding video on the desktop."""
from dataclasses import dataclass
from functools import lru_cache
import json
import logging
import math
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap, QRadialGradient


ASSETS = Path(__file__).resolve().parents[1] / "assets" / "cat-animations"


@dataclass(frozen=True)
class Animation:
    name: str
    width: int
    height: int
    view_width: int
    view_height: int
    floor: int
    fps: int
    columns: int
    frames: int
    loop: bool
    eyes: tuple
    bounds: tuple[int, int, int, int]

    @property
    def milliseconds(self):
        return math.ceil(self.frames * 1000 / self.fps)

    def frame_index(self, seconds):
        frame = max(0, int(seconds * self.fps))
        return frame % self.frames if self.loop else min(frame, self.frames - 1)

    def source_rect(self, index):
        row, column = divmod(index, self.columns)
        _, _, cell_width, cell_height = self.bounds
        return QRectF(column * cell_width, row * cell_height, cell_width, cell_height)

    def reference_rect(self, bounds):
        """The original idle viewport, centered at the bottom of the expanded canvas."""
        width = bounds.width() * self.view_width / self.width
        height = bounds.height() * self.view_height / self.height
        return QRectF(bounds.center().x() - width / 2, bounds.bottom() - height, width, height)


@dataclass(frozen=True)
class IdleReturn:
    name: str
    idle_frame: int
    fps: int
    frames: int
    bounds: tuple[int, int, int, int]

    @property
    def duration(self):
        return self.frames / self.fps


@lru_cache(maxsize=1)
def animations():
    metadata = json.loads((ASSETS / "clips.json").read_text(encoding="utf-8"))
    common = {key: metadata[key] for key in ("width", "height", "fps", "columns")}
    width, height = common["width"], common["height"]
    common.update(view_width=metadata.get("view_width", width), view_height=metadata.get("view_height", height),
                  floor=metadata.get("floor", height - 26))
    return {
        name: Animation(name=name, **common, frames=clip["frames"], loop=clip["loop"],
                        eyes=tuple(clip.get("eyes", ())), bounds=tuple(clip.get("bounds", (0, 0, width, height))))
        for name, clip in metadata["clips"].items()
    }


def _load_sheet(name):
    image = QImage(str(ASSETS / f"{name}.webp"))
    if image.isNull() or not image.hasAlphaChannel():
        logging.error("Unable to load transparent animation for %s", name)
        return QImage()
    return image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


_base_sheet = lru_cache(maxsize=2)(_load_sheet)
_action_sheet = lru_cache(maxsize=6)(_load_sheet)
_return_sheet = lru_cache(maxsize=12)(_load_sheet)


def _sheet(name):
    return (_base_sheet if animations()[name].loop else _action_sheet)(name)


@lru_cache(maxsize=1)
def idle_returns():
    data = json.loads((ASSETS / "returns.json").read_text(encoding="utf-8"))
    idle = animations()["idle"]
    full_bounds = (0, 0, idle.width, idle.height)
    return {
        name: IdleReturn(name, entry["idle_frame"], data["fps"], entry.get("frames", data["frames"]),
                         tuple(entry.get("bounds", full_bounds)))
        for name, entry in data["clips"].items()
    }


def warm_action(name):
    """Avoid loading an action or its return frames after the motion clock starts."""
    clips = animations()
    returns = idle_returns()
    _sheet(name)
    if name in returns:
        _return_sheet(f"{name}-to-idle")
    if name == "rest":
        for stage in ("rest_enter", "rest_exit"):
            if stage in clips:
                _sheet(stage)
            if stage in returns:
                _return_sheet(f"{stage}-to-idle")


def draw_idle_return(painter, bounds, transition, elapsed):
    sheet = _return_sheet(f"{transition.name}-to-idle")
    if sheet.isNull():
        return False
    idle = animations()["idle"]
    frame = min(transition.frames - 1, max(0, int(elapsed * transition.fps)))
    x, y, width, height = transition.bounds
    sx, sy = bounds.width() / idle.width, bounds.height() / idle.height
    target = QRectF(bounds.x() + x * sx, bounds.y() + y * sy, width * sx, height * sy)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.drawImage(target, sheet, QRectF(width * frame, 0, width, height))
    return True


@lru_cache(maxsize=1)
def portrait():
    return QImage(str(ASSETS / "portrait.png"))


def pet_icon():
    image = portrait()
    image = image.copy(animations()["idle"].reference_rect(QRectF(image.rect())).toRect())
    edge = max(image.width(), image.height())
    pixmap = QPixmap(edge, edge)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.drawImage((edge - image.width()) // 2, (edge - image.height()) // 2, image)
    painter.end()
    return QIcon(pixmap)


def _draw_eyes(painter, sheet, source, target, eyes, gaze):
    """Move the open-eye texture slightly and feather it into the video frame."""
    dx, dy = gaze[0] * 2.7, gaze[1] * 2.4
    if abs(dx) + abs(dy) < .16:
        return
    width, height = 23, 20
    gradient = QRadialGradient(QPointF(1, 1), 1)
    gradient.setColorAt(.50, QColor(0, 0, 0, 255))
    gradient.setColorAt(1, QColor(0, 0, 0, 0))
    patch = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    for cx, cy in eyes:
        x, y = cx - width / 2, cy - height / 2
        patch.fill(Qt.GlobalColor.transparent)
        eye_painter = QPainter(patch)
        eye_painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        eye_painter.drawImage(
            QRectF(0, 0, width, height), sheet,
            QRectF(source.x() + x - target.x() - dx, source.y() + y - target.y() - dy, width, height),
        )
        eye_painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        eye_painter.scale(width / 2, height / 2)
        eye_painter.fillRect(QRectF(0, 0, 2, 2), gradient)
        eye_painter.end()
        painter.drawImage(QPointF(x, y), patch)


def draw_cat(painter, bounds, seconds=0., mood="idle", gaze=(0., 0.), hovering=False):
    animation = animations()[mood]
    sheet = _sheet(animation.name)
    if sheet.isNull():
        painter.drawImage(bounds, portrait())
        return
    index = animation.frame_index(seconds)
    source = animation.source_rect(index)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.translate(bounds.topLeft())
    painter.scale(bounds.width() / animation.width, bounds.height() / animation.height)
    if hovering and mood == "idle":
        foot = QPointF(animation.width / 2, animation.floor)
        painter.translate(foot)
        painter.rotate(math.sin(seconds * 3) * .8)
        painter.translate(-foot)
    target = QRectF(*animation.bounds)
    painter.drawImage(target, sheet, source)
    if animation.eyes and animation.eyes[index]:
        _draw_eyes(painter, sheet, source, target, animation.eyes[index], gaze)
    painter.restore()
