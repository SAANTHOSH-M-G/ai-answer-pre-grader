"""AI Answer Pre-Grader: web API + frontend, for one teacher or a whole college."""

import csv
import io
import os
import traceback
from datetime import timedelta

import requests
from flask import Flask, Response, jsonify, request, send_file, send_from_directory
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

import auth
import config
import db
import documents
import pipeline
import worker
from llm import LLMError, question_number, to_float


class BadRequest(ValueError):
    """Invalid input from the client (returned as HTTP 400)."""


class NotFound(LookupError):
    """Missing, or belongs to someone else (returned as HTTP 404)."""


class Conflict(RuntimeError):
    """Not allowed in the current state (returned as HTTP 409)."""


LIMITS = {"title": 150, "subject": 100, "question": 5000, "answer_key": 10000,
          "rubric": 5000, "student_name": 120, "student_id": 60, "comment": 4000}
MAX_QUESTIONS = 50


# ============================================================ helpers

def ok(payload=None, status=200):
    body = {"success": True}
    body.update(payload or {})
    return jsonify(body), status


def error_response(message, status):
    return jsonify({"success": False, "error": message}), status


def json_body():
    if request.mimetype != "application/json":
        raise BadRequest("Expected a JSON request.")
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise BadRequest("The request body is not valid JSON.")
    return data


def text_field(data, key, required=False, limit_key=None):
    value = str(data.get(key) or "").strip()
    limit = LIMITS.get(limit_key or key, 1000)
    if required and not value:
        raise BadRequest(f"{key.replace('_', ' ').capitalize()} is required.")
    if len(value) > limit:
        raise BadRequest(f"{key.replace('_', ' ').capitalize()} is too long (max {limit} characters).")
    return value


def validate_questions(questions):
    if not isinstance(questions, list) or not questions:
        raise BadRequest("At least one question is required.")
    if len(questions) > MAX_QUESTIONS:
        raise BadRequest(f"An exam can have at most {MAX_QUESTIONS} questions.")

    seen, cleaned = set(), []
    for index, q in enumerate(questions, start=1):
        if not isinstance(q, dict):
            raise BadRequest(f"Question {index} is not valid.")
        number = question_number(q.get("number"))
        if number is None or number < 1:
            raise BadRequest(f"Question {index} has no valid number.")
        if number in seen:
            raise BadRequest(f"Question number {number} is used twice.")
        seen.add(number)

        item = {"number": number}
        for key in ("question", "answer_key", "rubric"):
            try:
                item[key] = text_field(q, key, required=True)
            except BadRequest as exc:
                raise BadRequest(f"Question {number}: {exc}") from None
        max_marks = to_float(q.get("max_marks"), default=0.0)
        if not 0 < max_marks <= 1000:
            raise BadRequest(f"Question {number} needs maximum marks between 0 and 1000.")
        item["max_marks"] = max_marks
        cleaned.append(item)
    return sorted(cleaned, key=lambda x: x["number"])


def user():
    return auth.current_user()


def get_exam(exam_id):
    exam = db.query_one("SELECT * FROM exams WHERE id = ?", (exam_id,))
    if exam is None or (user()["role"] != "admin" and exam["owner_id"] != user()["id"]):
        raise NotFound("Exam not found.")
    return exam


def get_submission(submission_id):
    sub = db.query_one("SELECT * FROM submissions WHERE id = ?", (submission_id,))
    if sub is None:
        raise NotFound("Submission not found.")
    get_exam(sub["exam_id"])  # permission check
    return sub


def exam_summary(exam):
    counts = {row["status"]: row["n"] for row in db.query(
        "SELECT status, COUNT(*) AS n FROM submissions WHERE exam_id = ? GROUP BY status",
        (exam["id"],),
    )}
    totals = db.query_one(
        "SELECT COUNT(*) AS n, COALESCE(SUM(max_marks), 0) AS max_total FROM questions WHERE exam_id = ?",
        (exam["id"],),
    )
    owner = db.query_one("SELECT display_name FROM users WHERE id = ?", (exam["owner_id"],))
    return {
        "id": exam["id"], "title": exam["title"], "subject": exam["subject"],
        "owner_id": exam["owner_id"], "owner_name": owner["display_name"] if owner else "",
        "created_at": exam["created_at"], "updated_at": exam["updated_at"],
        "question_count": totals["n"], "max_total": totals["max_total"],
        "submission_counts": counts, "submission_total": sum(counts.values()),
    }


