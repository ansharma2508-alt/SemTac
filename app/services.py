"""
Shared data-loading and calculation helpers so Dashboard, Marks,
Attendance, and SGPA & CGPA always use the exact same rules.
"""

from __future__ import annotations

from app.database import (
    get_all_semester_results,
    get_attendance_threshold,
    get_connection,
    get_grading_scale,
    get_official_subject_grades,
    get_semesters,
    get_subjects,
)
from app.engines.attendance_engine import calculate_attendance
from app.engines.grade_engine import calculate_cgpa, calculate_semester_standing
from app.engines.marks_engine import calculate_subject


def get_subject_groups(subject_id: int) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM assessment_groups
            WHERE subject_id = ? AND name != '__simple_entries__'
            ORDER BY id
            """,
            (subject_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_subject_calculation(subject_id: int,
                            target_percentage: float | None = None,
                            assumed_future_pct: float | None = None) -> dict:
    groups = get_subject_groups(subject_id)
    group_data = []
    with get_connection() as conn:
        for group in groups:
            assessments = conn.execute(
                """
                SELECT * FROM assessments
                WHERE group_id = ?
                ORDER BY assessment_date DESC, id DESC
                """,
                (group["id"],),
            ).fetchall()
            group_data.append((group, [dict(a) for a in assessments]))
    return calculate_subject(
        group_data,
        target_percentage=target_percentage,
        assumed_future_pct=assumed_future_pct,
    )


def get_subject_attendance_summary(subject_id: int,
                                   threshold: float | None = None) -> dict:
    if threshold is None:
        threshold = get_attendance_threshold()
    with get_connection() as conn:
        records = conn.execute(
            """
            SELECT * FROM attendance_records
            WHERE subject_id = ?
            ORDER BY session_date DESC, id DESC
            """,
            (subject_id,),
        ).fetchall()
    return calculate_attendance([dict(r) for r in records], threshold=threshold)


def get_semester_performance(semester_id: int,
                             target_sgpa: float | None = None) -> dict:
    subjects = [dict(s) for s in get_subjects(semester_id)]
    grading_scale = get_grading_scale()
    official_grades = get_official_subject_grades(semester_id)

    rows = []
    for subject in subjects:
        calc = get_subject_calculation(subject["id"])
        off = official_grades.get(subject["id"])
        rows.append({
            "id": subject["id"],
            "name": subject["name"],
            "code": subject["code"],
            "credits": float(subject["credits"]),
            "subject_type": subject["subject_type"],
            "provisional_percentage": calc["provisional_percentage"],
            "projected_final": calc["projected_final"],
            "worst_final": calc["worst_final"],
            "best_final": calc["best_final"],
            "counted_weightage": calc["counted_weightage"],
            "configured_weightage": calc["configured_weightage"],
            "remaining_weightage": calc["remaining_weightage"],
            "total_pending": calc["total_pending"],
            "is_final_complete": calc["is_final_complete"],
            "official_grade": off["letter_grade"] if off else None,
            "official_grade_point": (
                float(off["grade_point"])
                if off and off.get("grade_point") is not None
                else None
            ),
            "official_is_legacy": bool(off.get("is_legacy")) if off else False,
        })

    standing = calculate_semester_standing(
        rows, grading_scale, target_sgpa=target_sgpa
    )
    return standing


def get_all_semesters_overview() -> dict:
    semesters = [dict(s) for s in get_semesters()]
    saved_results = get_all_semester_results()
    grading_scale = get_grading_scale()

    entries = []
    for sem in semesters:
        sem_id = sem["id"]
        standing = get_semester_performance(sem_id)
        official = saved_results.get(sem_id)

        active_credits = standing["total_semester_credits"]
        official_sgpa = (
            float(official["official_sgpa"])
            if official and official.get("official_sgpa") is not None
            else None
        )
        official_credits = (
            float(official["official_credits"])
            if official and official.get("official_credits") is not None
            else None
        )
        is_completed = bool(official["is_completed"]) if official else False

        entries.append({
            "semester_id": sem_id,
            "semester_number": sem["semester_number"],
            "semester_name": sem["name"],
            "academic_year": sem.get("academic_year") or "",
            "credits": active_credits,
            "official_sgpa": official_sgpa,
            "official_credits": official_credits,
            "estimated_sgpa": standing["estimated_sgpa"],
            "projected_sgpa": standing["projected_sgpa"],
            "credit_weighted_pct": standing["credit_weighted_pct"],
            "subjects_count": len(standing["subjects"]),
            "is_completed": is_completed,
            "notes": official.get("notes", "") if official else "",
        })

    cgpa = calculate_cgpa(entries)
    return {
        "scale_ready": len(grading_scale) > 0,
        "semesters": entries,
        "cgpa": cgpa,
    }


def get_subjects_with_schemes(exclude_subject_id: int | None = None) -> list[dict]:
    """Return all subjects (across all semesters) that have at least one category."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT s.id, s.name, s.code, sem.name AS semester_name,
                   COUNT(g.id) AS group_count,
                   ROUND(SUM(g.weightage), 1) AS total_weightage
            FROM subjects s
            JOIN semesters sem ON s.semester_id = sem.id
            JOIN assessment_groups g ON g.subject_id = s.id
            WHERE g.name != '__simple_entries__'
            GROUP BY s.id
            ORDER BY sem.semester_number DESC, s.name
            """
        ).fetchall()
    result = [dict(r) for r in rows]
    if exclude_subject_id is not None:
        result = [r for r in result if r["id"] != exclude_subject_id]
    return result


def copy_assessment_scheme(source_subject_id: int, target_subject_id: int) -> dict:
    """
    Copy assessment categories (name, weightage, rule, count) from source to target.
    Existing categories in the target (case-insensitive match) are skipped safely.
    """
    if source_subject_id == target_subject_id:
        raise ValueError("Source and target subject must be different.")

    source_groups = get_subject_groups(source_subject_id)
    if not source_groups:
        raise ValueError("Source subject has no assessment categories to copy.")

    target_existing = {
        g["name"].strip().lower() for g in get_subject_groups(target_subject_id)
    }

    copied = []
    skipped = []
    with get_connection() as conn:
        for g in source_groups:
            if g["name"].strip().lower() in target_existing:
                skipped.append(g["name"])
                continue
            conn.execute(
                """
                INSERT INTO assessment_groups
                (subject_id, name, weightage, selection_rule, selection_count)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    target_subject_id,
                    g["name"].strip(),
                    float(g["weightage"]),
                    g["selection_rule"],
                    int(g["selection_count"]),
                ),
            )
            copied.append(g["name"])
            target_existing.add(g["name"].strip().lower())

    return {"copied": copied, "skipped": skipped}


