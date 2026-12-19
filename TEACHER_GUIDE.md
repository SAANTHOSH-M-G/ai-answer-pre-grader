# Teacher guide – AI Answer Pre-Grader

The pre-grader reads your students' handwritten answer sheets and **suggests**
marks using your answer key and rubric. You check the suggestions and decide
the final marks. Nothing counts until you press **Finalize**.

## 1. Sign in

Open the address your administrator gave you (for example
`http://192.168.1.20:5000`) and sign in. Change your temporary password under
**Account**.

## 2. Create the exam

**Exams → + New exam**, then for each question enter:

- **Question** – as printed on the paper.
- **Answer key** – what a full-marks answer contains.
- **Marking rubric** – one criterion per line, each ending with its marks:

  ```
  Definition of confidentiality - 1 mark
  Definition of integrity - 1 mark
  Definition of availability - 1 mark
  ```

  A green tick under the rubric means it was understood and adds up to the
  maximum marks. Clear rubrics give fairer marks: the AI only gives a mark
  when the student *explains* the point, not just names it.
- **Maximum marks.**

## 3. Upload the answer sheets

Scan or photograph each student's sheet so the writing is sharp and the whole
page is visible. PDFs from a scanner app work best.

- **Whole class** – one file per student, named after the student, e.g.
  `Ravi_Kumar.pdf`, `21CS045_Priya.jpg`. Drop all the files at once.
- **One student** – several page photos (or one PDF) for a single student, with
  name and roll number.

Grading runs in the background, roughly 1–2 minutes per student, one student
at a time. You can close the browser or start reviewing finished students
while the rest are graded.

## 4. Review and finalize

Open a student from the list. The scan is on the left, the AI's suggestions on
the right.

- Questions marked **⚠ Check this** need your attention: the writing was hard
  to read, the AI was unsure, an answer was missing, or the sheet contained text
  trying to influence the AI.
- Under each criterion you see the student's words the AI relied on, and its
  mark. **Type a different mark** to override it (changed marks turn yellow).
- Expand **Reading corrections** to see exactly what was read from the page.
- Add a comment if you like, then **✓ Finalize & next**.

Made a mistake? Open the student and choose **Reopen to edit**.

## 5. Download marks

On the exam page, **Download marks (CSV)** gives one row per student with
every question, total, percentage and comment. It opens in Excel.

## Tips

- If you change a question or rubric after grading, use **Re-grade all** on
  the *Questions & rubric* tab (finalized students are kept).
- Wrong student name? Open the student → **Edit name**.
- A sheet shows **Error**? Usually the AI service was not running; press
  **Try again**.
- The AI is an assistant. You are the examiner.