def answer_final(answer):
    return answer["teacher_score"] if answer["teacher_score"] is not None else answer["ai_score"]


def submission_detail(sub, with_answers=True):
    data = {k: sub[k] for k in (
        "id", "exam_id", "student_name", "student_id", "status", "error", "page_count",
        "ocr_engine", "ocr_confidence", "ai_total", "final_total", "teacher_comment",
        "finalized_at", "created_at", "updated_at")}
    if sub["finalized_by"]:
        finalizer = db.query_one("SELECT display_name FROM users WHERE id = ?", (sub["finalized_by"],))
        data["finalized_by"] = finalizer["display_name"] if finalizer else ""
    if sub["status"] == pipeline.QUEUED:
        data["queue_position"] = worker.queue_position(sub["id"])

    answers = db.query(
        "SELECT * FROM answers WHERE submission_id = ? ORDER BY question_number", (sub["id"],)
    )
    data["current_total"] = sum(answer_final(a) for a in answers) if answers else None
    data["review_count"] = sum(1 for a in answers if a["manual_review"])

    if with_answers:
        data["ocr_text"] = sub["ocr_text"]
        data["answers"] = [{
            "question_number": a["question_number"],
            "answer": a["answer"],
            "original_text": a["original_text"],
            "repairs": db.loads(a["repairs"], []),
            "flags": db.loads(a["flags"], []),
            "parser_confidence": a["parser_confidence"],
            "grading": db.loads(a["grading"], {}),
            "ai_score": a["ai_score"],
            "max_marks": a["max_marks"],
            "manual_review": bool(a["manual_review"]),
            "teacher_criteria": db.loads(a["teacher_criteria"], None),
            "teacher_score": a["teacher_score"],
            "final_score": answer_final(a),
        } for a in answers]
    return data


def ollama_status():
    base = config.OLLAMA_URL.split("/api/")[0]
    try:
        response = requests.get(f"{base}/api/tags", timeout=2)
        response.raise_for_status()
        names = [m.get("name") for m in response.json().get("models", [])]
        return {"reachable": True, "models": names,
                "model_installed": config.MODEL in names,
                "vision_model_installed": config.VISION_MODEL in names}
    except (requests.RequestException, ValueError):
        return {"reachable": False, "models": [], "model_installed": False,
                "vision_model_installed": False}


# ============================================================ app factory

