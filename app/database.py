import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "semtac.db"

DATA_DIR.mkdir(exist_ok=True)


class _ClosingConnection(sqlite3.Connection):
    """SQLite connection that commits/rolls back AND closes on context exit."""

    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            return super().__exit__(exc_type, exc_val, exc_tb)
        finally:
            self.close()


def get_connection(db_path: Path = DB_PATH):
    conn = sqlite3.connect(str(db_path), timeout=10, factory=_ClosingConnection)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _table_columns(conn, table_name: str) -> set[str]:
    return {
        row["name"]
        for row in conn.execute(f'PRAGMA table_info("{table_name}")').fetchall()
    }


def initialize_database():
    with get_connection() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS semesters (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                year_number INTEGER NOT NULL,
                semester_number INTEGER NOT NULL,
                name TEXT NOT NULL,
                academic_year TEXT DEFAULT '',
                UNIQUE(year_number, semester_number)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS subjects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                semester_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                code TEXT NOT NULL,
                faculty TEXT DEFAULT '',
                credits REAL NOT NULL,
                subject_type TEXT NOT NULL,
                is_archived INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (semester_id) REFERENCES semesters(id),
                UNIQUE(semester_id, code)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS assessment_groups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                weightage REAL NOT NULL,
                selection_rule TEXT NOT NULL DEFAULT 'all',
                selection_count INTEGER NOT NULL DEFAULT 1,
                FOREIGN KEY (subject_id) REFERENCES subjects(id),
                UNIQUE(subject_id, name)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS assessments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                max_marks REAL NOT NULL,
                obtained_marks REAL,
                status TEXT NOT NULL DEFAULT 'pending',
                assessment_date TEXT,
                notes TEXT DEFAULT '',
                FOREIGN KEY (group_id)
                    REFERENCES assessment_groups(id)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS rule_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER NOT NULL,
                group_id INTEGER NOT NULL,
                category_name TEXT NOT NULL,
                old_weightage REAL,
                new_weightage REAL,
                old_selection_rule TEXT,
                new_selection_rule TEXT,
                old_selection_count INTEGER,
                new_selection_count INTEGER,
                effective_date TEXT NOT NULL,
                reason TEXT NOT NULL,
                changed_at TEXT NOT NULL DEFAULT
                    (datetime('now', 'localtime')),
                FOREIGN KEY (subject_id) REFERENCES subjects(id),
                FOREIGN KEY (group_id) REFERENCES assessment_groups(id)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS attendance_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER NOT NULL,
                session_date TEXT NOT NULL,
                status TEXT NOT NULL,
                notes TEXT DEFAULT '',
                FOREIGN KEY (subject_id) REFERENCES subjects(id)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)

        # Grading scale intentionally starts EMPTY until user configures
        # their official university grading rules.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS grading_scale (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                grade TEXT NOT NULL UNIQUE,
                min_percentage REAL NOT NULL,
                grade_point REAL NOT NULL,
                is_passing INTEGER NOT NULL DEFAULT 1,
                description TEXT DEFAULT ''
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS semester_results (
                semester_id INTEGER PRIMARY KEY,
                official_sgpa REAL,
                official_credits REAL,
                is_completed INTEGER NOT NULL DEFAULT 0,
                notes TEXT DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT
                    (datetime('now', 'localtime')),
                FOREIGN KEY (semester_id) REFERENCES semesters(id)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS official_subject_grades (
                subject_id INTEGER PRIMARY KEY,
                letter_grade TEXT DEFAULT '',
                grade_point REAL,
                notes TEXT DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT
                    (datetime('now', 'localtime')),
                FOREIGN KEY (subject_id) REFERENCES subjects(id)
            )
        """)

        # Safe additive migrations for older databases.
        if "is_archived" not in _table_columns(conn, "subjects"):
            conn.execute("""
                ALTER TABLE subjects
                ADD COLUMN is_archived INTEGER NOT NULL DEFAULT 0
            """)

        if "academic_year" not in _table_columns(conn, "semesters"):
            conn.execute("""
                ALTER TABLE semesters
                ADD COLUMN academic_year TEXT DEFAULT ''
            """)

        if "notes" not in _table_columns(conn, "attendance_records"):
            conn.execute("""
                ALTER TABLE attendance_records
                ADD COLUMN notes TEXT DEFAULT ''
            """)

        # Create the eight B.Tech semesters if missing.
        for year in range(1, 5):
            for semester in range(1, 3):
                number = (year - 1) * 2 + semester
                conn.execute("""
                    INSERT OR IGNORE INTO semesters
                    (year_number, semester_number, name)
                    VALUES (?, ?, ?)
                """, (
                    year,
                    number,
                    f"Year {year} - Semester {number}"
                ))

        # Default app settings (INSERT OR IGNORE never overwrites user values).
        default_settings = {
            "attendance_threshold": "75",
            "current_semester_id": "3",
            "max_grade_point": "10.0",
            "grading_scheme_name": "Not configured",
            "university_name": "",
            "program_name": "B.Tech",
        }
        for key, value in default_settings.items():
            conn.execute(
                "INSERT OR IGNORE INTO app_settings (key, value) VALUES (?, ?)",
                (key, value),
            )


# ---- Settings helpers ----

def get_setting(key: str, default: str = "") -> str:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT value FROM app_settings WHERE key = ?",
            (key,),
        ).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO app_settings (key, value)
            VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, str(value)),
        )


def get_attendance_threshold() -> float:
    try:
        val = float(get_setting("attendance_threshold", "75"))
        if 1 <= val <= 100:
            return val
    except ValueError:
        pass
    return 75.0


# ---- Grading scale helpers ----

def get_grading_scale() -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM grading_scale
            ORDER BY min_percentage DESC, grade_point DESC
            """
        ).fetchall()
        return [dict(r) for r in rows]


