# Math-Hand

A contactless mathematical whiteboard: draw with your index finger in front
of a webcam, select/erase with gestures, and (optionally) convert handwriting
to LaTeX.

## Setup

```bash
pip install -r requirements.txt
python main.py            # camera 0
python main.py 1          # camera 1
```

Mouse works too — left-drag draws, right/middle-drag pans, wheel zooms — so
the app is fully usable without a camera (click **Camera** to toggle).

## Gestures

| Gesture | Action |
|---|---|
| Index finger only | Draw (uses current tool; eraser tool erases) |
| Thumb + index pinch | Click toolbar buttons; on canvas, toggle-select a stroke |
| Index + middle fingers | Pan canvas; spread/pinch distance zooms |
| Open palm | Pause / lift pen |
| Fist / no hand | Idle |

`Delete` removes selected strokes. `Ctrl+Z` / `Ctrl+Y` undo/redo.

## Math recognition (optional)

Select strokes (pinch on them), then click **Recognize**. Requires:

```bash
pip install -r requirements-math.txt
```

First use downloads the LaTeX-OCR model (~500 MB). Result is copied to the
clipboard.

## Architecture

```
airmath/
  hands.py        MediaPipe tracking + gesture state machine (hysteresis)
  filters.py      One Euro filter for jitter-free fingertip position
  model.py        Vector strokes + undo/redo command ops
  view.py         Canvas widget (pan/zoom, grid, selection, cursor)
  worker.py       Camera/tracking QThread
  main_window.py  Toolbar, gestures wiring, shortcuts, dialogs
  io_utils.py     JSON save/load, PNG grab, SVG export
  recognition.py  Optional pix2tex-style handwriting -> LaTeX
```

## Roadmap

- [x] Webcam + hand tracking, gesture drawing, eraser, undo/redo
- [x] Vector strokes, save/load, PNG/SVG export
- [x] Optional LaTeX recognition via LaTeX-OCR model
- [ ] Custom stroke-based math recognizer (CROHME-style) instead of image OCR
- [ ] SymPy evaluation of recognized expressions
- [ ] Calibration of drawing region, multi-monitor support
