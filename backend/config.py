"""Central configuration, read from environment variables (or a .env file)."""

import os

try:
    from dotenv import load_dotenv

    load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))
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


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND_DIR = os.path.join(PROJECT_ROOT, "frontend")

# ---- Ollama / LLM -------------------------------------------------------
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/chat")
MODEL = os.getenv("OLLAMA_MODEL", "qwen3.5:9b")
OLLAMA_TIMEOUT = _float("OLLAMA_TIMEOUT", 300)
LLM_RETRIES = int(_float("LLM_RETRIES", 2))
# 16k tokens holds a multi-page answer sheet and fits an 8 GB GPU with a
# 9B model. Lower it if Ollama reports running out of memory.
OLLAMA_NUM_CTX = int(_float("OLLAMA_NUM_CTX", 16384))
OLLAMA_KEEP_ALIVE = os.getenv("OLLAMA_KEEP_ALIVE", "30m")
# Longest reply allowed from the model, in tokens.
OLLAMA_NUM_PREDICT = int(_float("OLLAMA_NUM_PREDICT", 3072))

# ---- Reading handwriting ------------------------------------------------
# "vision": the vision model reads each page (best for handwriting).
# "easyocr": classic OCR only.
# "auto": vision model, falling back to EasyOCR if it fails.
OCR_ENGINE = os.getenv("OCR_ENGINE", "auto").strip().lower()
VISION_MODEL = os.getenv("VISION_MODEL", MODEL)
VISION_MAX_SIDE = int(_float("VISION_MAX_SIDE", 1600))
OCR_GPU = _bool("OCR_GPU", False)
OCR_PREPROCESS = _bool("OCR_PREPROCESS", True)

# ---- Review thresholds --------------------------------------------------
GRADING_REVIEW_THRESHOLD = _float("GRADING_REVIEW_THRESHOLD", 0.70)
PARSER_REVIEW_THRESHOLD = _float("PARSER_REVIEW_THRESHOLD", 0.70)
# Applies to the reading step (vision legibility or EasyOCR confidence).
OCR_REVIEW_THRESHOLD = _float("OCR_REVIEW_THRESHOLD", 0.50)
# Re-check every rubric point that lost marks with a narrow question.
# Makes grading fairer to simply-worded answers; adds ~2 s per point checked.
GRADING_SECOND_CHECK = _bool("GRADING_SECOND_CHECK", True)

# ---- Server -------------------------------------------------------------
HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(_float("PORT", 5000))
FLASK_DEBUG = _bool("FLASK_DEBUG", False)
# Set to true when the app is served over HTTPS.
SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", False)
SESSION_HOURS = _float("SESSION_HOURS", 12)

# ---- Storage ------------------------------------------------------------
DATA_DIR = os.getenv("DATA_DIR", os.path.join(PROJECT_ROOT, "data"))
DB_PATH = os.getenv("DB_PATH", os.path.join(DATA_DIR, "pregrader.db"))
SCANS_DIR = os.path.join(DATA_DIR, "scans")
SECRET_KEY_FILE = os.path.join(DATA_DIR, "secret_key")

# ---- Uploads ------------------------------------------------------------
MAX_UPLOAD_MB = _float("MAX_UPLOAD_MB", 200)   # one request (a batch)
MAX_FILE_MB = _float("MAX_FILE_MB", 25)        # one file
MAX_PAGES_PER_STUDENT = int(_float("MAX_PAGES_PER_STUDENT", 20))
PDF_DPI = int(_float("PDF_DPI", 170))
IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "bmp", "tif", "tiff"}
ALLOWED_EXTENSIONS = IMAGE_EXTENSIONS | {"pdf"}

# ---- Accounts -----------------------------------------------------------
MIN_PASSWORD_LENGTH = int(_float("MIN_PASSWORD_LENGTH", 8))
LOGIN_MAX_FAILURES = int(_float("LOGIN_MAX_FAILURES", 5))
LOGIN_LOCK_MINUTES = _float("LOGIN_LOCK_MINUTES", 10)

# ---- Background worker --------------------------------------------------
# Tests turn this off and run the pipeline directly.
START_WORKER = _bool("START_WORKER", True)
