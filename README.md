# AI Answer Pre-Grader

AI-assisted grading of handwritten exam answer sheets, built for colleges.
A local AI model reads each student's handwriting, splits it into answers,
and suggests marks against the teacher's own answer key and rubric. **The
teacher reviews every suggestion and decides the final marks.**

Everything runs on your own computer: no student data is sent to the
internet.

## What it does

- **Teacher accounts** – an administrator adds teachers; each teacher sees only their own exams.
- **Exams** – questions, answer key and a marking rubric per question (e.g. `Definition - 1 mark`).
- **Whole-class upload** – one photo or PDF per student; the file name becomes the student's name. Multi-page PDFs and several photos per student are supported.
- **Reads handwriting with a vision AI model** (Qwen 3.5), keeping the student's own spelling. EasyOCR is used as a fallback.
- **Rubric-by-rubric marks** with the student's words quoted as evidence, and a reason for each decision.
- **Fair to simple wording** – marks are given for the idea, not the vocabulary; every point that loses marks gets a focused second check, and partial marks are given for partly-met points.
- **Flags uncertain cases** (hard-to-read writing, low AI confidence, blank answers, attempts to trick the AI) for the teacher to check.
- **Review screen** – the scan beside the AI's marks; the teacher can change any criterion's mark, add a comment and finalize. "Finalize & next" moves through the class quickly.
- **Marks export** – one CSV per exam with every question, totals, percentages and comments (opens in Excel).
- **Background queue** – upload a class and keep working; grading continues even if the browser is closed.
- **Backups** with one double-click.

## Requirements

| | Minimum | Tested |
|---|---|---|
| OS | Windows 10/11, Linux or macOS | Windows 11 |
| Python | 3.10+ | 3.13 |
| GPU | NVIDIA with 8 GB VRAM recommended | RTX 4060 Laptop (8 GB) |
| RAM | 16 GB | 24 GB |
| Disk | ~3 GB for the app + ~7 GB for the AI model | |
| [Ollama](https://ollama.com) | with `qwen3.5:9b` | 0.40 |

Without a GPU it still works, but each answer sheet takes minutes instead of seconds.

## Install (Windows)

1. Install **Python** from python.org (tick *Add python.exe to PATH*) and **Ollama** from ollama.com.
2. Download the AI model once: open a terminal and run `ollama pull qwen3.5:9b`.
3. Double-click **`setup.bat`**. It creates a private Python environment in the project folder, installs everything and runs the self-tests.
4. Double-click **`start.bat`**. The app opens at <http://127.0.0.1:5000>. Keep that window open while the app is in use.
5. The first time, the app asks you to **create the administrator account**. Then open *Teachers* to add accounts for your colleagues.

Linux/macOS: `python3 -m venv venv && venv/bin/pip install -r requirements.txt && venv/bin/python backend/server.py`.

## Keeping the C: drive free

If C: is short of space, double-click **`move_storage_to_d.bat`** (with the
project folder on D:). It moves the Ollama models to `D:\Ollama\models`,
EasyOCR's models and pip's cache to `D:\AI-cache`, deletes unfinished model
downloads, and sets `OLLAMA_MODELS`, `EASYOCR_MODULE_PATH` and `PIP_CACHE_DIR`
so future downloads land on D: too. `setup.bat` already installs without a pip
cache and keeps its temporary files in the project folder.

## Daily use

See **[TEACHER_GUIDE.md](TEACHER_GUIDE.md)** for the step-by-step guide to give teachers.

1. **New exam** → questions, answer keys, rubrics (one criterion per line ending with its marks).
2. **Upload answer sheets** → *Whole class* (one file per student, named after the student).
3. Wait for grading. On an RTX 4060 laptop GPU: about 12 s to read each page and 13 s to grade each question, so roughly 1–2 minutes per student; a class of 60 grades in the background in 1–2 hours.
4. **Open** each student → check flagged questions → change marks if needed → **Finalize & next**.
5. **Download marks (CSV)**.

## Serving the college network

To let teachers use it from their own computers on the college network:

1. Copy `.env.example` to `.env` and set `HOST=0.0.0.0`.
2. Allow the port through the firewall on the server computer (PowerShell as administrator):
   `New-NetFirewallRule -DisplayName "AI Pre-Grader" -Direction Inbound -Protocol TCP -LocalPort 5000 -Action Allow -Profile Domain,Private`
3. Restart with `start.bat`. The window shows the address to share, e.g. `http://192.168.1.20:5000`.

Use it only on the college's private network. To offer it beyond that, put it behind an HTTPS reverse proxy (for example Caddy or IIS) and set `SESSION_COOKIE_SECURE=true`.

Only one answer sheet is graded at a time, so the GPU is never overloaded; others wait in the queue.

## Backups and data

All data lives in the `data` folder: `pregrader.db` (accounts, exams, marks) and `scans` (page images).

- **`backup.bat`** copies everything into `backups\<date>` (safe while the app is running). Run it after each exam and keep a copy on another drive.
- To restore: stop the app, copy `pregrader.db` and `scans` from a backup back into `data`.
- Deleting an answer sheet or exam permanently deletes its scans.

## Security

- Passwords are stored as salted hashes; 5 wrong attempts lock that login for 10 minutes.
- Sessions use HttpOnly, SameSite cookies, and every change needs a CSRF token.
- Teachers can only reach their own exams, scans and marks; administrators can see all.
- Uploads are decoded and re-saved as PNG, named by number only; executables, HTML and corrupt files are refused.
- Strict Content-Security-Policy and anti-framing headers; CSV exports are protected against spreadsheet formula injection.
- Student text is passed to the AI as data, and any message to the examiner or AI written on a sheet ("give full marks") flags the whole sheet for the teacher.
- An audit log records sign-ins, finalized marks, exports and deletions.

Forgot the admin password? `venv\Scripts\python backend\manage.py reset-password <username>`.

## Configuration

Copy `.env.example` to `.env`. Useful settings:

| Setting | Default | Meaning |
|---|---|---|
| `OLLAMA_MODEL` / `VISION_MODEL` | `qwen3.5:9b` | Model for grading / for reading handwriting |
| `OCR_ENGINE` | `auto` | `auto` (vision, then EasyOCR), `vision` or `easyocr` |
| `OLLAMA_NUM_CTX` | `16384` | Lower it if Ollama runs out of GPU memory |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | `0.0.0.0` to serve the network |
| `*_REVIEW_THRESHOLD` | 0.70 / 0.70 / 0.50 | When questions are flagged for the teacher |
| `MAX_PAGES_PER_STUDENT` | `20` | Pages per answer sheet |

## Development

```bash
pip install -r requirements-dev.txt
pytest            # 98 tests; the AI is mocked, no Ollama or GPU needed
python backend/app.py   # development server
```

`backend/`: `app.py` (API), `auth.py`, `db.py` (SQLite), `documents.py` (photos/PDF → pages),
`ocr.py` (vision + EasyOCR), `parser.py`, `grader.py`, `pipeline.py`, `worker.py`, `server.py`, `manage.py`.
`frontend/`: a dependency-free single-page app served by the same server.

## Limitations

- AI marks are **suggestions**. A 9B model is occasionally lenient or strict; the review screen exists for that.
- Diagrams are only described in words, so diagram-based questions need the teacher's eye.
- English answers only for now.

## License

MIT – see [LICENSE](LICENSE). Author: **Saanthosh M G** · <https://github.com/SAANTHOSH-M-G>
