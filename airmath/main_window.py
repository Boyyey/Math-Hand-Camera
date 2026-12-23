"""Main window: toolbar, canvas, webcam preview, gesture wiring."""

import math

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QLabel,
                               QMainWindow, QMessageBox, QPushButton,
                               QSpinBox, QStatusBar, QToolBar, QVBoxLayout,
                               QWidget)

from . import io_utils, recognition
from .hands import Gesture
from .model import CanvasModel
from .view import CanvasView
from .worker import VisionWorker

TOOLS = [("pen", "✎ Pen"), ("eraser", "▭ Erase"), ("select", "⬚ Select")]
COLORS = ["#1a1a2e", "#e63946", "#f4a261", "#2a9d8f", "#4361ee", "#7b2cbf"]


class MainWindow(QMainWindow):
    def __init__(self, camera_index: int = 0):
        super().__init__()
        self.setWindowTitle("Math-Hand — Air Whiteboard")
        self.resize(1280, 800)

        self.model = CanvasModel()
        self.view = CanvasView(self.model)
        self.view.tool_changed.connect(self._on_tool_changed)
        self.setCentralWidget(self.view)

        self._build_toolbar()
        self._build_status()
        self._build_preview()

        # gesture state
        self._hand_drawing = False
        self._pinch_start = None
        self._pinch_btn = None
        self._pan_prev = None
        self._pan_zoom_prev = None
        self._prev_gesture = Gesture.NONE

        # shortcuts
        for key, fn in [
            ("Ctrl+Z", self._undo), ("Ctrl+Y", self._redo),
            ("Ctrl+Shift+Z", self._redo), ("Delete", self.view.delete_selected),
            ("Ctrl+S", self._save), ("Ctrl+O", self._load),
        ]:
            sc = QShortcut(QKeySequence(key), self)
            sc.activated.connect(fn)

        # camera
        self.camera_index = camera_index
        self.worker = None
        self._start_camera()

    # ---- UI construction -------------------------------------------------

    def _build_toolbar(self):
        tb = QToolBar("Tools")
        tb.setMovable(False)
        self.addToolBar(tb)
        self.tool_buttons = {}

        for key, label in TOOLS:
            b = QPushButton(label)
            b.setCheckable(True)
            b.setChecked(key == "pen")
            b.clicked.connect(lambda _=False, k=key: self.view.set_tool(k))
            tb.addWidget(b)
            self.tool_buttons[key] = b

        tb.addSeparator()
        self.color_buttons = []
        for c in COLORS:
            b = QPushButton()
            b.setFixedSize(24, 24)
            b.setStyleSheet(f"background:{c};border:1px solid #888;")
            b.setToolTip(c)
            b.clicked.connect(lambda _=False, col=c: self.view.set_color(QColor(col)))
            tb.addWidget(b)
            self.color_buttons.append(b)

        tb.addSeparator()
        tb.addWidget(QLabel("Size"))
        self.width_spin = QSpinBox()
        self.width_spin.setRange(1, 20)
        self.width_spin.setValue(3)
        self.width_spin.valueChanged.connect(self.view.set_width)
        tb.addWidget(self.width_spin)

        tb.addSeparator()
        for label, fn in [("Undo", self._undo), ("Redo", self._redo),
                          ("Clear", self._clear)]:
            b = QPushButton(label)
            b.clicked.connect(fn)
            tb.addWidget(b)

        tb.addSeparator()
        for label, fn in [("Save", self._save), ("Load", self._load),
                          ("PNG", self._export_png),
                          ("SVG", self._export_svg),
                          ("Recognize", self._recognize)]:
            b = QPushButton(label)
            b.clicked.connect(fn)
            tb.addWidget(b)

        self.cam_btn = QPushButton("Camera: On")
        self.cam_btn.setCheckable(True)
        self.cam_btn.setChecked(True)
        self.cam_btn.clicked.connect(self._toggle_camera)
        tb.addWidget(self.cam_btn)

    def _build_status(self):
        self.statusBar().showMessage("ready")
        self.gesture_label = QLabel("gesture: —")
        self.hand_label = QLabel("hand: —")
        self.fps_label = QLabel("fps: —")
        sb = self.statusBar()
        sb.addPermanentWidget(self.gesture_label)
        sb.addPermanentWidget(self.hand_label)
        sb.addPermanentWidget(self.fps_label)

    def _build_preview(self):
        self.preview_label = QLabel(self.view)
        self.preview_label.setFixedSize(200, 150)
        self.preview_label.setStyleSheet("background:#222;color:#eee;")
        self.preview_label.move(10, 10)
        self.preview_label.hide()
        self._preview_size = (200, 150)

    # ---- camera ------------------------------------------------------------

    def _start_camera(self):
        self.worker = VisionWorker(self.camera_index)
        self.worker.hand_frame.connect(self._on_hand_frame)
        self.worker.preview.connect(self._on_preview)
        self.worker.status.connect(self.fps_label.setText)
        self.worker.failed.connect(self._on_cam_failed)
        self.worker.start()

    def _toggle_camera(self):
        if self.cam_btn.isChecked():
            self._start_camera()
            self.cam_btn.setText("Camera: On")
        else:
            if self.worker:
                self.worker.stop()
                self.worker = None
            self.cam_btn.setText("Camera: Off")
            self._end_hand_stroke()
            self.view.clear_cursor()
            self.hand_label.setText("hand: off")
            self.gesture_label.setText("gesture: —")

    def _on_cam_failed(self, msg):
        self.hand_label.setText(f"hand: {msg}")
        self.preview_label.hide()

    def _on_preview(self, payload):
        data, w, h = payload
        pm = QPixmap()
        pm.loadFromData(data, "JPG")
        if not pm.isNull():
            self.preview_label.setPixmap(
                pm.scaled(self.preview_label.size(),
                          Qt.KeepAspectRatio, Qt.SmoothTransformation))
            self.preview_label.show()

    # ---- gesture handling ---------------------------------------------------

    def _on_hand_frame(self, hf):
        # pinch release: gesture just left PINCH
        if self._prev_gesture == Gesture.PINCH and (
                hf is None or hf.gesture != Gesture.PINCH):
            self._end_pinch(hf)
        self._prev_gesture = hf.gesture if hf else Gesture.NONE

        if hf is None or hf.index is None:
            self.hand_label.setText("hand: searching…")
            self._end_hand_stroke()
            self.view.clear_cursor()
            self.gesture_label.setText("gesture: none")
            return

        self.hand_label.setText("hand: ✓")
        self.gesture_label.setText(f"gesture: {hf.gesture.value}")

        scene_pt = self.view.hand_to_view(*hf.index)
        self.view.set_cursor(scene_pt)
        g = hf.gesture

        if g == Gesture.DRAW:
            self._on_draw_gesture(scene_pt)
        elif g == Gesture.PAN:
            self._on_pan_gesture(hf)
        elif g == Gesture.PINCH:
            self._on_pinch(hf)
        else:  # PAUSE / NONE / HOVER
            self._end_hand_stroke()
            self._pan_prev = None
            if g == Gesture.PAUSE:
                self._pinch_start = None

    def _on_draw_gesture(self, scene_pt):
        tool = self.view.tool
        if tool == "select":
            self._end_hand_stroke()
            return
        if not self._hand_drawing:
            self._hand_drawing = True
            if tool == "eraser":
                self.view.erase_at(scene_pt)
            else:
                self.view.pen_down(scene_pt)
        else:
            if tool == "eraser":
                self.view.erase_at(scene_pt)
            else:
                self.view.pen_move(scene_pt)

    def _on_pan_gesture(self, hf):
        self._end_hand_stroke()
        idx_scr = self.view.view_to_screen(*hf.index)
        mid_scr = self.view.view_to_screen(*hf.middle) if hf.middle else None

        if self._pan_prev is not None:
            dx, dy = idx_scr.x() - self._pan_prev.x(), \
                idx_scr.y() - self._pan_prev.y()
            self.view.pan_by_screen(dx, dy)
        if mid_scr is not None:
            dist = math.hypot(mid_scr.x() - idx_scr.x(),
                              mid_scr.y() - idx_scr.y())
            if self._pan_zoom_prev and self._pan_zoom_prev > 1:
                self.view.zoom_at_screen(
                    dist / self._pan_zoom_prev,
                    QPoint(int(idx_scr.x()), int(idx_scr.y())))
            self._pan_zoom_prev = dist
        self._pan_prev = QPoint(int(idx_scr.x()), int(idx_scr.y()))

    def _on_pinch(self, hf):
        self._end_hand_stroke()
        gpos = self.view.view_to_screen(*hf.index).toPoint()
        if self._pinch_start is None:
            self._pinch_start = gpos
            self._pinch_btn = self._button_at(gpos)
            if self._pinch_btn is not None:
                self._pinch_btn.setStyleSheet("border:2px solid #2563eb;")
        else:
            # still pinching: keep hover highlight on current button
            btn = self._button_at(gpos)
            if btn != self._pinch_btn:
                if self._pinch_btn is not None:
                    self._pinch_btn.setStyleSheet("")
                self._pinch_btn = btn
                if btn is not None:
                    btn.setStyleSheet("border:2px solid #2563eb;")

    def _end_pinch(self, hf):
        if self._pinch_start is None:
            return
        gpos = (self.view.view_to_screen(*hf.index).toPoint()
                if hf is not None and hf.index else self._pinch_start)
        btn = self._pinch_btn or self._button_at(gpos)
        if self._pinch_btn is not None:
            self._pinch_btn.setStyleSheet("")
        self._pinch_start = None
        self._pinch_btn = None

        if btn is not None:
            btn.click()
            return
        # pinch on canvas -> toggle stroke selection
        if hf is not None and hf.index:
            self.view.select_at(self.view.hand_to_view(*hf.index))

    def _button_at(self, global_pos: QPoint):
        for b in self.findChildren(QPushButton):
            if b.isVisible() and b.rect().contains(
                    b.mapFromGlobal(global_pos)):
                return b
        return None

    def _end_hand_stroke(self):
        if self._hand_drawing:
            self._hand_drawing = False
            self.view.pen_up()
        self._pan_prev = None
        self._pan_zoom_prev = None

    # ---- edits ---------------------------------------------------------------

    def _undo(self):
        self.model.undo()
        self.view.update()

    def _redo(self):
        self.model.redo()
        self.view.update()

    def _clear(self):
        self.model.clear()
        self.view.clear_selection()
        self.view.update()

    def _on_tool_changed(self, tool):
        for k, b in self.tool_buttons.items():
            b.setChecked(k == tool)

    # ---- files -----------------------------------------------------------------

    def _save(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save session", "session.json", "JSON (*.json)")
        if path:
            io_utils.save_session(self.model, path)

    def _load(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Load session", "", "JSON (*.json)")
        if not path:
            return
        try:
            self.model = io_utils.load_session(path)
        except Exception as e:
            QMessageBox.warning(self, "Load failed", str(e))
            return
        self.view.model = self.model
        self.view.selected_ids.clear()
        self.view.update()

    def _export_png(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export PNG", "whiteboard.png", "PNG (*.png)")
        if path:
            self.view.grab().save(path, "PNG")

    def _export_svg(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export SVG", "whiteboard.svg", "SVG (*.svg)")
        if path:
            io_utils.export_svg(self.model, self.view, path)

    # ---- math recognition -------------------------------------------------------

    def _recognize(self):
        ids = list(self.view.selected_ids)
        if not ids:
            ids = [s.id for s in self.model.strokes]
        if not ids:
            QMessageBox.information(self, "Recognize",
                                    "Nothing to recognize — draw or select first.")
            return
        img = recognition.render_strokes_image(self.model, ids)
        if img is None:
            return
        if not recognition.available():
            QMessageBox.information(
                self, "Recognize",
                "Recognition model not installed.\n\n"
                "Run:  pip install -r requirements-math.txt\n"
                "then retry — weights download on first use.")
            return
        try:
            latex = recognition.recognize_image(img)
        except Exception as e:
            QMessageBox.warning(self, "Recognize failed", str(e))
            return
        if latex:
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText(latex)
            QMessageBox.information(
                self, "Recognized (copied to clipboard)", latex)
        else:
            QMessageBox.information(self, "Recognize", "No result.")

    # ---- shutdown -----------------------------------------------------------------

    def closeEvent(self, e):
        if self.worker:
            self.worker.stop()
        e.accept()
