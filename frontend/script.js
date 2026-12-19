// ============================================================
// AI EXAM ANSWER PRE-GRADER
// FRONTEND JAVASCRIPT
// ============================================================

const API_URL = "http://127.0.0.1:5000";


// ============================================================
// GLOBAL STATE
// ============================================================

let questions = [];
let structuredAnswers = [];
let evaluationResults = [];
let evaluationSummary = null;
let ocrConfidence = null;


// ============================================================
// ELEMENTS
// ============================================================

const questionsContainer =
    document.getElementById("questions-container");

const addQuestionBtn =
    document.getElementById("add-question-btn");

const answerSheetInput =
    document.getElementById("answer-sheet");

const chooseFileBtn =
    document.getElementById("choose-file-btn");

const fileName =
    document.getElementById("file-name");

const processBtn =
    document.getElementById("process-btn");

const processing =
    document.getElementById("processing");

const ocrSection =
    document.getElementById("ocr-section");

const resultsSection =
    document.getElementById("results-section");

const evaluateBtn =
    document.getElementById("evaluate-btn");


// ============================================================
// INITIAL QUESTIONS
// ============================================================

addQuestion();


// ============================================================
// ADD QUESTION
// ============================================================

addQuestionBtn.addEventListener(
    "click",
    addQuestion
);


function addQuestion() {

    const questionNumber =
        questions.length + 1;

    const question = {

        number: questionNumber,

        question: "",

        answer_key: "",

        rubric: "",

        max_marks: 1

    };


    questions.push(question);

    renderQuestions();
}


// ============================================================
// RENDER QUESTIONS
// ============================================================

function renderQuestions() {

    questionsContainer.innerHTML = "";


    questions.forEach(
        (question, index) => {

            const card =
                document.createElement("div");

            card.className =
                "question-card";


            card.innerHTML = `

                <div class="question-header">

                    <h3>
                        Question ${question.number}
                    </h3>

                    <button
                        class="remove-question"
                        onclick="removeQuestion(${index})">

                        Remove

                    </button>

                </div>


                <label>
                    Question
                </label>

                <textarea
                    class="question-text"
                    data-index="${index}"
                    placeholder="Enter exam question...">${escapeHtml(question.question)}</textarea>


                <label>
                    Teacher Answer Key
                </label>

                <textarea
                    class="answer-key"
                    data-index="${index}"
                    placeholder="Enter the correct answer...">${escapeHtml(question.answer_key)}</textarea>


                <label>
                    Marking Rubric
                </label>

                <textarea
                    class="rubric"
                    data-index="${index}"
                    placeholder="Example: Definition - 1 mark&#10;Purpose - 1 mark&#10;Example - 1 mark">${escapeHtml(question.rubric)}</textarea>


                <label>
                    Maximum Marks
                </label>

                <input
                    type="number"
                    class="max-marks"
                    data-index="${index}"
                    min="1"
                    value="${question.max_marks}">

            `;


            questionsContainer.appendChild(card);

        }
    );


    attachQuestionListeners();
}


// ============================================================
// QUESTION INPUT LISTENERS
// ============================================================

function attachQuestionListeners() {

    document
        .querySelectorAll(".question-text")
        .forEach(input => {

            input.addEventListener(
                "input",
                event => {

                    const index =
                        event.target.dataset.index;

                    questions[index].question =
                        event.target.value;

                }
            );

        });


    document
        .querySelectorAll(".answer-key")
        .forEach(input => {

            input.addEventListener(
                "input",
                event => {

                    const index =
                        event.target.dataset.index;

                    questions[index].answer_key =
                        event.target.value;

                }
            );

        });


    document
        .querySelectorAll(".rubric")
        .forEach(input => {

            input.addEventListener(
                "input",
                event => {

                    const index =
                        event.target.dataset.index;

                    questions[index].rubric =
                        event.target.value;

                }
            );

        });


    document
        .querySelectorAll(".max-marks")
        .forEach(input => {

            input.addEventListener(
                "input",
                event => {

                    const index =
                        event.target.dataset.index;

                    questions[index].max_marks =
                        Number(event.target.value);

                }
            );

        });

}


