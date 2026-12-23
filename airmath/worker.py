"""Camera + hand-tracking worker running on a QThread."""

import time

import cv2
from PySide6.QtCore import QThread, Signal

from .hands import HandTracker

PREVIEW_WIDTH = 320
PREVIEW_INTERVAL = 0.066  # ~15 fps preview


class VisionWorker(QThread):
    hand_frame = Signal(object)      # HandFrame | None
    preview = Signal(object)         # (jpeg_bytes, w, h) | None
    status = Signal(str)
    failed = Signal(str)

    def __init__(self, camera_index: int = 0, parent=None):
        super().__init__(parent)
        self.camera_index = camera_index
        self._running = True
        self._tracker = HandTracker()

    def stop(self):
        self._running = False
        self.wait(3000)

    def run(self):
        cap = cv2.VideoCapture(self.camera_index, cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap = cv2.VideoCapture(self.camera_index)
        if not cap.isOpened():
            self.failed.emit("Could not open camera")
            return

        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

        fps_t = time.monotonic()
        frames = 0
        fps = 0.0
        last_preview = 0.0

        while self._running:
            ok, frame = cap.read()
            if not ok:
                time.sleep(0.03)
                continue
            frame = cv2.flip(frame, 1)  # mirror like a mirror

            hand, annotated = self._tracker.process(frame)
            self.hand_frame.emit(hand)

            frames += 1
            now = time.monotonic()
            if now - fps_t >= 1.0:
                fps = frames / (now - fps_t)
                frames = 0
                fps_t = now
                self.status.emit(f"{fps:.0f} fps")

            if now - last_preview >= PREVIEW_INTERVAL:
                last_preview = now
                h, w = annotated.shape[:2]
                nw = PREVIEW_WIDTH
                nh = int(h * nw / w)
                small = cv2.resize(annotated, (nw, nh))
                ok_enc, buf = cv2.imencode(".jpg", small,
                                           [cv2.IMWRITE_JPEG_QUALITY, 70])
                if ok_enc:
                    self.preview.emit((bytes(buf), nw, nh))

        cap.release()
        self._tracker.close()
