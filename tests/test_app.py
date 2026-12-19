"""API tests: accounts, permissions, uploads, grading flow, review, export."""

import os

import pytest

import config
import db
import pipeline
from helpers import QUESTIONS, create_exam, pdf_bytes, png_bytes, stub_pipeline, upload


# ------------------------------------------------------------ setup & login

def test_first_run_setup_then_locked(app_env):
    client = app_env.test_client()
    assert client.get("/api/setup").json["needed"] is True
    r = client.post("/api/setup", json={"username": "admin", "display_name": "A", "password": "adminpass1"})
    assert r.status_code == 201 and r.json["user"]["role"] == "admin"
    again = app_env.test_client().post("/api/setup", json={"username": "x2x", "password": "whateverpw1"})
    assert again.status_code == 409


def test_setup_rejects_weak_password(app_env):
    r = app_env.test_client().post("/api/setup", json={"username": "admin", "password": "short"})
    assert r.status_code == 400 and "8 characters" in r.json["error"]


def test_login_and_lockout(app_env, admin):
    client = app_env.test_client()
    for _ in range(config.LOGIN_MAX_FAILURES):
        assert client.post("/api/login", json={"username": "admin", "password": "nope"}).status_code == 401
    r = client.post("/api/login", json={"username": "admin", "password": "adminpass1"})
    assert r.status_code == 429


def test_me_when_signed_out(app_env):
    r = app_env.test_client().get("/api/me")
    assert r.status_code == 200 and r.json["user"] is None


def test_api_requires_login(app_env):
    assert app_env.test_client().get("/api/exams").status_code == 401


def test_csrf_required_for_changes(admin):
    no_token = admin.client.post("/api/exams", json={"title": "x", "questions": QUESTIONS})
    assert no_token.status_code == 403
    bad_token = admin.client.post("/api/exams", json={"title": "x", "questions": QUESTIONS},
                                  headers={"X-CSRF-Token": "forged"})
    assert bad_token.status_code == 403


def test_json_endpoints_reject_form_posts(admin):
    # A cross-site HTML form can't send JSON; we refuse anything else.
    r = admin.post("/api/exams", data={"title": "x"})
    assert r.status_code == 400


def test_password_change(app_env, make_teacher):
    t = make_teacher()
    assert t.post("/api/account/password", json={"current_password": "wrong", "new_password": "newpass123"}).status_code == 400
    assert t.post("/api/account/password", json={"current_password": "teacherpass1", "new_password": "newpass123"}).status_code == 200
    login = app_env.test_client().post("/api/login", json={"username": "teacher1", "password": "newpass123"})
    assert login.status_code == 200


# ------------------------------------------------------------ admin rules

def test_teacher_cannot_manage_users(make_teacher):
    t = make_teacher()
    assert t.get("/api/users").status_code == 403
    assert t.post("/api/users", json={"username": "evil", "password": "evilpass1"}).status_code == 403


def test_admin_cannot_lock_themselves_out(admin):
    me = admin.get("/api/me").json["user"]["id"]
    assert admin.patch(f"/api/users/{me}", json={"active": False}).status_code == 409
    assert admin.patch(f"/api/users/{me}", json={"role": "teacher"}).status_code == 409


def test_disabled_teacher_is_signed_out(admin, make_teacher):
    t = make_teacher()
    uid = t.get("/api/me").json["user"]["id"]
    assert admin.patch(f"/api/users/{uid}", json={"active": False}).status_code == 200
    assert t.get("/api/exams").status_code == 401


def test_duplicate_username_rejected(admin):
    body = {"username": "Admin", "display_name": "x", "password": "whatever12"}
    assert admin.post("/api/users", json=body).status_code == 400


# ------------------------------------------------------------ isolation