// ============================================================
// REMOVE QUESTION
// ============================================================

function removeQuestion(index) {

    if (questions.length === 1) {

        alert(
            "At least one question is required."
        );

        return;
    }


    questions.splice(
        index,
        1
    );


    questions.forEach(
        (question, i) => {

            question.number =
                i + 1;

        }
    );


    renderQuestions();
}


// ============================================================
// FILE SELECTION
// ============================================================

chooseFileBtn.addEventListener(
    "click",
    () => {

        answerSheetInput.click();

    }
);


answerSheetInput.addEventListener(
    "change",
    () => {

        if (
            answerSheetInput.files.length > 0
        ) {

            fileName.textContent =
                "Selected: " +
                answerSheetInput.files[0].name;

        }

    }
);


// ============================================================
// RUN OCR + AI STRUCTURING
// ============================================================

processBtn.addEventListener(
    "click",
    processAnswerSheet
);


async function processAnswerSheet() {

    // --------------------------------------------------------
    // Validate questions
    // --------------------------------------------------------

    if (!validateQuestions()) {

        return;

    }


    // --------------------------------------------------------
    // Validate file
    // --------------------------------------------------------

    if (
        answerSheetInput.files.length === 0
    ) {

        alert(
            "Please upload the handwritten answer sheet."
        );

        return;

    }


    const file =
        answerSheetInput.files[0];


    // --------------------------------------------------------
    // Form data
    // --------------------------------------------------------

    const formData =
        new FormData();


    formData.append(
        "image",
        file
    );


    formData.append(
        "questions",
        JSON.stringify(questions)
    );


    // --------------------------------------------------------
    // UI
    // --------------------------------------------------------

    processBtn.disabled =
        true;

    processBtn.textContent =
        "Processing...";

    processing.classList.remove(
        "hidden"
    );


    try {

        const response =
            await fetch(
                `${API_URL}/api/process-answer-sheet`,
                {
                    method: "POST",
                    body: formData
                }
            );


        const data =
            await response.json();


        if (!response.ok) {

            throw new Error(
                data.error ||
                "Failed to process answer sheet."
            );

        }


        // ----------------------------------------------------
        // Save results
        // ----------------------------------------------------

        structuredAnswers =
            data.structured_answers || [];

        ocrConfidence =
            data.ocr.confidence;


        // ----------------------------------------------------
        // Display OCR
        // ----------------------------------------------------

        document.getElementById(
            "ocr-confidence"
        ).textContent =
            formatPercent(
                data.ocr.confidence
            );


        document.getElementById(
            "parser-confidence"
        ).textContent =
            formatPercent(
                data.parser_confidence
            );


        document.getElementById(
            "ocr-text"
        ).textContent =
            data.ocr.text || "";


        renderStructuredAnswers();


        ocrSection.classList.remove(
            "hidden"
        );


        // Scroll to OCR section

        ocrSection.scrollIntoView({
            behavior: "smooth"
        });


    } catch (error) {

        console.error(error);

        alert(
            "Error:\n" +
            error.message
        );

    } finally {

        processBtn.disabled =
            false;

        processBtn.textContent =
            "🔎 Run OCR + AI Structuring";

        processing.classList.add(
            "hidden"
        );

    }

}


// ============================================================
// RENDER STRUCTURED ANSWERS
// ============================================================

function renderStructuredAnswers() {

    const container =
        document.getElementById(
            "structured-answers"
        );


    container.innerHTML = "";


    if (
        structuredAnswers.length === 0
    ) {

        container.innerHTML = `
            <div class="answer-box">
                No structured answers were detected.
            </div>
        `;

        return;

    }


    structuredAnswers.forEach(
        answer => {

            const box =
                document.createElement("div");

            box.className =
                "answer-box";


            box.innerHTML = `

                <h4>
                    Q${escapeHtml(answer.question_number)}
                </h4>

                <p>
                    ${escapeHtml(
                        answer.answer || "No answer detected."
                    )}
                </p>

                ${repairsHTML(answer)}

                ${flagsHTML(answer.flags)}

                <div class="answer-confidence">

                    Parser Confidence:
                    ${formatPercent(
                        answer.confidence
                    )}

                </div>

            `;


            container.appendChild(box);

        }
    );

}


