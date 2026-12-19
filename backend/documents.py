"""Turn uploaded answer-sheet files (photos or PDFs) into page images.

Every page is decoded, normalised and re-saved as PNG under
data/scans/<submission_id>/page_<n>.png. Re-encoding means nothing the
client sent is ever served back as-is, and files are named by id only.
"""

import os
import shutil

import config


class DocumentError(ValueError):
    """The uploaded file can't be used as an answer sheet."""


# Very large photos are scaled down; this keeps handwriting readable
# while bounding disk use and model input size.
MAX_STORED_SIDE = 2400


def extension(filename):
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def allowed(filename):
    return extension(filename) in config.ALLOWED_EXTENSIONS


def submission_dir(submission_id):
    return os.path.join(config.SCANS_DIR, str(int(submission_id)))


def page_path(submission_id, page_number):
    return os.path.join(submission_dir(submission_id), f"page_{int(page_number)}.png")


def _decode_image(data, name):
    import cv2
    import numpy as np

    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise DocumentError(f"'{name}' is not a readable image.")
    return image


def _limit_size(image):
    import cv2

    height, width = image.shape[:2]
    longest = max(height, width)
    if longest > MAX_STORED_SIDE:
        scale = MAX_STORED_SIDE / longest
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return image


def _pdf_pages(data, name, limit):
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz  # older PyMuPDF releases
        except ImportError as exc:
            raise DocumentError("PDF support is not installed (pip install pymupdf).") from exc

    import cv2
    import numpy as np

    try:
        document = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:  # noqa: BLE001 - any parse failure is a bad file
        raise DocumentError(f"'{name}' is not a readable PDF.") from exc

    if document.needs_pass:
        raise DocumentError(f"'{name}' is password-protected.")
    if document.page_count > limit:
        raise DocumentError(
            f"'{name}' has {document.page_count} pages; the limit is "
            f"{config.MAX_PAGES_PER_STUDENT} pages per student."
        )

    pages = []
    zoom = config.PDF_DPI / 72
    for page in document:
        pixmap = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        array = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(
            pixmap.height, pixmap.width, pixmap.n
        )
        pages.append(cv2.cvtColor(array, cv2.COLOR_RGB2BGR))
    document.close()
    return pages


def to_pages(files):
    """Decode [(filename, bytes), ...] into a list of BGR page images."""
    pages = []
    for name, data in files:
        if not allowed(name):
            raise DocumentError(
                f"'{name}' is not supported. Use images ("
                + ", ".join(sorted(config.IMAGE_EXTENSIONS))
                + ") or PDF."
            )
        if len(data) > config.MAX_FILE_MB * 1024 * 1024:
            raise DocumentError(f"'{name}' is larger than {config.MAX_FILE_MB:g} MB.")
        if not data:
            raise DocumentError(f"'{name}' is empty.")

        remaining = config.MAX_PAGES_PER_STUDENT - len(pages)
        if extension(name) == "pdf":
            pages.extend(_pdf_pages(data, name, remaining))
        else:
            pages.append(_decode_image(data, name))

        if len(pages) > config.MAX_PAGES_PER_STUDENT:
            raise DocumentError(
                f"More than {config.MAX_PAGES_PER_STUDENT} pages for one student."
            )

    if not pages:
        raise DocumentError("No answer-sheet pages were uploaded.")
    return [_limit_size(page) for page in pages]


def save_pages(submission_id, pages):
    import cv2

    folder = submission_dir(submission_id)
    os.makedirs(folder, exist_ok=True)
    for number, image in enumerate(pages, start=1):
        if not cv2.imwrite(page_path(submission_id, number), image):
            raise DocumentError("Could not save the page image.")
    return len(pages)


def page_files(submission_id, page_count):
    return [page_path(submission_id, n) for n in range(1, page_count + 1)]


def delete_submission_files(submission_id):
    shutil.rmtree(submission_dir(submission_id), ignore_errors=True)
