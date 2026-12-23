"""Handwritten math -> LaTeX recognition.

This is intentionally decoupled from the drawing engine. It renders the
selected strokes to an image and, if the optional `transformers`/`torch`
dependencies are installed, runs the LaTeX-OCR encoder-decoder model
(lukas-blecher/LaTeX-OCR, the pix2tex approach).

Install extras:  pip install -r requirements-math.txt
First run downloads ~500 MB of weights.
"""

_MODEL = None
_PROCESSOR = None
_FAILED = False


def available() -> bool:
    try:
        import transformers  # noqa: F401
        import torch  # noqa: F401
        return True
    except ImportError:
        return False


def _load():
    global _MODEL, _PROCESSOR, _FAILED
    if _MODEL is not None or _FAILED:
        return _MODEL is not None
    try:
        from transformers import (TrOCRProcessor,
                                  VisionEncoderDecoderModel)
        name = "lukas-blecher/LaTeX-OCR"
        _PROCESSOR = TrOCRProcessor.from_pretrained(name)
        _MODEL = VisionEncoderDecoderModel.from_pretrained(name)
        _MODEL.eval()
        return True
    except Exception:
        _FAILED = True
        return False


def recognize_image(pil_image) -> str | None:
    """Recognize a PIL image of handwritten math. Returns LaTeX or None."""
    if not _load():
        return None
    import torch
    pixel_values = _PROCESSOR(images=pil_image, return_tensors="pt").pixel_values
    with torch.no_grad():
        generated = _MODEL.generate(pixel_values, max_length=256)
    return _PROCESSOR.batch_decode(generated, skip_special_tokens=True)[0]


def render_strokes_image(model, stroke_ids, scale: float = 4.0):
    """Render selected strokes to a PIL image (white bg, black ink)."""
    from PIL import Image, ImageDraw

    strokes = [s for s in model.strokes if s.id in set(stroke_ids)]
    if not strokes:
        return None
    xs, ys = [], []
    for s in strokes:
        for x, y in s.points:
            xs.append(x)
            ys.append(y)
    pad = 30.0
    x0, y0 = min(xs) - pad, min(ys) - pad
    w = int((max(xs) - min(xs) + 2 * pad) * scale)
    h = int((max(ys) - min(ys) + 2 * pad) * scale)
    w, h = max(w, 64), max(h, 64)

    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    for s in strokes:
        pts = [((x - x0) * scale, (y - y0) * scale) for x, y in s.points]
        if len(pts) == 1:
            pts.append(pts[0])
        width = max(2, int(s.width * scale * 0.6))
        d.line(pts, fill="black", width=width, joint="curve")
    return img