// ============================================================
// EVALUATE ANSWERS
// ============================================================

evaluateBtn.addEventListener(
    "click",
    evaluateAnswers
);


async function evaluateAnswers() {

    if (
        structuredAnswers.length === 0
    ) {

        alert(
            "No structured answers available."
        );

        return;

    }


    evaluateBtn.disabled =
        true;

    evaluateBtn.textContent =
        "Evaluating...";


    try {

        const response =
            await fetch(
                `${API_URL}/api/evaluate`,
                {
                    method: "POST",

                    headers: {
                        "Content-Type":
                            "application/json"
                    },

                    body: JSON.stringify({

                        questions:
                            questions,

                        structured_answers:
                            structuredAnswers,

                        ocr_confidence:
                            ocrConfidence

                    })

                }
            );


        const data =
            await response.json();


        if (!response.ok) {

            throw new Error(
                data.error ||
                "Evaluation failed."
            );

        }


        evaluationResults =
            data.results || [];

        evaluationSummary =
            data.summary;


        renderResults(
            data
        );


        resultsSection.classList.remove(
            "hidden"
        );


        resultsSection.scrollIntoView({
            behavior: "smooth"
        });


    } catch (error) {

        console.error(error);

        alert(
            "Evaluation error:\n" +
            error.message
        );

    } finally {

        evaluateBtn.disabled =
            false;

        evaluateBtn.textContent =
            "🚀 Evaluate Answers Using Rubric";

    }

}


// ============================================================
// RENDER RESULTS
// ============================================================

function renderResults(data) {

    const summary =
        data.summary;


    document.getElementById(
        "ai-total"
    ).textContent =

        `${formatNumber(summary.ai_total)} / ${formatNumber(summary.maximum_total)}`;


    document.getElementById(
        "percentage"
    ).textContent =

        `${formatNumber(summary.percentage)}%`;


    document.getElementById(
        "review-count"
    ).textContent =

        summary.manual_review_count;


    const container =
        document.getElementById(
            "question-results"
        );


    container.innerHTML = "";


    data.results.forEach(
        result => {

            const grading =
                result.grading;


            const card =
                document.createElement("div");

            card.className =
                "question-result";


            const reviewClass =
                grading.manual_review
                    ? "review-yes"
                    : "review-no";


            const reviewText =
                grading.manual_review
                    ? "⚠ Manual Review"
                    : "🟢 No Review";


            let criteriaHTML =
                "";


            if (
                grading.criteria
            ) {

                grading.criteria.forEach(
                    criterion => {

                        criteriaHTML += `

                            <div class="rubric-item">

                                <strong>

                                    ${escapeHtml(
                                        criterion.name
                                    )}

                                    — ${escapeHtml(formatNumber(criterion.awarded_marks))}
                                    /
                                    ${escapeHtml(formatNumber(criterion.max_marks))}

                                </strong>

                                <div class="rubric-evidence">

                                    ${escapeHtml(
                                        criterion.evidence
                                    )}

                                </div>

                            </div>

                        `;

                    }
                );

            }


            let missingHTML =
                "";


            if (
                grading.missing_concepts &&
                grading.missing_concepts.length > 0
            ) {

                missingHTML = `

                    <p>
                        <strong>
                            Missing Concepts:
                        </strong>

                        ${grading.missing_concepts
                            .map(
                                concept =>
                                    escapeHtml(concept)
                            )
                            .join(", ")
                        }

                    </p>

                `;

            }


            card.innerHTML = `

                <div class="question-result-header">

                    <div>

                        <h3>
                            Q${escapeHtml(result.question_number)}
                        </h3>

                        <span>
                            Grading Confidence:
                            ${formatPercent(
                                grading.confidence
                            )}
                        </span>

                    </div>


                    <div>

                        <div class="score">

                            ${escapeHtml(formatNumber(grading.suggested_score))}
                            /
                            ${escapeHtml(formatNumber(grading.maximum_score))}

                        </div>

                        <span class="review-badge ${reviewClass}">

                            ${reviewText}

                        </span>

                    </div>

                </div>


                <p>

                    <strong>
                        Student Answer:
                    </strong>

                </p>

                <p>

                    ${escapeHtml(
                        result.student_answer ||
                        "No answer detected."
                    )}

                </p>

                ${repairsHTML(result)}


                <div style="margin-top:15px">

                    <strong>
                        Rubric Breakdown
                    </strong>

                    ${criteriaHTML}

                </div>


                <div style="margin-top:15px">

                    ${missingHTML}

                </div>


                <div style="margin-top:15px">

                    <strong>
                        AI Reason:
                    </strong>

                    <p>
                        ${escapeHtml(
                            grading.reason || ""
                        )}
                    </p>

                </div>

            `;


            container.appendChild(card);

        }
    );


    // --------------------------------------------------------
    // Automatically set teacher score to AI total
    // --------------------------------------------------------

    // The teacher enters their own mark; the AI total is only shown as
    // a reference so it doesn't anchor the final decision.
    const teacherScore =
        document.getElementById(
            "teacher-score"
        );

    teacherScore.value = "";

    teacherScore.max =
        summary.maximum_total;

    teacherScore.placeholder =
        `AI suggestion: ${formatNumber(summary.ai_total)} / ${formatNumber(summary.maximum_total)}`;

    document.getElementById(
        "final-result"
    ).classList.add(
        "hidden"
    );

}


