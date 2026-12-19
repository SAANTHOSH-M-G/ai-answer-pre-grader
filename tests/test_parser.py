import parser

QUESTIONS = [
    {"number": 1, "question": "What is photosynthesis?"},
    {"number": 2, "question": "What is a firewall?"},
]


def test_normalises_labels_and_fills_missing_questions():
    result = parser.normalise_answers(
        {
            "answers": [
                {"question_number": "Q1", "answer": "Plants make food", "original_text": "Plants make food", "confidence": 0.95},
                {"question_number": 7, "answer": "unknown question", "confidence": 0.9},
            ]
        },
        QUESTIONS,
    )["answers"]
    assert [a["question_number"] for a in result] == [1, 2]
    assert result[0]["answer"] == "Plants make food"
    assert result[1]["answer"] == ""
    assert result[1]["confidence"] == 0.0
    assert result[1]["flags"]


def test_heavy_repair_is_flagged_and_lowers_confidence():
    result = parser.normalise_answers(
        {
            "answers": [
                {
                    "question_number": 2,
                    "original_text": "firewall blocks traffic",
                    "answer": "A firewall is a network security system that monitors and blocks unauthorised traffic using rules",
                    "repairs": ["+lots"],
                    "confidence": 0.98,
                }
            ]
        },
        QUESTIONS,
    )["answers"][1]
    assert result["confidence"] < parser.config.PARSER_REVIEW_THRESHOLD
    assert any("repair" in f for f in result["flags"])


def test_split_answers_are_merged():
    result = parser.normalise_answers(
        {
            "answers": [
                {"question_number": 1, "answer": "part one", "confidence": 0.9},
                {"question_number": 1, "answer": "part two", "confidence": 0.8},
            ]
        },
        QUESTIONS,
    )["answers"][0]
    assert result["answer"] == "part one\npart two"
    assert result["confidence"] == 0.8


def test_missing_confidence_defaults():
    result = parser.normalise_answers(
        {"answers": [{"question_number": 1, "answer": "text", "confidence": None}]},
        QUESTIONS,
    )["answers"][0]
    assert result["confidence"] == 0.70


def test_prompt_has_no_answer_key_examples():
    prompt = parser.build_prompt("raw text", QUESTIONS)
    assert "Authentication" not in prompt
    assert "<ocr_text>\nraw text\n</ocr_text>" in prompt


def test_punctuation_only_repairs_are_dropped():
    result = parser.normalise_answers(
        {"answers": [{"question_number": 1, "answer": "a b", "original_text": "a b",
                      "repairs": ["+data", ". ", ".", "keps -> keeps"], "confidence": 0.9}]},
        QUESTIONS,
    )["answers"][0]
    assert result["repairs"] == ["+data", "keps -> keeps"]
