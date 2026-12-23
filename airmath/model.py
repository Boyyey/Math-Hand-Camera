"""Vector stroke model: strokes as data, not pixels.

Every mutating action is recorded as an operation carrying its own inverse,
so undo/redo operate on the structured drawing, not on screenshots.
"""

import json
import time
import uuid
from dataclasses import dataclass, field


@dataclass
class Stroke:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    points: list = field(default_factory=list)   # [(x, y), ...] scene coords
    color: str = "#111111"
    width: float = 3.0
    tool: str = "pen"                            # 'pen' | 'highlighter'
    created: float = field(default_factory=time.time)


class CanvasModel:
    """Op types understood by _apply:
        add      {"stroke": Stroke}
        remove   {"id": str}
        erase    {"ids": [str, ...]}
        restore  {"strokes": [Stroke, ...]}
        clear    {}   (removes everything)
    Each pushed op also stores "_undo": the op that reverses it.
    """

    def __init__(self):
        self.strokes: list[Stroke] = []
        self.undo_stack: list[dict] = []
        self.redo_stack: list[dict] = []

    # ---- stroke lifecycle --------------------------------------------

    def begin_stroke(self, color: str, width: float,
                     tool: str = "pen") -> Stroke:
        return Stroke(color=color, width=width, tool=tool)

    def commit_stroke(self, stroke: Stroke):
        if len(stroke.points) >= 1:
            self.strokes.append(stroke)
            self._push({"type": "add", "stroke": stroke,
                        "_undo": {"type": "remove", "id": stroke.id}})

    # ---- undo / redo ---------------------------------------------------

    def _push(self, op: dict):
        self.undo_stack.append(op)
        self.redo_stack.clear()

    def _apply(self, op: dict):
        t = op["type"]
        if t == "add":
            self.strokes.append(op["stroke"])
        elif t == "remove":
            self.strokes = [s for s in self.strokes if s.id != op["id"]]
        elif t == "erase":
            ids = set(op["ids"])
            self.strokes = [s for s in self.strokes if s.id not in ids]
        elif t == "restore":
            self.strokes.extend(op["strokes"])
        elif t == "clear":
            self.strokes = []
        else:
            raise ValueError(f"unknown op {t}")

    def undo(self) -> bool:
        if not self.undo_stack:
            return False
        op = self.undo_stack.pop()
        self._apply(op["_undo"])
        self.redo_stack.append(op)
        return True

    def redo(self) -> bool:
        if not self.redo_stack:
            return False
        op = self.redo_stack.pop()
        self._apply(op)
        self.undo_stack.append(op)
        return True

    # ---- higher-level edits --------------------------------------------

    def erase_stroke_ids(self, ids):
        ids = [i for i in dict.fromkeys(ids)
               if any(s.id == i for s in self.strokes)]
        if not ids:
            return
        removed = [s for s in self.strokes if s.id in set(ids)]
        self.strokes = [s for s in self.strokes if s.id not in set(ids)]
        self._push({"type": "erase", "ids": ids,
                    "_undo": {"type": "restore", "strokes": removed}})

    def clear(self):
        if not self.strokes:
            return
        removed = list(self.strokes)
        self.strokes = []
        self._push({"type": "clear",
                    "_undo": {"type": "restore", "strokes": removed}})

    # ---- eraser geometry ------------------------------------------------

    @staticmethod
    def stroke_hits(stroke: Stroke, x: float, y: float,
                    radius: float) -> bool:
        r2 = radius * radius
        for px, py in stroke.points:
            if (px - x) ** 2 + (py - y) ** 2 <= r2:
                return True
        return False

    def erase_at(self, x: float, y: float, radius: float) -> list:
        """Erase every stroke touched by the eraser; returns removed ids."""
        ids = [s.id for s in self.strokes
               if self.stroke_hits(s, x, y, radius)]
        self.erase_stroke_ids(ids)
        return ids

    # ---- persistence ----------------------------------------------------

    def to_dict(self):
        return {"strokes": [
            {"id": s.id, "points": [list(p) for p in s.points],
             "color": s.color, "width": s.width, "tool": s.tool,
             "created": s.created}
            for s in self.strokes]}

    @classmethod
    def from_dict(cls, data):
        m = cls()
        for sd in data.get("strokes", []):
            m.strokes.append(Stroke(
                id=sd.get("id") or uuid.uuid4().hex[:12],
                points=[(float(p[0]), float(p[1])) for p in sd["points"]],
                color=sd.get("color", "#111111"),
                width=sd.get("width", 3.0),
                tool=sd.get("tool", "pen"),
                created=sd.get("created", time.time()),
            ))
        return m

    def to_json(self) -> str:
        return json.dumps(self.to_dict())

    @classmethod
    def from_json(cls, text: str):
        return cls.from_dict(json.loads(text))