// ============================================================
// FINALIZE RESULT
// ============================================================

document.getElementById(
    "finalize-btn"
).addEventListener(
    "click",
    finalizeResult
);


function finalizeResult() {

    const score =
        document.getElementById(
            "teacher-score"
        ).value;


    const comment =
        document.getElementById(
            "teacher-comment"
        ).value;


    if (score === "") {

        alert(
            "Please enter the teacher's final score."
        );

        return;

    }


    const maximum =
        evaluationSummary
            ? Number(evaluationSummary.maximum_total)
            : Infinity;

    const numericScore =
        Number(score);

    if (
        !Number.isFinite(numericScore) ||
        numericScore < 0 ||
        numericScore > maximum
    ) {

        alert(
            `The final score must be between 0 and ${formatNumber(maximum)}.`
        );

        return;

    }


    document.getElementById(
        "final-score"
    ).textContent =

        evaluationSummary
            ? `${formatNumber(numericScore)} / ${formatNumber(evaluationSummary.maximum_total)}`
            : formatNumber(numericScore);


    document.getElementById(
        "final-comment"
    ).textContent =

        comment ||
        "Final result confirmed by teacher.";


    document.getElementById(
        "final-result"
    ).classList.remove(
        "hidden"
    );


    document.getElementById(
        "final-result"
    ).scrollIntoView({
        behavior: "smooth"
    });

}


// ============================================================
// VALIDATE QUESTIONS
// ============================================================

function validateQuestions() {

    for (
        const question of questions
    ) {

        if (
            !question.question.trim()
        ) {

            alert(
                `Please enter Question ${question.number}.`
            );

            return false;

        }


        if (
            !question.answer_key.trim()
        ) {

            alert(
                `Please enter the answer key for Question ${question.number}.`
            );

            return false;

        }


        if (
            !question.rubric.trim()
        ) {

            alert(
                `Please enter the rubric for Question ${question.number}.`
            );

            return false;

        }


        if (
            !question.max_marks ||
            question.max_marks <= 0
        ) {

            alert(
                `Please enter valid maximum marks for Question ${question.number}.`
            );

            return false;

        }

    }


    return true;

}


// ============================================================
// HELPERS
// ============================================================

function formatPercent(value) {

    const number =
        Number(value || 0) * 100;


    return (
        number.toFixed(1) +
        "%"
    );

}


function formatNumber(value) {

    const number =
        Number(value || 0);


    if (!Number.isFinite(number)) {

        return String(number);

    }

    // Keep half and quarter marks readable (e.g. 2.5, 0.25).
    return String(
        Number(number.toFixed(2))
    );

}


function escapeHtml(value) {

    if (
        value === null ||
        value === undefined
    ) {

        return "";

    }


    return String(value)

        .replaceAll("&", "&amp;")

        .replaceAll("<", "&lt;")

        .replaceAll(">", "&gt;")

        .replaceAll('"', "&quot;")

        .replaceAll("'", "&#039;");

}


