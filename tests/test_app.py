import io
import json
import os

import pytest

import app as app_module

QUESTIONS = [
    {"number": 1, "question": "What is CIA?", "answer_key": "C, I, A",
     "rubric": "Confidentiality - 1 mark\nIntegrity - 1 mark\nAvailability - 1 mark",
     "max_marks": 3},
]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module.config, "UPLOAD_FOLDER", str(tmp_path / "uploads"))
    os.makedirs(app_module.config.UPLOAD_FOLDER)
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


def upload(client, filename, questions=QUESTIONS):
    return client.post(
        "/api/process-answer-sheet",
        data={"questions": json.dumps(questions), "image": (io.BytesIO(b"img"), filename)},
        content_type="multipart/form-data",
    )


def test_path_traversal_filename_is_not_used(client, tmp_path, monkeypatch):
    saved = []

    def fake_ocr(path):
        saved.append(path)
        return "", 0.9

    monkeypatch.setattr(app_module, "extract_text", fake_ocr)
    response = upload(client, "../../escaped.jpg")
    assert response.status_code == 200
    assert os.path.dirname(saved[0]) == app_module.config.UPLOAD_FOLDER
    assert "escaped" not in os.path.basename(saved[0])
    assert not (tmp_path / "escaped.jpg").exists()
    # Scans are deleted after processing by default.
    assert os.listdir(app_module.config.UPLOAD_FOLDER) == []


def test_rejects_non_image_extension(client):
    response = upload(client, "notes.exe")
    assert response.status_code == 400
    assert "Unsupported" in response.get_json()["error"]


def test_bad_question_json_is_400(client):
    response = client.post(
        "/api/process-answer-sheet",
        data={"questions": "{oops", "image": (io.BytesIO(b"img"), "a.jpg")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400


def test_evaluate_accepts_q_labels_and_low_ocr_forces_review(client, monkeypatch):
    monkeypatch.setattr(
        app_module, "evaluate_answer",
        lambda **k: {"suggested_score": 2.0, "maximum_score": 3.0, "confidence": 0.9,
                     "criteria": [], "missing_concepts": [], "manual_review": False, "reason": "ok"},
    )
    response = client.post("/api/evaluate", json={
        "questions": QUESTIONS,
        "structured_answers": [{"question_number": "Q1", "answer": "text", "confidence": 0.95}],
        "ocr_confidence": 0.2,
    })
    assert response.status_code == 200
    data = response.get_json()
    grading = data["results"][0]["grading"]
    assert data["results"][0]["student_answer"] == "text"
    assert grading["manual_review"] is True
    assert "Low OCR confidence" in grading["reason"]
    assert data["summary"]["ai_total"] == 2.0
    assert data["summary"]["manual_review_count"] == 1


def test_evaluate_validates_questions(client):
    bad = [dict(QUESTIONS[0], max_marks=0)]
    response = client.post("/api/evaluate", json={"questions": bad, "structured_answers": []})
    assert response.status_code == 400
    assert "maximum marks" in response.get_json()["error"]


def test_model_down_is_502(client, monkeypatch):
    def down(**k):
        raise app_module.LLMError("Could not reach Ollama")

    monkeypatch.setattr(app_module, "evaluate_answer", down)
    response = client.post("/api/evaluate", json={
        "questions": QUESTIONS,
        "structured_answers": [{"question_number": 1, "answer": "x", "confidence": 0.9}],
    })
    assert response.status_code == 502


def test_cors_only_allows_local_frontend(client):
    allowed = client.get("/", headers={"Origin": "http://127.0.0.1:5500"})
    other = client.get("/", headers={"Origin": "https://evil.example"})
    assert allowed.headers.get("Access-Control-Allow-Origin") == "http://127.0.0.1:5500"
    assert "Access-Control-Allow-Origin" not in other.headers


def test_oversized_upload_is_413(client, monkeypatch):
    monkeypatch.setitem(app_module.app.config, "MAX_CONTENT_LENGTH", 1024)
    response = client.post(
        "/api/process-answer-sheet",
        data={"questions": json.dumps(QUESTIONS), "image": (io.BytesIO(b"x" * 4096), "big.png")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 413
    assert "larger than" in response.get_json()["error"]