def batch_create_pending_assessments(group_id: int, prefix: str,
                                     start_num: int, count: int,
                                     max_marks: float,
                                     assessment_date: str | None = None,
                                     notes: str = "") -> dict:
    """
    Create multiple pending placeholder assessments like 'Quiz 1' .. 'Quiz 4'.
    Never counts as zero; skips names that already exist in the same category.
    """
    clean_prefix = prefix.strip()
    if not clean_prefix:
        raise ValueError("Enter a name prefix (e.g. Quiz, Lab, Assignment).")
    if count < 1 or count > 30:
        raise ValueError("Count must be between 1 and 30.")
    if max_marks <= 0:
        raise ValueError("Maximum marks must be greater than 0.")

    with get_connection() as conn:
        existing_names = {
            row["name"].strip().lower()
            for row in conn.execute(
                "SELECT name FROM assessments WHERE group_id = ?",
                (group_id,),
            ).fetchall()
        }

        created = []
        skipped = []
        for idx in range(int(start_num), int(start_num) + int(count)):
            name = f"{clean_prefix} {idx}"
            if name.lower() in existing_names:
                skipped.append(name)
                continue
            conn.execute(
                """
                INSERT INTO assessments
                (group_id, name, max_marks, obtained_marks, status, assessment_date, notes)
                VALUES (?, ?, ?, NULL, 'pending', ?, ?)
                """,
                (group_id, name, float(max_marks), assessment_date, notes.strip()),
            )
            created.append(name)
            existing_names.add(name.lower())

    return {"created": created, "skipped": skipped}
