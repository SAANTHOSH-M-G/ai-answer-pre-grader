"""Background worker: grades queued submissions one at a time.

One worker keeps the GPU from being overloaded. The queue lives in the
database, so nothing is lost if the server restarts.
"""

import threading
import time
import traceback

import db
import pipeline

_wake = threading.Event()
_thread = None
_stop = threading.Event()


def notify():
    """Wake the worker after new submissions are queued."""
    _wake.set()


def _next_submission_id():
    row = db.query_one(
        "SELECT id FROM submissions WHERE status = ? ORDER BY id LIMIT 1",
        (pipeline.QUEUED,),
    )
    return row["id"] if row else None


def _loop():
    # Anything left "processing" by a crash or restart goes back in the queue.
    db.execute(
        "UPDATE submissions SET status = ?, updated_at = ? WHERE status = ?",
        (pipeline.QUEUED, db.now(), pipeline.PROCESSING),
    )
    while not _stop.is_set():
        try:
            submission_id = _next_submission_id()
            if submission_id is None:
                _wake.wait(timeout=5)
                _wake.clear()
                continue
            pipeline.process_submission(submission_id)
        except Exception:  # noqa: BLE001 - keep the worker alive
            traceback.print_exc()
            time.sleep(2)


def start():
    global _thread
    if _thread is not None and _thread.is_alive():
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="grading-worker", daemon=True)
    _thread.start()


def stop():
    _stop.set()
    _wake.set()


def queue_position(submission_id):
    """1-based position in the queue, or None if not queued."""
    row = db.query_one(
        "SELECT COUNT(*) AS ahead FROM submissions WHERE status = ? AND id < ?",
        (pipeline.QUEUED, submission_id),
    )
    processing = db.query_one(
        "SELECT COUNT(*) AS n FROM submissions WHERE status = ?", (pipeline.PROCESSING,)
    )
    return row["ahead"] + processing["n"] + 1