def test_teachers_only_see_their_own_exams(app_env, admin, make_teacher, monkeypatch):
    a = make_teacher("alice")
    b = make_teacher("bobby")
    exam = create_exam(a)
    sub = upload(a, exam, [("Ravi.png", png_bytes())]).json["created"][0]

    for url in (f"/api/exams/{exam}", f"/api/exams/{exam}/submissions", f"/api/submissions/{sub}",
                f"/api/submissions/{sub}/pages/1", f"/api/exams/{exam}/export.csv"):
        assert b.get(url).status_code == 404, url
    assert b.delete(f"/api/exams/{exam}").status_code == 404
    assert b.put(f"/api/submissions/{sub}/review", json={"action": "finalize"}).status_code == 404
    assert b.get("/api/exams").json["exams"] == []

    # The administrator can see everything.
    assert admin.get(f"/api/exams/{exam}").status_code == 200
    assert len(admin.get("/api/exams?all=1").json["exams"]) == 1


# ------------------------------------------------------------ exams

@pytest.mark.parametrize("change, message", [
    ({"title": ""}, "Title is required"),
    ({"questions": []}, "At least one question"),
    ({"questions": [dict(QUESTIONS[0], max_marks=0)]}, "maximum marks"),
    ({"questions": [QUESTIONS[0], QUESTIONS[0]]}, "used twice"),
    ({"questions": [dict(QUESTIONS[0], rubric="")]}, "Rubric is required"),
    ({"title": "x" * 500}, "too long"),
])
def test_exam_validation(admin, change, message):
    body = {"title": "Exam", "questions": QUESTIONS}
    body.update(change)
    r = admin.post("/api/exams", json=body)
    assert r.status_code == 400 and message in r.json["error"]


def test_exam_edit_blocked_while_grading(admin):
    exam = create_exam(admin)
    upload(admin, exam, [("a.png", png_bytes())])
    r = admin.put(f"/api/exams/{exam}", json={"title": "New", "questions": QUESTIONS})
    assert r.status_code == 409


def test_delete_exam_removes_scans(admin):
    exam = create_exam(admin)
    sub = upload(admin, exam, [("a.png", png_bytes())]).json["created"][0]
    folder = os.path.join(config.SCANS_DIR, str(sub))
    assert os.path.isdir(folder)
    assert admin.delete(f"/api/exams/{exam}").status_code == 200
    assert not os.path.exists(folder)
    assert db.query_one("SELECT COUNT(*) AS n FROM submissions")["n"] == 0


# ------------------------------------------------------------ uploads

def test_batch_upload_names_and_pdf_pages(admin):
    exam = create_exam(admin)
    r = upload(admin, exam, [("Ravi_Kumar.png", png_bytes()), ("anu-s.pdf", pdf_bytes(3)),
                             ("broken.png", b"not an image")])
    assert r.status_code == 201
    assert len(r.json["created"]) == 2 and "broken.png" in r.json["errors"][0]
    subs = {s["student_name"]: s for s in admin.get(f"/api/exams/{exam}/submissions").json["submissions"]}
    assert subs["Ravi Kumar"]["page_count"] == 1
    assert subs["anu s"]["page_count"] == 3
    assert all(s["status"] == "queued" for s in subs.values())


def test_single_student_multi_page(admin):
    exam = create_exam(admin)
    r = upload(admin, exam, [("p1.jpg", png_bytes()), ("p2.png", png_bytes())], mode="single",
               student_name="Priya", student_id="21CS001")
    sub = admin.get(f"/api/submissions/{r.json['created'][0]}").json["submission"]
    assert sub["page_count"] == 2 and sub["student_id"] == "21CS001"


def test_single_mode_needs_name(admin):
    exam = create_exam(admin)
    r = upload(admin, exam, [("p1.png", png_bytes())], mode="single")
    assert r.status_code == 400


def test_path_traversal_filename_is_harmless(admin, tmp_path):
    exam = create_exam(admin)
    r = upload(admin, exam, [("../../../evil.png", png_bytes())])
    sub = r.json["created"][0]
    assert os.listdir(os.path.join(config.SCANS_DIR, str(sub))) == ["page_1.png"]
    assert not (tmp_path.parent / "evil.png").exists()
    name = admin.get(f"/api/submissions/{sub}").json["submission"]["student_name"]
    assert "/" not in name and ".." not in name


