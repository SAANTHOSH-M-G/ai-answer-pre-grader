"""Central configuration, read from environment variables (or a .env file)."""

import os

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv is optional
    pass


def _bool(name, default=False):
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _float(name, default):
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return float(default)


# ---- Ollama / LLM -------------------------------------------------------
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/chat")
MODEL = os.getenv("OLLAMA_MODEL", "qwen3:8b")
OLLAMA_TIMEOUT = _float("OLLAMA_TIMEOUT", 180)
LLM_RETRIES = int(_float("LLM_RETRIES", 2))

# ---- Review thresholds --------------------------------------------------
# Below these, a question is always flagged for manual teacher review.
GRADING_REVIEW_THRESHOLD = _float("GRADING_REVIEW_THRESHOLD", 0.70)
PARSER_REVIEW_THRESHOLD = _float("PARSER_REVIEW_THRESHOLD", 0.70)
# EasyOCR confidences on handwriting are usually lower than LLM confidences,
# so this default is deliberately lower. Tune it on your own scans.
OCR_REVIEW_THRESHOLD = _float("OCR_REVIEW_THRESHOLD", 0.50)

# ---- OCR ----------------------------------------------------------------
OCR_GPU = _bool("OCR_GPU", False)
OCR_PREPROCESS = _bool("OCR_PREPROCESS", True)

# ---- Server -------------------------------------------------------------
FLASK_DEBUG = _bool("FLASK_DEBUG", False)
HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(_float("PORT", 5000))
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS", "http://127.0.0.1:5500,http://localhost:5500"
    ).split(",")
    if origin.strip()
]

# ---- Uploads ------------------------------------------------------------
MAX_UPLOAD_MB = _float("MAX_UPLOAD_MB", 15)
ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "bmp", "tif", "tiff"}
# Student scans are deleted after OCR unless this is turned on.
KEEP_UPLOADS = _bool("KEEP_UPLOADS", False)
UPLOAD_FOLDER = os.getenv(
    "UPLOAD_FOLDER",
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "uploads"
    ),
)
