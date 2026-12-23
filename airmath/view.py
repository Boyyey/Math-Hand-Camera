"""Canvas widget: renders vector strokes, handles pan/zoom and mouse input."""

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (QColor, QPainter, QPainterPath, QPen,
                           QWheelEvent)
from PySide6.QtWidgets import QWidget

from .model import CanvasModel

ERASER_RADIUS = 18.0       # scene units
SELECTION_TOL = 10.0       # scene units


class CanvasView(QWidget):
    tool_changed = Signal(str)

    def __init__(self, model: CanvasModel, parent=None):
        super().__init__(parent)
        self.model = model
        self.scale = 1.0
        self.offset = QPointF(40.0, 40.0)
        self.tool = "pen"
        self.color = QColor("#1a1a2e")
        self.width = 3.0
        self.show_grid = True
        self.cam_active = False

        self._active = None            # Stroke currently being drawn
        self._panning = False
        self._pan_last = QPointF()
        self._last_mouse_scene = None
        self._cursor = None            # fingertip in scene coords
        self._cursor_screen = None
        self._erase_cursor = None
        self.selected_ids = set()
        self._mouse_drawing = False

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(400, 300)

    # ---- coordinate transforms -----------------------------------------

    def scene_to_screen(self, p) -> QPointF:
        return QPointF(p[0] * self.scale + self.offset.x(),
                       p[1] * self.scale + self.offset.y())

    def screen_to_scene(self, pos: QPointF):
        return ((pos.x() - self.offset.x()) / self.scale,
                (pos.y() - self.offset.y()) / self.scale)

    def view_to_screen(self, nx: float, ny: float) -> QPointF:
        r = self.rect()
        return QPointF(r.left() + nx * r.width(),
                       r.top() + ny * r.height())

    # ---- camera / hand input --------------------------------------------

    def set_cursor(self, scene_pt):
        self._cursor = scene_pt
        self.update()

    def clear_cursor(self):
        self._cursor = None
        self.update()

    def hand_to_view(self, nx: float, ny: float):
        """Normalized fingertip -> scene point."""
        return self.screen_to_scene(self.view_to_screen(nx, ny))

    def pen_down(self, scene_pt):
        if self._active is not None:
            self.pen_up()
        self._active = self.model.begin_stroke(
            self.color.name(), self.width, self.tool)
        self._active.points.append(scene_pt)
        self.update()

    def pen_move(self, scene_pt):
        if self._active is not None:
            self._active.points.append(scene_pt)
            self.update()

    def pen_up(self):
        if self._active is not None:
            self.model.commit_stroke(self._active)
            self._active = None
            self.update()

    def erase_at(self, scene_pt):
        self.model.erase_at(scene_pt[0], scene_pt[1],
                            ERASER_RADIUS / self.scale)
        self.selected_ids = {i for i in self.selected_ids
                             if any(s.id == i for s in self.model.strokes)}
        self._erase_cursor = scene_pt
        self.update()

    def select_at(self, scene_pt, tol: float = SELECTION_TOL):
        """Toggle-select the nearest stroke within tol; returns stroke or None."""
        best, best_d = None, tol
        for s in self.model.strokes:
            for px, py in s.points:
                d = math.hypot(px - scene_pt[0], py - scene_pt[1])
                if d < best_d:
                    best, best_d = s, d
        if best is None:
            return None
        if best.id in self.selected_ids:
            self.selected_ids.discard(best.id)
        else:
            self.selected_ids.add(best.id)
        self.update()
        return best

    def clear_selection(self):
        self.selected_ids.clear()
        self.update()

    def delete_selected(self):
        if self.selected_ids:
            self.model.erase_stroke_ids(list(self.selected_ids))
            self.selected_ids.clear()
            self.update()

    def set_tool(self, tool: str):
        self.tool = tool
        self.tool_changed.emit(tool)
        self.update()

    def set_color(self, color: QColor):
        self.color = color
        self.update()

    def set_width(self, w: float):
        self.width = w
        self.update()

    # ---- camera pan/zoom -------------------------------------------------

    def pan_by_screen(self, dx: float, dy: float):
        self.offset += QPointF(dx, dy)
        self.update()

    def zoom_at_screen(self, factor: float, screen_pt: QPointF):
        old = self.screen_to_scene(screen_pt)
        self.scale = max(0.05, min(20.0, self.scale * factor))
        new = self.screen_to_scene(screen_pt)
        self.offset += QPointF((old[0] - new[0]) * self.scale,
                               (old[1] - new[1]) * self.scale)
        self.update()

    # ---- mouse fallback (works without a camera) --------------------------

    def mousePressEvent(self, e):
        self.setFocus()
        if e.button() == Qt.MiddleButton or e.button() == Qt.RightButton:
            self._panning = True
            self._pan_last = e.position()
        elif e.button() == Qt.LeftButton:
            pt = self.screen_to_scene(e.position())
            self._last_mouse_scene = pt
            if self.tool == "eraser":
                self.erase_at(pt)
            else:
                self.pen_down(pt)
                self._mouse_drawing = True

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self._panning:
            d = pos - self._pan_last
            self._pan_last = pos
            self.pan_by_screen(d.x(), d.y())
            return
        pt = self.screen_to_scene(pos)
        if self._mouse_drawing and self.tool != "eraser":
            self.pen_move(pt)
        elif e.buttons() & Qt.LeftButton and self.tool == "eraser":
            self.erase_at(pt)
        self._last_mouse_scene = pt

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MiddleButton or e.button() == Qt.RightButton:
            self._panning = False
        elif e.button() == Qt.LeftButton:
            if self._mouse_drawing:
                self.pen_up()
                self._mouse_drawing = False
            elif self.tool == "select":
                self.select_at(self.screen_to_scene(e.position()))

    def wheelEvent(self, e: QWheelEvent):
        factor = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        self.zoom_at_screen(factor, e.position())

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Delete:
            self.delete_selected()
        else:
            super().keyPressEvent(e)

    # ---- painting ----------------------------------------------------------

    def _stroke_path(self, pts, s: float) -> QPainterPath:
        path = QPainterPath()
        if not pts:
            return path
        first = self.scene_to_screen(pts[0])
        path.moveTo(first)
        for p in pts[1:]:
            path.lineTo(self.scene_to_screen(p))
        return path

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = self.rect()

        p.fillRect(rect, QColor("#fdfdf8"))

        if self.show_grid:
            p.setPen(QPen(QColor(0, 0, 0, 18), 1))
            step = 40.0
            x = self.offset.x() % step
            while x < rect.width():
                p.drawLine(int(x), 0, int(x), rect.height())
                x += step
            y = self.offset.y() % step
            while y < rect.height():
                p.drawLine(0, int(y), rect.width(), int(y))
                y += step

        # selection highlight under selected strokes
        for s in self.model.strokes:
            if s.id in self.selected_ids:
                path = self._stroke_path(s.points, self.scale)
                pen = QPen(QColor(80, 140, 255, 160), s.width * self.scale + 6)
                pen.setCapStyle(Qt.RoundCap)
                pen.setJoinStyle(Qt.RoundJoin)
                p.setPen(pen)
                p.drawPath(path)

        # committed strokes
        for s in self.model.strokes:
            if len(s.points) < 2 and s.tool == "pen":
                # dot
                c = self.scene_to_screen(s.points[0])
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(s.color))
                r = max(1.0, s.width * self.scale / 2)
                p.drawEllipse(c, r, r)
                continue
            path = self._stroke_path(s.points, self.scale)
            alpha = 90 if s.tool == "highlighter" else 255
            col = QColor(s.color)
            col.setAlpha(alpha)
            pen = QPen(col, s.width * self.scale)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.drawPath(path)

        # active stroke
        if self._active and len(self._active.points) > 1:
            path = self._stroke_path(self._active.points, self.scale)
            col = QColor(self._active.color)
            col.setAlpha(255 if self._active.tool == "pen" else 90)
            pen = QPen(col, self._active.width * self.scale)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.drawPath(path)
        elif self._active and len(self._active.points) == 1:
            c = self.scene_to_screen(self._active.points[0])
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(self._active.color))
            r = max(1.0, self._active.width * self.scale / 2)
            p.drawEllipse(c, r, r)

        # camera cursor
        if self._cursor is not None:
            c = self.scene_to_screen(self._cursor)
            color = (QColor("#e63946") if self._erase_cursor else
                     QColor("#1d4ed8") if self.tool != "eraser"
                     else QColor("#7c3aed"))
            p.setPen(QPen(color, 2))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c, 7, 7)
            if self.tool == "eraser" or self._erase_cursor:
                p.setPen(QPen(color, 1.5))
                r = ERASER_RADIUS / self.scale * self.scale  # screen px
                p.drawEllipse(c, ERASER_RADIUS, ERASER_RADIUS)
        p.end()