def save_grading_rule(grade: str, min_percentage: float, grade_point: float,
                      is_passing: bool = True, description: str = "",
                      rule_id: int | None = None) -> None:
    grade = grade.strip()
    if not grade:
        raise ValueError("Grade label cannot be empty.")
    if not (0 <= min_percentage <= 100):
        raise ValueError("Minimum percentage must be between 0 and 100.")
    if grade_point < 0:
        raise ValueError("Grade point cannot be negative.")

    with get_connection() as conn:
        if rule_id is None:
            conn.execute(
                """
                INSERT INTO grading_scale
                (grade, min_percentage, grade_point, is_passing, description)
                VALUES (?, ?, ?, ?, ?)
                """,
                (grade, float(min_percentage), float(grade_point),
                 1 if is_passing else 0, description.strip()),
            )
        else:
            conn.execute(
                """
                UPDATE grading_scale
                SET grade = ?, min_percentage = ?, grade_point = ?,
                    is_passing = ?, description = ?
                WHERE id = ?
                """,
                (grade, float(min_percentage), float(grade_point),
                 1 if is_passing else 0, description.strip(), rule_id),
            )


def delete_grading_rule(rule_id: int) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM grading_scale WHERE id = ?", (rule_id,))


def replace_grading_scale(rows: list[dict]) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM grading_scale")
        for row in rows:
            conn.execute(
                """
                INSERT INTO grading_scale
                (grade, min_percentage, grade_point, is_passing, description)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    row["grade"].strip(),
                    float(row["min_percentage"]),
                    float(row["grade_point"]),
                    1 if row.get("is_passing", True) else 0,
                    row.get("description", "").strip(),
                ),
            )


# ---- Semester & Subject helpers ----

def get_semesters():
    with get_connection() as conn:
        return conn.execute("""
            SELECT * FROM semesters
            ORDER BY semester_number
        """).fetchall()


def update_semester_info(semester_id: int, academic_year: str) -> None:
    with get_connection() as conn:
        conn.execute(
            "UPDATE semesters SET academic_year = ? WHERE id = ?",
            (academic_year.strip(), semester_id),
        )


def get_subjects(semester_id, include_archived=False):
    with get_connection() as conn:
        if include_archived:
            return conn.execute("""
                SELECT * FROM subjects
                WHERE semester_id = ?
                ORDER BY name
            """, (semester_id,)).fetchall()

        return conn.execute("""
            SELECT * FROM subjects
            WHERE semester_id = ? AND is_archived = 0
            ORDER BY name
        """, (semester_id,)).fetchall()


def add_subject(semester_id, name, code, faculty, credits, subject_type):
    if credits <= 0:
        raise ValueError("Credits must be greater than 0.")
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO subjects
            (semester_id, name, code, faculty, credits, subject_type)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            semester_id,
            name.strip(),
            code.strip().upper(),
            faculty.strip(),
            float(credits),
            subject_type
        ))


def update_subject(subject_id, semester_id, name, code,
                   faculty, credits, subject_type):
    if credits <= 0:
        raise ValueError("Credits must be greater than 0.")
    with get_connection() as conn:
        cursor = conn.execute("""
            UPDATE subjects
            SET name = ?, code = ?, faculty = ?,
                credits = ?, subject_type = ?
            WHERE id = ? AND semester_id = ?
        """, (
            name.strip(),
            code.strip().upper(),
            faculty.strip(),
            float(credits),
            subject_type,
            subject_id,
            semester_id
        ))
        return cursor.rowcount > 0


def archive_subject(subject_id, semester_id):
    with get_connection() as conn:
        cursor = conn.execute("""
            UPDATE subjects
            SET is_archived = 1
            WHERE id = ? AND semester_id = ?
        """, (subject_id, semester_id))
        return cursor.rowcount > 0


def restore_subject(subject_id, semester_id):
    with get_connection() as conn:
        cursor = conn.execute("""
            UPDATE subjects
            SET is_archived = 0
            WHERE id = ? AND semester_id = ?
        """, (subject_id, semester_id))
        return cursor.rowcount > 0


# ---- Official semester & subject results ----

def get_semester_result(semester_id: int) -> dict | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM semester_results WHERE semester_id = ?",
            (semester_id,),
        ).fetchone()
        return dict(row) if row else None


def get_all_semester_results() -> dict[int, dict]:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM semester_results").fetchall()
        return {row["semester_id"]: dict(row) for row in rows}


def save_semester_result(semester_id: int, official_sgpa: float | None,
                         official_credits: float | None, is_completed: bool,
                         notes: str = "") -> None:
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO semester_results
            (semester_id, official_sgpa, official_credits, is_completed, notes, updated_at)
            VALUES (?, ?, ?, ?, ?, datetime('now', 'localtime'))
            ON CONFLICT(semester_id) DO UPDATE SET
                official_sgpa = excluded.official_sgpa,
                official_credits = excluded.official_credits,
                is_completed = excluded.is_completed,
                notes = excluded.notes,
                updated_at = datetime('now', 'localtime')
            """,
            (
                semester_id,
                official_sgpa,
                official_credits,
                1 if is_completed else 0,
                notes.strip(),
            ),
        )