// ============================================================
// OCR REPAIRS AND FLAGS
// ============================================================

function repairsHTML(item) {

    const repairs =
        Array.isArray(item.repairs)
            ? item.repairs
            : [];

    if (repairs.length === 0) {

        return "";

    }

    return `
        <details class="ocr-repairs">
            <summary>
                OCR repairs (${repairs.length}): ${repairs.map(escapeHtml).join(", ")}
            </summary>
            <p>
                <strong>Original OCR text:</strong><br>
                ${escapeHtml(item.original_text || "")}
            </p>
        </details>
    `;

}


function flagsHTML(flags) {

    if (
        !Array.isArray(flags) ||
        flags.length === 0
    ) {

        return "";

    }

    return flags
        .map(
            flag =>
                `<div class="answer-flag">⚠ ${escapeHtml(flag)}</div>`
        )
        .join("");

}


// ============================================================
// EXPORT FINAL RESULT
// ============================================================

function buildFinalRecord() {

    return {

        student_id:
            document.getElementById("student-id").value.trim(),

        finalized_at:
            new Date().toISOString(),

        teacher_score:
            Number(document.getElementById("teacher-score").value),

        teacher_comment:
            document.getElementById("teacher-comment").value,

        ai_summary:
            evaluationSummary,

        questions:
            evaluationResults.map(
                result => ({
                    question_number: result.question_number,
                    question: result.question,
                    student_answer: result.student_answer,
                    original_ocr_text: result.original_text,
                    ocr_repairs: result.repairs || [],
                    ai_suggested_score: result.grading.suggested_score,
                    maximum_score: result.grading.maximum_score,
                    ai_confidence: result.grading.confidence,
                    manual_review: result.grading.manual_review,
                    ai_reason: result.grading.reason,
                    criteria: result.grading.criteria || []
                })
            )

    };

}


function csvCell(value) {

    const text =
        value === null || value === undefined
            ? ""
            : String(value);

    // Prefix formula-like values so spreadsheets don't execute them.
    const safe =
        /^[=+\-@\t\r]/.test(text)
            ? "'" + text
            : text;

    return `"${safe.replaceAll('"', '""')}"`;

}


function downloadFile(contents, filename, type) {

    const blob =
        new Blob([contents], { type });

    const link =
        document.createElement("a");

    link.href =
        URL.createObjectURL(blob);

    link.download =
        filename;

    document.body.appendChild(link);

    link.click();

    link.remove();

    URL.revokeObjectURL(link.href);

}


function exportBaseName(record) {

    const id =
        (record.student_id || "student")
            .replace(/[^A-Za-z0-9_-]+/g, "_");

    return `result_${id}_${record.finalized_at.slice(0, 10)}`;

}


document.getElementById(
    "export-json-btn"
).addEventListener(
    "click",
    () => {

        const record =
            buildFinalRecord();

        downloadFile(
            JSON.stringify(record, null, 2),
            `${exportBaseName(record)}.json`,
            "application/json"
        );

    }
);


document.getElementById(
    "export-csv-btn"
).addEventListener(
    "click",
    () => {

        const record =
            buildFinalRecord();

        const rows = [

            [
                "student_id",
                "question",
                "ai_suggested",
                "maximum",
                "ai_confidence",
                "manual_review",
                "ai_reason"
            ],

            ...record.questions.map(
                q => [
                    record.student_id,
                    `Q${q.question_number}`,
                    q.ai_suggested_score,
                    q.maximum_score,
                    q.ai_confidence,
                    q.manual_review,
                    q.ai_reason
                ]
            ),

            [],

            [
                record.student_id,
                "TEACHER FINAL",
                record.teacher_score,
                record.ai_summary ? record.ai_summary.maximum_total : "",
                "",
                "",
                record.teacher_comment
            ]

        ];

        downloadFile(
            rows.map(row => row.map(csvCell).join(",")).join("\r\n"),
            `${exportBaseName(record)}.csv`,
            "text/csv"
        );

    }
);