@pytest.mark.parametrize("name, content", [
    ("virus.exe", b"MZ"), ("page.html", b"<script>"), ("x.png", b"<script>alert(1)</script>"), ("empty.png", b""),
])
def test_bad_files_rejected(admin, name, content):
    exam = create_exam(admin)
    r = upload(admin, exam, [(name, content)])
    assert r.status_code == 400


def test_page_limit(admin, monkeypatch):
    monkeypatch.setattr(config, "MAX_PAGES_PER_STUDENT", 2)
    exam = create_exam(admin)
    assert upload(admin, exam, [("big.pdf", pdf_bytes(3))]).status_code == 400


def test_oversized_request_is_413(admin, app_env, monkeypatch):
    monkeypatch.setitem(app_env.config, "MAX_CONTENT_LENGTH", 2048)
    exam = create_exam(admin)
    r = upload(admin, exam, [("a.png", b"x" * 8192)])
    assert r.status_code == 413


def test_page_images_are_reencoded_png(admin):
    exam = create_exam(admin)
    sub = upload(admin, exam, [("a.png", png_bytes())]).json["created"][0]
    r = admin.get(f"/api/submissions/{sub}/pages/1")
    assert r.status_code == 200 and r.mimetype == "image/png" and r.data[:8] == b"\x89PNG\r\n\x1a\n"
    assert "no-store" in r.headers["Cache-Control"]
    assert admin.get(f"/api/submissions/{sub}/pages/2").status_code == 404


# ------------------------------------------------------------ grading & review

def graded_submission(session, monkeypatch, **kw):
    stub_pipeline(monkeypatch, **kw)
    exam = create_exam(session)
    sub = upload(session, exam, [("Ravi.png", png_bytes())]).json["created"][0]
    pipeline.process_submission(sub)
    return exam, sub


def test_pipeline_grades_and_stores(admin, monkeypatch):
    exam, sub = graded_submission(admin, monkeypatch)
    data = admin.get(f"/api/submissions/{sub}").json["submission"]
    assert data["status"] == "graded" and data["ai_total"] == 5.0 and data["current_total"] == 5.0
    assert [a["question_number"] for a in data["answers"]] == [1, 2]


def test_low_legibility_flags_review(admin, monkeypatch):
    exam, sub = graded_submission(admin, monkeypatch, ocr_conf=0.2)
    data = admin.get(f"/api/submissions/{sub}").json["submission"]
    assert data["status"] == "review" and data["review_count"] == 2
    assert "hard to read" in data["answers"][0]["grading"]["reason"]


def test_pipeline_error_is_recorded(admin, monkeypatch):
    import llm

    stub_pipeline(monkeypatch)

    def down(paths):
        raise llm.LLMError("Could not reach Ollama")

    monkeypatch.setattr(pipeline, "read_pages", down)
    exam = create_exam(admin)
    sub = upload(admin, exam, [("a.png", png_bytes())]).json["created"][0]
    pipeline.process_submission(sub)
    data = admin.get(f"/api/submissions/{sub}").json["submission"]
    assert data["status"] == "error" and "Ollama" in data["error"]
    # Retry puts it back in the queue.
    assert admin.post(f"/api/submissions/{sub}/regrade", json={}).status_code == 200
    assert admin.get(f"/api/submissions/{sub}").json["submission"]["status"] == "queued"