def get_official_subject_grades(semester_id: int) -> dict[int, dict]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT og.*
            FROM official_subject_grades og
            JOIN subjects s ON og.subject_id = s.id
            WHERE s.semester_id = ?
            """,
            (semester_id,),
        ).fetchall()
        result = {row["subject_id"]: dict(row) for row in rows}

        # Read-only fallback check of legacy subject_grades table if it exists,
        # without modifying or deleting it.
        has_legacy = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='subject_grades'"
        ).fetchone()
        if has_legacy:
            legacy_rows = conn.execute(
                """
                SELECT sg.subject_id, sg.grade_point
                FROM subject_grades sg
                JOIN subjects s ON sg.subject_id = s.id
                WHERE s.semester_id = ?
                """,
                (semester_id,),
            ).fetchall()
            for row in legacy_rows:
                if row["subject_id"] not in result:
                    result[row["subject_id"]] = {
                        "subject_id": row["subject_id"],
                        "letter_grade": "",
                        "grade_point": row["grade_point"],
                        "notes": "Imported from earlier record",
                        "updated_at": "",
                        "is_legacy": True,
                    }
        return result


def save_official_subject_grade(subject_id: int, letter_grade: str,
                                grade_point: float | None,
                                notes: str = "") -> None:
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO official_subject_grades
            (subject_id, letter_grade, grade_point, notes, updated_at)
            VALUES (?, ?, ?, ?, datetime('now', 'localtime'))
            ON CONFLICT(subject_id) DO UPDATE SET
                letter_grade = excluded.letter_grade,
                grade_point = excluded.grade_point,
                notes = excluded.notes,
                updated_at = datetime('now', 'localtime')
            """,
            (subject_id, letter_grade.strip(), grade_point, notes.strip()),
        )


def delete_official_subject_grade(subject_id: int) -> None:
    with get_connection() as conn:
        conn.execute(
            "DELETE FROM official_subject_grades WHERE subject_id = ?",
            (subject_id,),
        )
