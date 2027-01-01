# SemTac

**A local-first academic performance and attendance tracker for B.Tech students.**

SemTac helps you manage all 4 academic years (8 semesters) in one place — enter your marks and attendance once, and SemTac automatically calculates where you stand, projects your final scores, tracks attendance safety margins, and estimates SGPA/CGPA once your university's grading scale is configured.

Everything runs locally on your computer with **Python + Streamlit + SQLite**. There are no paid APIs, no cloud sync, no accounts, and no subscriptions.

---

## Problem It Solves

Keeping track of quizzes, labs, assignments, mid-sem, and end-sem marks across 6+ subjects usually ends up scattered across spreadsheets and rough mental math — especially when each subject uses a different marking rule (like *Best 2 of 3* or *Drop lowest 1*).

SemTac solves this by giving you:
- One structured local workspace for all 8 semesters.
- Automatic calculations that respect each subject's individual assessment rules.
- Honest separation between **current standing**, **projected final score**, and **official published results**.
- Exact attendance tracking that ignores cancelled classes and tells you how many classes you can safely miss or must attend to recover.

---

## Features Implemented

### Academic Performance & Marks Engine
- Configure independent assessment categories per subject (e.g., Quizzes, Labs, Assignments, Mid-Sem, End-Sem) with custom weightages.
- Supported calculation rules:
  - **Count all (by total marks)** — marks-weighted (`obtained / max`).
  - **Average all (% equally)** — equal weight per assessment regardless of max marks.
  - **Best N** — averages the highest `N` assessments by percentage.
  - **Drop lowest N** — excludes the lowest `N` assessments by percentage.
- Supports **Graded**, **Pending**, **Absent**, and **Exempted** statuses:
  - *Pending* assessments never count as zero in your current standing.
  - *Absent* assessments count as zero.
  - *Exempted* assessments are excluded from both current standing and projections.
- Shows **Current standing**, **Earned weighted contribution**, **Projected final %** (with an adjustable assumption slider clearly labeled as an assumption), **Worst / Best possible final %**, and a **Target % calculator**.
- Expandable breakdown showing exactly which assessments were counted, dropped, pending, absent, or exempted.
- **Copy Assessment Scheme** from any subject (even across semesters) without overwriting existing categories.
- **Batch-create pending placeholders** (e.g., `Quiz 1` through `Quiz 4`) in one step.
- **Rule History** tracks teacher-announced weightage or rule changes without silently rewriting historical marks.

### SGPA & CGPA Tracking
- Credit-weighted semester percentage is always available, even before a grading scale is entered.
- **Configurable university grading scale** — starts blank; SemTac never invents your university's grade boundaries. (An optional editable 10-point example template is available in Settings only after explicit confirmation.)
- Keeps **Estimated SGPA**, **Projected final SGPA**, and **Official SGPA** strictly separate.
- **Target SGPA Planner** estimates the average grade point needed across remaining credits.
- **CGPA Overview** tracks both Official CGPA and Estimated CGPA across all 8 semesters with a trend chart.
- Official semester results and subject grades can be entered separately after publication.

### Attendance Management
- **Quick Mark All** tab to record `Present`, `Absent`, `Cancelled`, or `Skip` for every active subject on one date.
- **Single Subject & Forecast** tab with exact, rounding-safe calculations for:
  - Current attendance percentage (`Cancelled` classes never count as conducted).
  - Safe additional absences you can afford above your threshold.
  - Consecutive classes required to recover if below threshold.
  - What-if attendance forecasting.
- **Semester Overview** and **Edit / Delete Records** tabs.
- Configurable default attendance threshold saved in Settings.

### Semester & Subject Management
- All 4 academic years and 8 semesters pre-created independently.
- Add, edit, archive, and restore subjects (archiving preserves all marks and attendance).
- Optional academic year labels per semester.

### Data Reliability & UI
- **Local SQLite database** stored on disk with foreign key enforcement and automatic additive schema migrations.
- **Automatic daily local backup** on startup using SQLite's online backup API (keeps the latest 15 auto-backups).
- **Manual backup**, downloadable database copy, **Restore from backup** (automatically creates a pre-restore safety backup), and **Database Integrity Check** in Settings.
- Clean **Apple-inspired dark-mode UI** bound to `127.0.0.1` (localhost only).
- **One-click Windows launcher** (`Start_SemTac.bat`).

---

## Tech Stack

