"""Handwriting OCR with EasyOCR, plus light OpenCV cleanup."""

import config

_reader = None


def get_reader():
    """Load EasyOCR once, on first use (it is slow to start)."""
    global _reader
    if _reader is None:
        import easyocr

        _reader = easyocr.Reader(["en"], gpu=config.OCR_GPU)
    return _reader


def preprocess(image_path):
    """Grayscale, upscale small scans and remove light noise.

    Returns a numpy array EasyOCR can read, or the original path if OpenCV
    is unavailable. Raises ValueError if the file is not a readable image.
    """
    try:
        import cv2
    except ImportError:
        return image_path

    image = cv2.imread(image_path)
    if image is None:
        raise ValueError("The uploaded file is not a readable image.")

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    # Small phone photos read better when enlarged.
    height, width = gray.shape[:2]
    if width < 1600:
        scale = 1600 / width
        gray = cv2.resize(
            gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC
        )

    return cv2.fastNlMeansDenoising(gray, None, h=10)


def extract_text(image_path):
    """Return (text, average_confidence) for an answer-sheet image."""
    source = preprocess(image_path) if config.OCR_PREPROCESS else image_path

    # paragraph=False keeps a confidence for every detected line.
    results = get_reader().readtext(source, paragraph=False)

    text_parts = [detection[1] for detection in results]
    confidences = [float(detection[2]) for detection in results]

    extracted_text = "\n".join(text_parts)
    average_confidence = (
        sum(confidences) / len(confidences) if confidences else 0.0
    )

    return extracted_text, average_confidence
