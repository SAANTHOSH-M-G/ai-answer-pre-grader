import json
import os
import traceback
import uuid

from flask import Flask, jsonify, request
from flask_cors import CORS
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge
from werkzeug.utils import secure_filename

import config
from grader import evaluate_answer
from llm import LLMError, join_reasons, question_number, to_float
from ocr import extract_text
from parser import structure_answers

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = int(config.MAX_UPLOAD_MB * 1024 * 1024)

# Only the local frontend may call the API from a browser.
CORS(app, origins=config.CORS_ORIGINS)

os.makedirs(config.UPLOAD_FOLDER, exist_ok=True)


class BadRequest(ValueError):
    """Invalid input from the client (returned as HTTP 400)."""


# ============================================================
# VALIDATION
# ============================================================

def validate_questions(questions, require_grading_fields):
    if not isinstance(questions, list) or not questions:
        raise BadRequest("At least one question is required.")

    seen = set()
    cleaned = []

    for index, q in enumerate(questions, start=1):
        if not isinstance(q, dict):
            raise BadRequest(f"Question {index} is not valid.")

        number = question_number(q.get("number"))
        if number is None:
            raise BadRequest(f"Question {index} has no valid number.")
        if number in seen:
            raise BadRequest(f"Question number {number} is used twice.")
        seen.add(number)

        text = str(q.get("question") or "").strip()
        if not text:
            raise BadRequest(f"Question {number} has no text.")

        item = {"number": number, "question": text}

        if require_grading_fields:
            answer_key = str(q.get("answer_key") or "").strip()
            rubric = str(q.get("rubric") or "").strip()
            max_marks = to_float(q.get("max_marks"), default=0.0)

            if not answer_key:
                raise BadRequest(f"Question {number} has no answer key.")
            if not rubric:
                raise BadRequest(f"Question {number} has no rubric.")
            if max_marks <= 0:
                raise BadRequest(
                    f"Question {number} needs maximum marks above 0."
                )

            item.update(
                answer_key=answer_key, rubric=rubric, max_marks=max_marks
            )

        cleaned.append(item)

    return cleaned


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in config.ALLOWED_EXTENSIONS
    )


# ============================================================
# ERROR HANDLING
# ============================================================

def error_response(message, status):
    return jsonify({"success": False, "error": message}), status


@app.errorhandler(RequestEntityTooLarge)
def too_large(_error):
    return error_response(
        f"Image is larger than {config.MAX_UPLOAD_MB:g} MB.", 413
    )


def handle_exception(exc):
    if isinstance(exc, BadRequest):
        return error_response(str(exc), 400)
    if isinstance(exc, LLMError):
        return error_response(str(exc), 502)
    if isinstance(exc, RequestEntityTooLarge):
        return error_response(
            f"Image is larger than {config.MAX_UPLOAD_MB:g} MB.", 413
        )
    if isinstance(exc, HTTPException):
        return error_response(exc.description, exc.code)
    traceback.print_exc()
    return error_response(
        "Unexpected server error. Check the backend console for details.",
        500,
    )


@app.route("/", methods=["GET"])
def home():
    return jsonify(
        {
            "status": "running",
            "message": "AI Answer Pre-Grader Backend is running",
            "model": config.MODEL,
        }
    )


# ============================================================
# OCR + AI STRUCTURING
# ============================================================

