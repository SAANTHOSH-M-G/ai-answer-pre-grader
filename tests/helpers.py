import io

import cv2
import numpy as np

QUESTIONS = [
    {"number": 1, "question": "Explain the CIA triad.", "answer_key": "C, I and A explained.",
     "rubric": "Confidentiality - 1 mark\nIntegrity - 1 mark\nAvailability - 1 mark", "max_marks": 3},
    {"number": 2, "question": "What is a firewall?", "answer_key": "Filters traffic.",
     "rubric": "Definition - 1 mark\nFiltering - 1 mark", "max_marks": 2},
]


def png_bytes(width=400, height=300):
    ok, buf = cv2.imencode(".png", np.full((height, width, 3), 255, np.uint8))
    return buf.tobytes()


def pdf_bytes(pages=2):
    import pymupdf

    doc = pymupdf.open()
    for _ in range(pages):
        doc.new_page()
    return doc.tobytes()


def create_exam(session, questions=QUESTIONS, title="Test exam"):
    r = session.post("/api/exams", json={"title": title, "subject": "CS", "questions": questions})
    assert r.status_code == 201, r.json
    return r.json["exam"]["id"]


def upload(session, exam_id, files, mode="batch", **fields):
    data = {"mode": mode, **fields, "files": [(io.BytesIO(b), name) for name, b in files]}
    return session.post(f"/api/exams/{exam_id}/submissions", data=data, content_type="multipart/form-data")


def fake_grading(score_per_criterion=1.0, confidence=0.9, review=False):
    def evaluate_answer(question, student_answer, answer_key, rubric, max_marks):
        import grader

        criteria = grader.parse_rubric(rubric)
        items = [{"name": n, "max_marks": m, "awarded_marks": min(m, score_per_criterion), "evidence": "e"}
                 for n, m in criteria]
        return {"suggested_score": min(max_marks, sum(i["awarded_marks"] for i in items)),
                "maximum_score": float(max_marks), "confidence": confidence, "criteria": items,
                "missing_concepts": [], "manual_review": review, "reason": "ok"}
    return evaluate_answer


def stub_pipeline(monkeypatch, ocr_conf=0.9, **grading):
    import pipeline

    monkeypatch.setattr(pipeline, "read_pages", lambda paths: ("Q1 answer one\nQ2 answer two", ocr_conf, "vision"))
    monkeypatch.setattr(pipeline, "structure_answers", lambda text, qs: {"answers": [
        {"question_number": q["number"], "answer": f"answer {q['number']}", "original_text": "x",
         "repairs": [], "flags": [], "confidence": 0.95} for q in qs]})
    monkeypatch.setattr(pipeline, "evaluate_answer", fake_grading(**grading))