def create_app(start_worker=None):
    app = Flask(__name__, static_folder=None)
    app.config.update(
        SECRET_KEY=auth.load_secret_key(),
        MAX_CONTENT_LENGTH=int(config.MAX_UPLOAD_MB * 1024 * 1024),
        SESSION_COOKIE_NAME="pregrader_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=config.SESSION_COOKIE_SECURE,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=config.SESSION_HOURS),
    )

    os.makedirs(config.SCANS_DIR, exist_ok=True)
    db.init_db()

    if start_worker if start_worker is not None else config.START_WORKER:
        worker.start()

    # -------------------------------------------------- errors & headers

    @app.errorhandler(Exception)
    def handle_exception(exc):
        if isinstance(exc, (BadRequest, auth.AuthError, documents.DocumentError)):
            return error_response(str(exc), 400)
        if isinstance(exc, NotFound):
            return error_response(str(exc), 404)
        if isinstance(exc, Conflict):
            return error_response(str(exc), 409)
        if isinstance(exc, LLMError):
            return error_response(str(exc), 502)
        if isinstance(exc, RequestEntityTooLarge):
            return error_response(f"Upload is larger than {config.MAX_UPLOAD_MB:g} MB in total.", 413)
        if isinstance(exc, HTTPException):
            if request.path.startswith("/api/"):
                return error_response(exc.description, exc.code)
            return exc
        traceback.print_exc()
        return error_response("Unexpected server error. Check the server window for details.", 500)

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' blob: data:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        )
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.teardown_appcontext
    def close_db(_exc):
        # Keep connections per thread; nothing to do per request.
        return None

    # -------------------------------------------------- frontend

    @app.route("/")
    def index():
        return send_from_directory(config.FRONTEND_DIR, "index.html")

    @app.route("/<path:filename>")
    def frontend_files(filename):
        if filename.startswith("api/"):
            raise NotFound("Not found.")
        return send_from_directory(config.FRONTEND_DIR, filename)

    # -------------------------------------------------- setup & login

    @app.get("/api/health")
    def health():
        return ok({"status": "running"})

    @app.get("/api/setup")
    def setup_status():
        return ok({"needed": auth.user_count() == 0})

    @app.post("/api/setup")
    def setup():
        if auth.user_count() > 0:
            raise Conflict("Setup is already complete. Please sign in.")
        data = json_body()
        user_id = auth.create_user(data.get("username"), data.get("display_name"),
                                   data.get("password"), role="admin")
        new_user = db.query_one("SELECT * FROM users WHERE id = ?", (user_id,))
        auth.login_session(new_user)
        db.audit(user_id, "setup", "created first admin")
        return ok({"user": auth.public_user(new_user), "csrf": auth.csrf_token()}, 201)

    @app.post("/api/login")
    def login():
        data = json_body()
        username = str(data.get("username") or "").strip()
        if auth.is_locked(username):
            return error_response(
                f"Too many failed attempts. Try again in {config.LOGIN_LOCK_MINUTES:g} minutes.", 429)
        found = auth.authenticate(username, str(data.get("password") or ""))
        if found is None:
            auth.record_failure(username)
            return error_response("Wrong username or password.", 401)
        auth.clear_failures(username)
        auth.login_session(found)
        db.audit(found["id"], "login")
        return ok({"user": auth.public_user(found), "csrf": auth.csrf_token()})

    @app.post("/api/logout")
    def logout():
        auth.logout_session()
        return ok()

    @app.get("/api/me")
    def me():
        current = auth.current_user()
        if current is None:
            return ok({"user": None, "csrf": None})
        return ok({"user": auth.public_user(current), "csrf": auth.csrf_token()})

    @app.post("/api/account/password")
    @auth.login_required
    def change_password():
        data = json_body()
        if auth.authenticate(user()["username"], str(data.get("current_password") or "")) is None:
            raise BadRequest("Your current password is wrong.")
        auth.set_password(user()["id"], data.get("new_password"))
        db.audit(user()["id"], "password_changed")
        return ok()

    # -------------------------------------------------- system status

    @app.get("/api/status")
    @auth.login_required
    def status():
        queue = {row["status"]: row["n"] for row in db.query(
            "SELECT status, COUNT(*) AS n FROM submissions WHERE status IN (?, ?) GROUP BY status",
            pipeline.ACTIVE,
        )}
        return ok({
            "ollama": ollama_status(),
            "model": config.MODEL,
            "vision_model": config.VISION_MODEL,
            "ocr_engine": config.OCR_ENGINE,
            "queue": {"queued": queue.get(pipeline.QUEUED, 0),
                      "processing": queue.get(pipeline.PROCESSING, 0)},
        })

    # -------------------------------------------------- users (admin)

    @app.get("/api/users")
    @auth.admin_required
    def list_users():
        rows = db.query("SELECT * FROM users ORDER BY role, display_name")
        return ok({"users": [auth.public_user(r) for r in rows]})

    @app.post("/api/users")
    @auth.admin_required
    def create_user():
        data = json_body()
        user_id = auth.create_user(data.get("username"), data.get("display_name"),
                                   data.get("password"), data.get("role") or "teacher")
        db.audit(user()["id"], "user_created", data.get("username"))
        return ok({"user": auth.public_user(db.query_one("SELECT * FROM users WHERE id = ?", (user_id,)))}, 201)

    @app.patch("/api/users/<int:user_id>")
    @auth.admin_required
    def update_user(user_id):
        data = json_body()
        target = db.query_one("SELECT * FROM users WHERE id = ?", (user_id,))
        if target is None:
            raise NotFound("User not found.")

        def other_active_admins():
            return db.query_one(
                "SELECT COUNT(*) AS n FROM users WHERE role = 'admin' AND active = 1 AND id != ?",
                (user_id,))["n"]

        if "display_name" in data:
            name = text_field(data, "display_name", required=True, limit_key="student_name")
            db.execute("UPDATE users SET display_name = ? WHERE id = ?", (name, user_id))
        if "role" in data:
            role = data.get("role")
            if role not in {"admin", "teacher"}:
                raise BadRequest("Role must be admin or teacher.")
            if target["role"] == "admin" and role != "admin" and other_active_admins() == 0:
                raise Conflict("There must always be at least one active administrator.")
            db.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
        if "active" in data:
            active = bool(data.get("active"))
            if not active and user_id == user()["id"]:
                raise Conflict("You can't deactivate your own account.")
            if not active and target["role"] == "admin" and other_active_admins() == 0:
                raise Conflict("There must always be at least one active administrator.")
            db.execute("UPDATE users SET active = ? WHERE id = ?", (1 if active else 0, user_id))
        if data.get("password"):
            auth.set_password(user_id, data.get("password"))

        db.audit(user()["id"], "user_updated", f"{target['username']}: {sorted(k for k in data if k != 'password')}"
                 + (" +password" if data.get("password") else ""))
        return ok({"user": auth.public_user(db.query_one("SELECT * FROM users WHERE id = ?", (user_id,)))})

    # -------------------------------------------------- exams

    @app.get("/api/exams")
    @auth.login_required
    def list_exams():
        if user()["role"] == "admin" and request.args.get("all") == "1":
            rows = db.query("SELECT * FROM exams ORDER BY updated_at DESC")
        else:
            rows = db.query("SELECT * FROM exams WHERE owner_id = ? ORDER BY updated_at DESC",
                            (user()["id"],))
        return ok({"exams": [exam_summary(r) for r in rows]})

    def save_questions(exam_id, questions):
        conn = db.connect()
        conn.execute("DELETE FROM questions WHERE exam_id = ?", (exam_id,))
        conn.executemany(
            "INSERT INTO questions (exam_id, number, question, answer_key, rubric, max_marks) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [(exam_id, q["number"], q["question"], q["answer_key"], q["rubric"], q["max_marks"])
             for q in questions],
        )
        conn.commit()

    @app.post("/api/exams")
    @auth.login_required
    def create_exam():
        data = json_body()
        title = text_field(data, "title", required=True)
        subject = text_field(data, "subject")
        questions = validate_questions(data.get("questions"))
        exam_id = db.execute(
            "INSERT INTO exams (owner_id, title, subject, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (user()["id"], title, subject, db.now(), db.now()),
        )
        save_questions(exam_id, questions)
        db.audit(user()["id"], "exam_created", f"{exam_id}: {title}")
        return ok({"exam": exam_summary(get_exam(exam_id))}, 201)

    @app.get("/api/exams/<int:exam_id>")
    @auth.login_required
    def read_exam(exam_id):
        exam = get_exam(exam_id)
        data = exam_summary(exam)
        data["questions"] = pipeline.exam_questions(exam_id)
        return ok({"exam": data})

    @app.put("/api/exams/<int:exam_id>")
    @auth.login_required
    def update_exam(exam_id):
        exam = get_exam(exam_id)
        data = json_body()
        title = text_field(data, "title", required=True)
        subject = text_field(data, "subject")
        questions = validate_questions(data.get("questions"))
        active = db.query_one(
            "SELECT COUNT(*) AS n FROM submissions WHERE exam_id = ? AND status IN (?, ?)",
            (exam_id, *pipeline.ACTIVE))["n"]
        if active:
            raise Conflict("Wait until grading in progress has finished before editing questions.")
        db.execute("UPDATE exams SET title = ?, subject = ?, updated_at = ? WHERE id = ?",
                   (title, subject, db.now(), exam_id))
        save_questions(exam_id, questions)
        db.audit(user()["id"], "exam_updated", f"{exam_id}: {title}")
        return ok({"exam": exam_summary(get_exam(exam["id"]))})

    @app.delete("/api/exams/<int:exam_id>")
    @auth.login_required
    def delete_exam(exam_id):
        exam = get_exam(exam_id)
        subs = db.query("SELECT id FROM submissions WHERE exam_id = ?", (exam_id,))
        db.execute("DELETE FROM exams WHERE id = ?", (exam_id,))
        for s in subs:
            documents.delete_submission_files(s["id"])
        db.audit(user()["id"], "exam_deleted", f"{exam_id}: {exam['title']}")
        return ok()

    @app.post("/api/exams/<int:exam_id>/regrade")
    @auth.login_required
    def regrade_exam(exam_id):
        get_exam(exam_id)
        data = request.get_json(silent=True) or {}
        statuses = [pipeline.REVIEW, pipeline.GRADED, pipeline.ERROR]
        if data.get("include_finalized"):
            statuses.append(pipeline.FINALIZED)
        marks = ",".join("?" * len(statuses))
        rows = db.query(f"SELECT id FROM submissions WHERE exam_id = ? AND status IN ({marks})",
                        (exam_id, *statuses))
        for row in rows:
            db.execute("UPDATE submissions SET status = ?, updated_at = ? WHERE id = ?",
                       (pipeline.QUEUED, db.now(), row["id"]))
        worker.notify()
        db.audit(user()["id"], "exam_regrade", f"{exam_id}: {len(rows)} submissions")
        return ok({"queued": len(rows)})

    # -------------------------------------------------- submissions

    @app.get("/api/exams/<int:exam_id>/submissions")
    @auth.login_required
    def list_submissions(exam_id):
        get_exam(exam_id)
        rows = db.query("SELECT * FROM submissions WHERE exam_id = ? ORDER BY student_name COLLATE NOCASE, id",
                        (exam_id,))
        return ok({"submissions": [submission_detail(r, with_answers=False) for r in rows]})

    def create_submission(exam_id, student_name, student_id, files):
        pages = documents.to_pages(files)
        sub_id = db.execute(
            "INSERT INTO submissions (exam_id, student_name, student_id, status, created_by, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (exam_id, student_name, student_id, pipeline.QUEUED, user()["id"], db.now(), db.now()),
        )
        try:
            count = documents.save_pages(sub_id, pages)
        except Exception:
            db.execute("DELETE FROM submissions WHERE id = ?", (sub_id,))
            documents.delete_submission_files(sub_id)
            raise
        db.execute("UPDATE submissions SET page_count = ? WHERE id = ?", (count, sub_id))
        return sub_id

    def name_from_filename(filename):
        stem = os.path.splitext(os.path.basename(filename or ""))[0]
        name = " ".join(stem.replace("_", " ").replace("-", " ").split())
        return name[: LIMITS["student_name"]] or "Unnamed student"

    @app.post("/api/exams/<int:exam_id>/submissions")
    @auth.login_required
    def upload_submissions(exam_id):
        get_exam(exam_id)
        if not pipeline.exam_questions(exam_id):
            raise BadRequest("Add questions to this exam before uploading answer sheets.")
        uploads = request.files.getlist("files")
        if not uploads or all(not f.filename for f in uploads):
            raise BadRequest("Choose at least one answer-sheet file.")
        mode = request.form.get("mode", "single")

        created, errors = [], []
        if mode == "batch":
            # Each file is one student, named after the file.
            for upload in uploads:
                try:
                    sub_id = create_submission(exam_id, name_from_filename(upload.filename), "",
                                               [(upload.filename, upload.read())])
                    created.append(sub_id)
                except documents.DocumentError as exc:
                    errors.append(str(exc))
        else:
            student_name = text_field(request.form, "student_name", required=True)
            student_id = text_field(request.form, "student_id")
            files = [(u.filename, u.read()) for u in uploads if u.filename]
            created.append(create_submission(exam_id, student_name, student_id, files))

        if not created:
            raise BadRequest(" ".join(errors) or "No answer sheets could be read.")
        db.execute("UPDATE exams SET updated_at = ? WHERE id = ?", (db.now(), exam_id))
        db.audit(user()["id"], "submissions_uploaded", f"exam {exam_id}: {len(created)}")
        worker.notify()
        return ok({"created": created, "errors": errors}, 201)

    @app.get("/api/submissions/<int:submission_id>")
    @auth.login_required
    def read_submission(submission_id):
        sub = get_submission(submission_id)
        data = submission_detail(sub)
        data["questions"] = pipeline.exam_questions(sub["exam_id"])
        exam = db.query_one("SELECT title FROM exams WHERE id = ?", (sub["exam_id"],))
        data["exam_title"] = exam["title"]
        ids = [r["id"] for r in db.query(
            "SELECT id FROM submissions WHERE exam_id = ? ORDER BY student_name COLLATE NOCASE, id",
            (sub["exam_id"],))]
        position = ids.index(sub["id"])
        data["previous_id"] = ids[position - 1] if position > 0 else None
        data["next_id"] = ids[position + 1] if position + 1 < len(ids) else None
        return ok({"submission": data})

    @app.get("/api/submissions/<int:submission_id>/pages/<int:page>")
    @auth.login_required
    def submission_page(submission_id, page):
        sub = get_submission(submission_id)
        if not 1 <= page <= sub["page_count"]:
            raise NotFound("Page not found.")
        path = documents.page_path(submission_id, page)
        if not os.path.exists(path):
            raise NotFound("Page image is no longer stored.")
        response = send_file(path, mimetype="image/png", max_age=0)
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.patch("/api/submissions/<int:submission_id>")
    @auth.login_required
    def rename_submission(submission_id):
        get_submission(submission_id)
        data = json_body()
        name = text_field(data, "student_name", required=True)
        sid = text_field(data, "student_id")
        db.execute("UPDATE submissions SET student_name = ?, student_id = ?, updated_at = ? WHERE id = ?",
                   (name, sid, db.now(), submission_id))
        return ok()

    @app.post("/api/submissions/<int:submission_id>/regrade")
    @auth.login_required
    def regrade_submission(submission_id):
        sub = get_submission(submission_id)
        if sub["status"] in pipeline.ACTIVE:
            raise Conflict("This answer sheet is already being graded.")
        db.execute("UPDATE submissions SET status = ?, updated_at = ? WHERE id = ?",
                   (pipeline.QUEUED, db.now(), submission_id))
        worker.notify()
        db.audit(user()["id"], "submission_regrade", submission_id)
        return ok()

    @app.delete("/api/submissions/<int:submission_id>")
    @auth.login_required
    def delete_submission(submission_id):
        sub = get_submission(submission_id)
        if sub["status"] == pipeline.PROCESSING:
            raise Conflict("Wait until this answer sheet has finished grading.")
        db.execute("DELETE FROM submissions WHERE id = ?", (submission_id,))
        documents.delete_submission_files(submission_id)
        db.audit(user()["id"], "submission_deleted", f"{submission_id}: {sub['student_name']}")
        return ok()

    @app.put("/api/submissions/<int:submission_id>/review")
    @auth.login_required
    def review_submission(submission_id):
        sub = get_submission(submission_id)
        if sub["status"] in pipeline.ACTIVE + (pipeline.ERROR,):
            raise Conflict("This answer sheet has no AI results to review yet.")
        data = json_body()
        action = data.get("action", "save")
        if action not in {"save", "finalize", "reopen"}:
            raise BadRequest("Unknown review action.")

        answers = {a["question_number"]: a for a in db.query(
            "SELECT * FROM answers WHERE submission_id = ?", (submission_id,))}

        for item in data.get("answers") or []:
            if not isinstance(item, dict):
                continue
            number = question_number(item.get("question_number"))
            row = answers.get(number)
            if row is None:
                continue
            max_marks = float(row["max_marks"])
            criteria = db.loads(row["grading"], {}).get("criteria") or []
            marks = item.get("criteria_marks")
            teacher_criteria, teacher_score = None, None

            if isinstance(marks, list) and criteria and len(marks) == len(criteria):
                teacher_criteria = []
                for value, criterion in zip(marks, criteria):
                    limit = float(criterion.get("max_marks") or 0)
                    mark = to_float(value, default=None)
                    if mark is None:
                        raise BadRequest(f"Q{number}: every criterion needs a mark.")
                    teacher_criteria.append(max(0.0, min(limit, mark)))
                teacher_score = min(max_marks, sum(teacher_criteria))
            elif item.get("score") is not None:
                score = to_float(item.get("score"), default=None)
                if score is None:
                    raise BadRequest(f"Q{number}: the mark must be a number.")
                teacher_score = max(0.0, min(max_marks, score))

            # An override equal to the AI's own marks is not an override.
            if teacher_criteria is not None and all(
                abs(t - float(c.get("awarded_marks") or 0)) < 1e-9 for t, c in zip(teacher_criteria, criteria)
            ):
                teacher_criteria, teacher_score = None, None

            db.execute("UPDATE answers SET teacher_criteria = ?, teacher_score = ? WHERE id = ?",
                       (db.dumps(teacher_criteria) if teacher_criteria is not None else None,
                        teacher_score, row["id"]))

        comment = text_field(data, "teacher_comment", limit_key="comment") if "teacher_comment" in data \
            else sub["teacher_comment"]
        fresh = db.query("SELECT * FROM answers WHERE submission_id = ?", (submission_id,))
        total = sum(answer_final(a) for a in fresh)

        if action == "finalize":
            db.execute(
                "UPDATE submissions SET status = ?, final_total = ?, teacher_comment = ?, finalized_by = ?, "
                "finalized_at = ?, updated_at = ? WHERE id = ?",
                (pipeline.FINALIZED, total, comment, user()["id"], db.now(), db.now(), submission_id))
            db.audit(user()["id"], "submission_finalized", f"{submission_id}: {total}")
        elif action == "reopen":
            status = pipeline.REVIEW if any(a["manual_review"] for a in fresh) else pipeline.GRADED
            db.execute(
                "UPDATE submissions SET status = ?, final_total = NULL, finalized_by = NULL, finalized_at = NULL, "
                "teacher_comment = ?, updated_at = ? WHERE id = ?",
                (status, comment, db.now(), submission_id))
            db.audit(user()["id"], "submission_reopened", submission_id)
        else:
            final_total = total if sub["status"] == pipeline.FINALIZED else None
            db.execute("UPDATE submissions SET teacher_comment = ?, final_total = ?, updated_at = ? WHERE id = ?",
                       (comment, final_total, db.now(), submission_id))

        return read_submission(submission_id)

    # -------------------------------------------------- export

    @app.get("/api/exams/<int:exam_id>/export.csv")
    @auth.login_required
    def export_exam(exam_id):
        exam = get_exam(exam_id)
        questions = pipeline.exam_questions(exam_id)
        max_total = sum(q["max_marks"] for q in questions)
        subs = db.query("SELECT * FROM submissions WHERE exam_id = ? ORDER BY student_name COLLATE NOCASE, id",
                        (exam_id,))

        def cell(value):
            text = "" if value is None else str(value)
            return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text

        def num(value):
            return "" if value is None else f"{value:g}"

        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["Student name", "Student ID", "Status"]
                        + [f"Q{q['number']} (/{q['max_marks']:g})" for q in questions]
                        + ["AI total", "Final total", "Maximum", "Percentage",
                           "Questions flagged", "Teacher comment", "Finalized by", "Finalized at"])
        for sub in subs:
            detail = submission_detail(sub)
            by_q = {a["question_number"]: a for a in detail.get("answers", [])}
            total = detail["current_total"]
            writer.writerow(
                [cell(sub["student_name"]), cell(sub["student_id"]), sub["status"]]
                + [num(by_q[q["number"]]["final_score"]) if q["number"] in by_q else "" for q in questions]
                + [num(sub["ai_total"]), num(total), num(max_total),
                   f"{(total / max_total * 100):.1f}" if total is not None and max_total else "",
                   detail["review_count"], cell(sub["teacher_comment"]),
                   cell(detail.get("finalized_by", "")), sub["finalized_at"] or ""])

        safe_title = "".join(ch if ch.isalnum() else "_" for ch in exam["title"])[:60] or "exam"
        db.audit(user()["id"], "exam_exported", exam_id)
        return Response(
            "\ufeff" + out.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{safe_title}_marks.csv"'},
        )

    return app


if __name__ == "__main__":
    # Development server. For real use, run server.py instead.
    create_app().run(host=config.HOST, port=config.PORT, debug=config.FLASK_DEBUG)