def test_review_clamps_marks_and_finalizes(admin, monkeypatch):
    exam, sub = graded_submission(admin, monkeypatch)
    r = admin.put(f"/api/submissions/{sub}/review", json={
        "action": "finalize", "teacher_comment": "Good",
        "answers": [{"question_number": 1, "criteria_marks": [1, 7, -3]},   # -> 1, 1, 0
                    {"question_number": 2, "criteria_marks": [1, 1]}],      # same as AI: no override
    })
    s = r.json["submission"]
    assert s["status"] == "finalized" and s["final_total"] == 4.0 and s["finalized_by"] == "Admin"
    q1, q2 = s["answers"]
    assert q1["teacher_criteria"] == [1.0, 1.0, 0.0] and q1["final_score"] == 2.0
    assert q2["teacher_criteria"] is None and q2["final_score"] == 2.0

    reopened = admin.put(f"/api/submissions/{sub}/review", json={"action": "reopen"}).json["submission"]
    assert reopened["status"] == "graded" and reopened["final_total"] is None
    assert reopened["answers"][0]["final_score"] == 2.0   # teacher marks are kept


def test_review_rejects_non_numbers(admin, monkeypatch):
    exam, sub = graded_submission(admin, monkeypatch)
    r = admin.put(f"/api/submissions/{sub}/review",
                  json={"action": "save", "answers": [{"question_number": 1, "criteria_marks": ["a", 1, 1]}]})
    assert r.status_code == 400


def test_review_not_allowed_while_queued(admin):
    exam = create_exam(admin)
    sub = upload(admin, exam, [("a.png", png_bytes())]).json["created"][0]
    assert admin.put(f"/api/submissions/{sub}/review", json={"action": "finalize"}).status_code == 409


def test_regrade_exam_keeps_finalized(admin, monkeypatch):
    exam, sub = graded_submission(admin, monkeypatch)
    admin.put(f"/api/submissions/{sub}/review", json={"action": "finalize"})
    assert admin.post(f"/api/exams/{exam}/regrade", json={}).json["queued"] == 0
    assert admin.post(f"/api/exams/{exam}/regrade", json={"include_finalized": True}).json["queued"] == 1


# ------------------------------------------------------------ export

def test_csv_export_and_formula_injection(admin, monkeypatch):
    exam, sub = graded_submission(admin, monkeypatch)
    admin.patch(f"/api/submissions/{sub}", json={"student_name": '=HYPERLINK("http://evil")', "student_id": "+1"})
    admin.put(f"/api/submissions/{sub}/review", json={"action": "finalize", "teacher_comment": "@SUM(1)"})
    r = admin.get(f"/api/exams/{exam}/export.csv")
    text = r.data.decode("utf-8-sig")
    assert r.status_code == 200 and "attachment" in r.headers["Content-Disposition"]
    lines = text.strip().splitlines()
    assert lines[0].startswith("Student name,Student ID,Status,Q1 (/3),Q2 (/2)")
    assert "'=HYPERLINK" in lines[1] and ",'+1," in lines[1] and "'@SUM(1)" in lines[1]
    assert ",finalized,3,2,5,5,5,100.0," in lines[1]


# ------------------------------------------------------------ web hardening

def test_security_headers(app_env):
    r = app_env.test_client().get("/")
    assert r.status_code == 200
    assert "script-src 'self'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_session_cookie_flags(app_env):
    r = app_env.test_client().post("/api/setup", json={"username": "admin", "password": "adminpass1"})
    cookie = r.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie


@pytest.mark.parametrize("path", ["/../backend/config.py", "/%2e%2e/data/test.db", "/api/nope", "/data/secret_key"])
def test_no_file_leaks(app_env, path):
    assert app_env.test_client().get(path).status_code == 404


def test_no_debug_console(app_env):
    assert app_env.test_client().get("/console").status_code == 404


@pytest.mark.parametrize("username, ok", [
    ("mysoregsaanthosh@gmail.com", True), ("saanthosh", True), ("dr.ravi_k-2", True),
    ("has space", False), ("ab", False), ("<script>", False),
])
def test_usernames(app_env, username, ok):
    r = app_env.test_client().post("/api/setup", json={"username": username, "password": "adminpass1"})
    assert (r.status_code == 201) is ok, r.json