- **Language:** Python 3.10+ (tested on Python 3.14)
- **UI Framework:** [Streamlit](https://streamlit.io/) (`>=1.69.0,<2.0.0`)
- **Database:** SQLite (Python standard library `sqlite3`)
- **Testing:** Python standard library `unittest`

---

## Project Structure

```text
SemTac/
├── .streamlit/
│   └── config.toml          # Dark theme and localhost server config
├── app/
│   ├── engines/
│   │   ├── attendance_engine.py  # Pure-Python attendance & forecast math
│   │   ├── grade_engine.py       # Grading scale, SGPA & CGPA engine
│   │   └── marks_engine.py       # Marks, rules, projections & target math
│   ├── attendance.py        # Attendance page UI
│   ├── backup.py            # SQLite online backup, restore & integrity checks
│   ├── database.py          # Connection helper, schema, migrations & CRUD
│   ├── marks.py             # Marks & performance page UI
│   ├── rule_history.py      # Category rule-change history helpers
│   ├── semesters.py         # Semester & subject management UI
│   ├── services.py          # Shared calculation & scheme-copy helpers
│   ├── settings.py          # Grading scale, threshold & backup settings UI
│   └── sgpa.py              # SGPA, CGPA & official results UI
├── backups/                 # Local DB backups (excluded from Git via .gitignore)
├── data/                    # Local SQLite database (excluded from Git via .gitignore)
├── tests/
│   └── test_semtac.py       # Unit & integration tests (14 tests)
├── .gitignore
├── main.py                  # App entry point, sidebar, theme CSS & Dashboard
├── requirements.txt
└── Start_SemTac.bat         # Windows one-click launcher (for D:\SemTac)
```

---

## Installation (Windows)

1. **Install Python 3.10+** if not already installed ([python.org](https://www.python.org/downloads/)).
2. **Clone the repository:**
   ```powershell
   git clone https://github.com/<your-username>/SemTac.git
   cd SemTac
   ```
3. **Create and activate a virtual environment:**
   ```powershell
   python -m venv .venv
   .venv\Scripts\activate
   ```
4. **Install dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```

---

## Running SemTac Locally

From the project folder:

```powershell
.venv\Scripts\python.exe -m streamlit run main.py
```

Your browser will open automatically at `http://127.0.0.1:8501`.

> **Note on `Start_SemTac.bat`:** The included `Start_SemTac.bat` script assumes the project is located at `D:\SemTac`. If you clone SemTac to a different folder, edit the path inside `Start_SemTac.bat` before double-clicking it.

---

## Running Tests

```powershell
.venv\Scripts\python.exe tests/test_semtac.py -v
```

---

## Database & Privacy

- All academic data is stored locally in `data/semtac.db`, which is **automatically created on first run**.
- Automatic daily backups are saved to `backups/` when the app starts.
- Both `data/*.db` and `backups/*.db` are listed in `.gitignore` so your personal academic records are **never uploaded to GitHub**.

---

## Screenshots

> Screenshots will be added after live semester usage begins.

- *Dashboard* — *(placeholder)*
- *Marks & Projections* — *(placeholder)*
- *Quick Attendance* — *(placeholder)*
- *SGPA & CGPA Overview* — *(placeholder)*

---

## Current Limitations

- **Grading scale is manual:** University grading schemes vary widely, so you must enter your official percentage-to-grade-point boundaries in **Settings → Grading Scale** before SGPA/CGPA estimates activate.
- **Per-subject attendance threshold:** Currently one global attendance threshold applies to all subjects (e.g., 75%); per-subject overrides (e.g., separate lab threshold) are not yet implemented.
- **Single-user, desktop-only:** Designed for personal local use on a PC; no mobile app, cloud sync, or multi-user login.
- **Not yet tested across a full live semester:** Calculation engines pass automated unit tests, and live feedback improvements are planned once the next semester starts.

---

## Future Roadmap

- Per-subject attendance threshold overrides (e.g., lab vs. theory).
- Visual progress bars for attendance and category completion on the Dashboard.
- Color-coded status badges in subject tables.
- Credit-impact hints on the Marks page to help prioritize high-credit courses.
- Optional CSV/JSON export for semester summaries.
- Real app screenshots once live semester data is in place.

---

## Disclaimer

SemTac is an **independent personal student project** built for self-tracking and learning. It is **not affiliated with, endorsed by, or an official application of any university**. Always verify final grades, SGPA, CGPA, and attendance against your university's official portal and records.