@app.route("/api/process-answer-sheet", methods=["POST"])
def process_answer_sheet():
    image_path = None

    try:
        image = request.files.get("image")
        if image is None:
            raise BadRequest("No answer sheet image uploaded.")
        if not image.filename:
            raise BadRequest("No image selected.")
        if not allowed_file(image.filename):
            raise BadRequest(
                "Unsupported file type. Use: "
                + ", ".join(sorted(config.ALLOWED_EXTENSIONS))
            )

        questions_json = request.form.get("questions")
        if not questions_json:
            raise BadRequest("Question data is missing.")
        try:
            questions = json.loads(questions_json)
        except json.JSONDecodeError:
            raise BadRequest("Question data is not valid JSON.")
        questions = validate_questions(questions, require_grading_fields=False)

        # Never trust the uploaded name: it can contain "../" paths, and
        # two students' "scan.jpg" files would overwrite each other.
        extension = secure_filename(image.filename).rsplit(".", 1)[-1].lower()
        image_path = os.path.join(
            config.UPLOAD_FOLDER, f"{uuid.uuid4().hex}.{extension}"
        )
        image.save(image_path)

        # STEP 1: OCR
        try:
            ocr_text, ocr_confidence = extract_text(image_path)
        except ValueError as exc:
            raise BadRequest(str(exc))

        if config.FLASK_DEBUG:
            print(f"\nOCR confidence: {ocr_confidence:.2f}\n{ocr_text}")

        # STEP 2: AI STRUCTURING
        if ocr_text.strip():
            answers = structure_answers(ocr_text, questions)["answers"]
        else:
            answers = []

        parser_confidence = (
            sum(a["confidence"] for a in answers) / len(answers)
            if answers
            else 0.0
        )

        return jsonify(
            {
                "success": True,
                "ocr": {"text": ocr_text, "confidence": ocr_confidence},
                "structured_answers": answers,
                "parser_confidence": parser_confidence,
            }
        )

    except Exception as exc:  # noqa: BLE001 - converted to a JSON error
        return handle_exception(exc)

    finally:
        if image_path and not config.KEEP_UPLOADS and os.path.exists(image_path):
            os.remove(image_path)


# ============================================================
# RUBRIC GRADING
# ============================================================

def review_reasons(parser_confidence, ocr_confidence, flags):
    reasons = list(flags or [])
    if parser_confidence < config.PARSER_REVIEW_THRESHOLD:
        reasons.append("Low answer-structuring confidence.")
    if ocr_confidence is not None and ocr_confidence < config.OCR_REVIEW_THRESHOLD:
        reasons.append("Low OCR confidence for this answer sheet.")
    return reasons


@app.route("/api/evaluate", methods=["POST"])
def evaluate():
    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise BadRequest("No evaluation data received.")

        questions = validate_questions(
            data.get("questions"), require_grading_fields=True
        )

        structured_answers = data.get("structured_answers") or []
        if not isinstance(structured_answers, list):
            raise BadRequest("structured_answers must be a list.")

        ocr_confidence = data.get("ocr_confidence")
        ocr_confidence = (
            None if ocr_confidence is None else to_float(ocr_confidence)
        )

        answers_by_number = {}
        for answer in structured_answers:
            if not isinstance(answer, dict):
                continue
            number = question_number(answer.get("question_number"))
            if number is not None and number not in answers_by_number:
                answers_by_number[number] = answer

        results = []

        for question in questions:
            number = question["number"]
            answer = answers_by_number.get(number, {})

            student_answer = str(answer.get("answer") or "")
            parser_confidence = to_float(answer.get("confidence"), 0.0)

            grading = evaluate_answer(
                question=question["question"],
                student_answer=student_answer,
                answer_key=question["answer_key"],
                rubric=question["rubric"],
                max_marks=question["max_marks"],
            )

            extra = review_reasons(
                parser_confidence, ocr_confidence, answer.get("flags")
            )
            if extra:
                grading["manual_review"] = True
                grading["reason"] = join_reasons(grading.get("reason"), extra)

            results.append(
                {
                    "question_number": number,
                    "question": question["question"],
                    "student_answer": student_answer,
                    "original_text": str(
                        answer.get("original_text") or student_answer
                    ),
                    "repairs": answer.get("repairs") or [],
                    "parser_confidence": parser_confidence,
                    "grading": grading,
                }
            )

        ai_total = sum(r["grading"]["suggested_score"] for r in results)
        maximum_total = sum(q["max_marks"] for q in questions)

        return jsonify(
            {
                "success": True,
                "results": results,
                "summary": {
                    "ai_total": ai_total,
                    "maximum_total": maximum_total,
                    "percentage": (
                        ai_total / maximum_total * 100 if maximum_total else 0
                    ),
                    "manual_review_count": sum(
                        1 for r in results if r["grading"]["manual_review"]
                    ),
                },
            }
        )

    except Exception as exc:  # noqa: BLE001 - converted to a JSON error
        return handle_exception(exc)


# ============================================================
# SERVER
# ============================================================

if __name__ == "__main__":
    print("\n======================================")
    print(" AI ANSWER PRE-GRADER BACKEND")
    print("======================================")
    print(f"Server: http://{config.HOST}:{config.PORT}")
    print(f"Model:  {config.MODEL}")
    print("======================================\n")

    app.run(host=config.HOST, port=config.PORT, debug=config.FLASK_DEBUG)
