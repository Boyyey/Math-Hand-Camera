"""Session save/load and export (PNG via widget grab, SVG, JSON)."""

import math

from PySide6.QtCore import QRectF
from PySide6.QtGui import QPainter, QImage
from PySide6.QtWidgets import QWidget

from .model import CanvasModel


def save_session(model: CanvasModel, path: str):
    with open(path, "w", encoding="utf-8") as f:
        f.write(model.to_json())


def load_session(path: str) -> CanvasModel:
    with open(path, "r", encoding="utf-8") as f:
        return CanvasModel.from_json(f.read())


def render_model_png(model: CanvasModel, view: QWidget,
                     path: str, margin: int = 40):
    """Render the strokes (with the view's current transform) to PNG."""
    img = QImage(view.size(), QImage.Format_ARGB32)
    img.fill(0xFFFFFFFF)
    p = QPainter(img)
    p.translate(view.offset.toPoint())
    p.scale(view.scale, view.scale)
    for s in model.strokes:
        if len(s.points) < 2:
            continue
        from PySide6.QtGui import QPen, QColor
        from PySide6.QtCore import Qt
        col = QColor(s.color)
        col.setAlpha(90 if s.tool == "highlighter" else 255)
        pen = QPen(col, s.width)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        for i in range(1, len(s.points)):
            p.drawLine(int(s.points[i - 1][0]), int(s.points[i - 1][1]),
                       int(s.points[i][0]), int(s.points[i][1]))
    p.end()
    img.save(path, "PNG")


def export_svg(model: CanvasModel, view: QWidget, path: str):
    """Export strokes as SVG polylines in scene coordinates."""
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {view.width()} {view.height()}">',
        '<rect width="100%" height="100%" fill="#fdfdf8"/>',
    ]
    for s in model.strokes:
        if not s.points:
            continue
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in s.points)
        alpha = "0.35" if s.tool == "highlighter" else "1"
        parts.append(
            f'<polyline points="{pts}" fill="none" stroke="{s.color}" '
            f'stroke-width="{s.width}" stroke-linecap="round" '
            f'stroke-linejoin="round" opacity="{alpha}"/>')
    parts.append("</svg>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))


def strokes_bbox(model: CanvasModel, pad: float = 20.0):
    if not model.strokes:
        return None
    xs, ys = [], []
    for s in model.strokes:
        for x, y in s.points:
            xs.append(x)
            ys.append(y)
    return (min(xs) - pad, min(ys) - pad,
            max(xs) + pad, max(ys) + pad)
