"""MediaPipe hand tracking + gesture classification with hysteresis."""

import time
import types
from dataclasses import dataclass
from enum import Enum

import cv2
import numpy as np


def _stub_tensorflow_for_mediapipe():
    """MediaPipe's tasks package does `from tensorflow.tools.docs import
    doc_controls` (doc-gen only). If a broken/incompatible tensorflow is
    installed this raises ImportError, not ModuleNotFoundError, and kills
    `import mediapipe`. Install a minimal stub so the import succeeds —
    we never use tensorflow."""
    try:
        import tensorflow  # noqa: F401
        return
    except Exception:
        pass
    import sys
    for name in ("tensorflow", "tensorflow.tools",
                 "tensorflow.tools.docs",
                 "tensorflow.tools.docs.doc_controls"):
        sys.modules.pop(name, None)
    tf = types.ModuleType("tensorflow")
    tools = types.ModuleType("tensorflow.tools")
    docs = types.ModuleType("tensorflow.tools.docs")
    dc = types.ModuleType("tensorflow.tools.docs.doc_controls")

    def do_not_generate_docs(f=None, **_):
        if f is None:
            return lambda g: g
        return f
    dc.do_not_generate_docs = do_not_generate_docs
    docs.doc_controls = dc
    tools.docs = docs
    tf.tools = tools
    sys.modules.update({
        "tensorflow": tf,
        "tensorflow.tools": tools,
        "tensorflow.tools.docs": docs,
        "tensorflow.tools.docs.doc_controls": dc,
    })


_stub_tensorflow_for_mediapipe()

import mediapipe as mp  # noqa: E402

from .filters import PointFilter


class Gesture(Enum):
    NONE = "none"
    DRAW = "draw"      # index finger extended -> pen
    PAN = "pan"        # index + middle -> move/zoom canvas
    PAUSE = "pause"    # open palm -> lift pen / freeze
    PINCH = "pinch"    # thumb+index -> click / select
    HOVER = "hover"


@dataclass
class HandFrame:
    gesture: Gesture
    # normalized fingertip positions (0..1), mirrored like the preview
    index: tuple | None
    middle: tuple | None
    valid: bool = True


# MediaPipe landmark indices
WRIST = 0
THUMB_TIP = 4
INDEX_TIP = 8
MIDDLE_TIP = 12
RING_TIP = 16
PINKY_TIP = 20
FINGERS = [(INDEX_TIP, 6), (MIDDLE_TIP, 10), (RING_TIP, 14), (PINKY_TIP, 18)]

PINCH_DIST = 0.055          # normalized units
EXTEND_RATIO = 1.12         # tip/wrist distance must exceed pip/wrist * ratio
STABLE_FRAMES = {Gesture.DRAW: 2}
DEFAULT_STABLE = 3
LOST_FRAMES = 5             # frames without a hand before resetting state


def _dist(a, b) -> float:
    return float(np.hypot(a.x - b.x, a.y - b.y))


class HandTracker:
    def __init__(self, max_hands: int = 1,
                 min_detection_confidence: float = 0.6,
                 min_tracking_confidence: float = 0.6):
        self.mp_hands = mp.solutions.hands
        self.hands = self.mp_hands.Hands(
            max_num_hands=max_hands,
            model_complexity=0,
            min_detection_confidence=min_detection_confidence,
            min_tracking_confidence=min_tracking_confidence,
        )
        self.draw = mp.solutions.drawing_utils
        self.point_filter = PointFilter(min_cutoff=1.0, beta=0.08)
        self._raw_gesture = Gesture.NONE
        self._stable_gesture = Gesture.NONE
        self._candidate = None
        self._candidate_count = 0
        self._lost = 0
        self._have_hand = False
        self.last_frame = None

    # ---- gesture classification -------------------------------------

    @staticmethod
    def _finger_extended(lm, tip_idx: int, pip_idx: int) -> bool:
        tip_d = _dist(lm[tip_idx], lm[WRIST])
        pip_d = _dist(lm[pip_idx], lm[WRIST])
        return tip_d > pip_d * EXTEND_RATIO

    def _classify(self, lm) -> Gesture:
        pinch = _dist(lm[THUMB_TIP], lm[INDEX_TIP]) < PINCH_DIST
        extended = {tip for tip, pip in FINGERS
                    if self._finger_extended(lm, tip, pip)}

        if pinch:
            return Gesture.PINCH
        if INDEX_TIP in extended and len(extended) == 1:
            return Gesture.DRAW
        if INDEX_TIP in extended and MIDDLE_TIP in extended and len(extended) == 2:
            return Gesture.PAN
        if len(extended) >= 4:
            return Gesture.PAUSE
        return Gesture.NONE

    def _stabilize(self, raw: Gesture) -> Gesture:
        need = STABLE_FRAMES.get(raw, DEFAULT_STABLE)
        if raw == self._stable_gesture:
            self._candidate = None
            self._candidate_count = 0
            return raw
        if raw == self._candidate:
            self._candidate_count += 1
        else:
            self._candidate = raw
            self._candidate_count = 1
        if self._candidate_count >= need:
            self._stable_gesture = raw
            self._candidate = None
            self._candidate_count = 0
        return self._stable_gesture

    # ---- main entry ---------------------------------------------------

    def process(self, frame_bgr: np.ndarray):
        """Returns (HandFrame|None, annotated_bgr_frame)."""
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        rgb.flags.writeable = False
        results = self.hands.process(rgb)

        annotated = frame_bgr.copy()
        hand_frame = None

        if results.multi_hand_landmarks:
            self._lost = 0
            self._have_hand = True
            lm = results.multi_hand_landmarks[0].landmark

            raw = self._classify(lm)
            gesture = self._stabilize(raw)

            ix, iy = lm[INDEX_TIP].x, lm[INDEX_TIP].y
            mx, my = lm[MIDDLE_TIP].x, lm[MIDDLE_TIP].y
            t = time.monotonic()
            fx, fy = self.point_filter.filter(ix, iy, t)

            hand_frame = HandFrame(
                gesture=gesture,
                index=(fx, fy),
                middle=(mx, my),
            )
            self.last_frame = hand_frame
            self.draw.draw_landmarks(
                annotated, results.multi_hand_landmarks[0],
                self.mp_hands.HAND_CONNECTIONS,
                landmark_drawing_spec=self.draw.DrawingSpec(
                    color=(0, 255, 0), thickness=2),
                connection_drawing_spec=self.draw.DrawingSpec(
                    color=(0, 200, 0), thickness=2),
            )
        else:
            self._lost += 1
            if self._lost >= LOST_FRAMES or not self._have_hand:
                self.point_filter.reset()
                self._stable_gesture = Gesture.NONE
                self._candidate = None
                self._candidate_count = 0
                self._have_hand = False
            if self._have_hand and self._lost < LOST_FRAMES:
                # brief occlusion: keep last known position, gesture NONE
                if self.last_frame is not None:
                    hand_frame = HandFrame(
                        gesture=Gesture.NONE,
                        index=self.last_frame.index,
                        middle=self.last_frame.middle,
                    )
            elif self._have_hand:
                self._have_hand = False

        return hand_frame, annotated

    def close(self):
        self.hands.close()
