"""Manual check against a real image and a running Ollama model.

Run from the repository root:  python scripts/manual_ocr.py
Needs scripts/sample_answer.jpg (not committed, as it may contain student data).
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "backend"))

from ocr import extract_text

image_path = os.path.join(HERE, "sample_answer.jpg")

text, confidence = extract_text(image_path)

print("\n========== OCR RESULT ==========\n")

print("Extracted Text:")
print(text)

print("\nOCR Confidence:")
print(f"{confidence * 100:.1f}%")
