"""
Comprehensive unit and integration tests for SemTac.
Run with:
    D:\\SemTac\\.venv\\Scripts\\python.exe -m unittest D:\\SemTac\\tests\\test_semtac.py -v
"""

import pathlib
import sqlite3
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.backup import check_database_integrity, create_backup, list_backups, restore_backup
from app.engines.attendance_engine import calculate_attendance, forecast_attendance
from app.engines.grade_engine import (
    calculate_cgpa,
    calculate_semester_standing,
    percentage_to_grade,
)
from app.engines.marks_engine import calculate_group, calculate_subject


class TestMarksEngine(unittest.TestCase):
    def test_best_of_n_prompt_example(self):
        group = {"id": 1, "name": "Quizzes", "weightage": 20, "selection_rule": "best", "selection_count": 2}
        assessments = [
            {"id": 1, "name": "Quiz 1", "max_marks": 20, "obtained_marks": 16, "status": "graded"},
            {"id": 2, "name": "Quiz 2", "max_marks": 20, "obtained_marks": 12, "status": "graded"},
            {"id": 3, "name": "Quiz 3", "max_marks": 20, "obtained_marks": 18, "status": "graded"},
        ]
        res = calculate_group(group, assessments)
        self.assertIsNotNone(res)
        self.assertAlmostEqual(res["percentage"], 85.0, places=6)
        self.assertAlmostEqual(res["contribution"], 17.0, places=6)
        self.assertEqual(res["assessments_counted"], 2)
        self.assertEqual(len(res["dropped_items"]), 1)
        self.assertEqual(res["dropped_items"][0]["name"], "Quiz 2")

    def test_drop_lowest_n(self):
        group = {"id": 1, "name": "Quizzes", "weightage": 20, "selection_rule": "drop_lowest", "selection_count": 1}
        assessments = [
            {"id": 1, "name": "Quiz 1", "max_marks": 20, "obtained_marks": 16, "status": "graded"},
            {"id": 2, "name": "Quiz 2", "max_marks": 20, "obtained_marks": 12, "status": "graded"},
            {"id": 3, "name": "Quiz 3", "max_marks": 20, "obtained_marks": 18, "status": "graded"},
        ]
        res = calculate_group(group, assessments)
        self.assertAlmostEqual(res["percentage"], 85.0, places=6)
        self.assertEqual(res["assessments_counted"], 2)

        # Dropping all recorded returns None safely
        group_all_drop = {**group, "selection_count": 3}
        self.assertIsNone(calculate_group(group_all_drop, assessments))

    def test_all_vs_average_different_max_marks(self):
        assessments = [
            {"id": 1, "name": "Short Quiz", "max_marks": 10, "obtained_marks": 5, "status": "graded"},   # 50%
            {"id": 2, "name": "Big Quiz", "max_marks": 40, "obtained_marks": 40, "status": "graded"},    # 100%
        ]
        g_all = {"id": 1, "name": "Tests", "weightage": 30, "selection_rule": "all", "selection_count": 1}
        g_avg = {"id": 2, "name": "Tests", "weightage": 30, "selection_rule": "average", "selection_count": 1}

        res_all = calculate_group(g_all, assessments)
        res_avg = calculate_group(g_avg, assessments)
        self.assertAlmostEqual(res_all["percentage"], 90.0, places=6)   # 45/50
        self.assertAlmostEqual(res_avg["percentage"], 75.0, places=6)   # (50+100)/2

    def test_pending_absent_exempted(self):
        group = {"id": 1, "name": "Labs", "weightage": 20, "selection_rule": "all", "selection_count": 1}
        assessments = [
            {"id": 1, "name": "Lab 1", "max_marks": 10, "obtained_marks": 8, "status": "graded"},
            {"id": 2, "name": "Lab 2", "max_marks": 10, "obtained_marks": None, "status": "pending"},
            {"id": 3, "name": "Lab 3", "max_marks": 10, "obtained_marks": None, "status": "absent"},
            {"id": 4, "name": "Lab 4", "max_marks": 10, "obtained_marks": None, "status": "exempted"},
        ]
        res = calculate_group(group, assessments)
        # Lab 1 (8/10) + Lab 3 absent (0/10) = 8/20 = 40%; Lab 2 pending & Lab 4 exempted ignored
        self.assertAlmostEqual(res["percentage"], 40.0, places=6)
        self.assertEqual(res["assessments_recorded"], 2)
        self.assertEqual(res["assessments_pending"], 1)
        self.assertEqual(res["assessments_absent"], 1)
        self.assertEqual(res["assessments_exempted"], 1)

    def test_weighted_subject_and_projections_and_target(self):
        groups = [
            (
                {"id": 1, "name": "Mid-Sem", "weightage": 30, "selection_rule": "all", "selection_count": 1},
                [{"id": 1, "name": "Mid", "max_marks": 30, "obtained_marks": 24, "status": "graded"}],  # 80% -> 24
            ),
            (
                {"id": 2, "name": "End-Sem", "weightage": 50, "selection_rule": "all", "selection_count": 1},
                [{"id": 2, "name": "End", "max_marks": 50, "obtained_marks": None, "status": "pending"}],
            ),
            (
                {"id": 3, "name": "Assignments", "weightage": 20, "selection_rule": "all", "selection_count": 1},
                [{"id": 3, "name": "A1", "max_marks": 20, "obtained_marks": 18, "status": "graded"}],  # 90% -> 18
            ),
        ]
        # Current: (24 + 18) / 50 * 100 = 84%
        # Earned: 42 / 100. Worst (0% end-sem): 42%. Best (100% end-sem): 92%.
        # To hit 80%: need 38/50 = 76% on End-Sem.
        res = calculate_subject(groups, target_percentage=80.0, assumed_future_pct=70.0)
        self.assertAlmostEqual(res["provisional_percentage"], 84.0, places=6)
        self.assertAlmostEqual(res["weighted_contribution"], 42.0, places=6)
        self.assertAlmostEqual(res["worst_final"], 42.0, places=6)
        self.assertAlmostEqual(res["best_final"], 92.0, places=6)
        self.assertAlmostEqual(res["projected_final"], 77.0, places=6)  # 42 + 0.70*50
        self.assertEqual(res["target_info"]["status"], "achievable")
        self.assertAlmostEqual(res["target_info"]["required_pct"], 76.0, places=1)

        # Unachievable target
        res_high = calculate_subject(groups, target_percentage=95.0)
        self.assertEqual(res_high["target_info"]["status"], "unachievable")

        # Guaranteed target
        res_low = calculate_subject(groups, target_percentage=40.0)
        self.assertEqual(res_low["target_info"]["status"], "guaranteed")

    def test_best_of_n_with_pending_quiz_bounds(self):
        groups = [
            (
                {"id": 1, "name": "Quizzes", "weightage": 100, "selection_rule": "best", "selection_count": 2},
                [
                    {"id": 1, "name": "Q1", "max_marks": 20, "obtained_marks": 16, "status": "graded"},  # 80%
                    {"id": 2, "name": "Q2", "max_marks": 20, "obtained_marks": 12, "status": "graded"},  # 60%
                    {"id": 3, "name": "Q3", "max_marks": 20, "obtained_marks": None, "status": "pending"},
                ],
            )
        ]
        res = calculate_subject(groups, target_percentage=85.0)
        self.assertAlmostEqual(res["provisional_percentage"], 70.0, places=6)
        self.assertAlmostEqual(res["worst_final"], 70.0, places=6)   # Q3=0% dropped -> (80+60)/2
        self.assertAlmostEqual(res["best_final"], 90.0, places=6)    # Q3=100% -> (100+80)/2
        self.assertEqual(res["target_info"]["status"], "achievable")
        self.assertAlmostEqual(res["target_info"]["required_pct"], 90.0, places=1)  # (90+80)/2=85

    def test_only_pending_never_counts_as_zero(self):
        groups = [
            (
                {"id": 1, "name": "Exam", "weightage": 100, "selection_rule": "all", "selection_count": 1},
                [{"id": 1, "name": "Final", "max_marks": 100, "obtained_marks": None, "status": "pending"}],
            )
        ]
        res = calculate_subject(groups)
        self.assertIsNone(res["provisional_percentage"])
        self.assertEqual(res["total_pending"], 1)


class TestGradeAndCGPAEngine(unittest.TestCase):
    SAMPLE_SCALE = [
        {"grade": "O", "min_percentage": 90, "grade_point": 10.0, "is_passing": 1},
        {"grade": "A+", "min_percentage": 80, "grade_point": 9.0, "is_passing": 1},
        {"grade": "A", "min_percentage": 70, "grade_point": 8.0, "is_passing": 1},
        {"grade": "B", "min_percentage": 60, "grade_point": 7.0, "is_passing": 1},
        {"grade": "F", "min_percentage": 0, "grade_point": 0.0, "is_passing": 0},
    ]

    def test_empty_grading_scale_does_not_invent_sgpa(self):
        rows = [
            {"id": 1, "name": "Math", "code": "M1", "credits": 4.0,
             "provisional_percentage": 85.0, "projected_final": 85.0,
             "worst_final": 85.0, "best_final": 85.0,
             "is_final_complete": True, "official_grade": None, "official_grade_point": None}
        ]
        st = calculate_semester_standing(rows, grading_scale=[])
        self.assertFalse(st["scale_ready"])
        self.assertAlmostEqual(st["credit_weighted_pct"], 85.0, places=6)
        self.assertIsNone(st["estimated_sgpa"])

    def test_credit_weighted_sgpa(self):
        rows = [
            {"id": 1, "name": "Math", "code": "M1", "credits": 4.0,
             "provisional_percentage": 85.0, "projected_final": 85.0,
             "worst_final": 85.0, "best_final": 85.0,
             "is_final_complete": True, "official_grade": None, "official_grade_point": None},  # GP=9
            {"id": 2, "name": "CS", "code": "C1", "credits": 2.0,
             "provisional_percentage": 75.0, "projected_final": 75.0,
             "worst_final": 75.0, "best_final": 75.0,
             "is_final_complete": True, "official_grade": None, "official_grade_point": None},  # GP=8
        ]
        st = calculate_semester_standing(rows, self.SAMPLE_SCALE)
        # Credit-weighted %: (85*4 + 75*2) / 6 = 490/6 = 81.6667%
        self.assertAlmostEqual(st["credit_weighted_pct"], 490 / 6, places=4)
        # SGPA: (9*4 + 8*2) / 6 = 52/6 = 8.6667
        self.assertAlmostEqual(st["estimated_sgpa"], 52 / 6, places=4)
        self.assertEqual(percentage_to_grade(90, self.SAMPLE_SCALE)["grade"], "O")

    def test_credit_weighted_cgpa(self):
        entries = [
            {"semester_id": 1, "semester_name": "Sem 1", "credits": 20, "official_sgpa": 8.0, "official_credits": 20, "estimated_sgpa": None, "is_completed": True},
            {"semester_id": 2, "semester_name": "Sem 2", "credits": 24, "official_sgpa": 9.0, "official_credits": 24, "estimated_sgpa": None, "is_completed": True},
            {"semester_id": 3, "semester_name": "Sem 3", "credits": 16, "official_sgpa": None, "official_credits": None, "estimated_sgpa": 7.5, "is_completed": False},
        ]
        cgpa = calculate_cgpa(entries)
        # Official: (8*20 + 9*24) / 44 = 376 / 44 = 8.5455
        self.assertAlmostEqual(cgpa["official_cgpa"], 376 / 44, places=4)
        # Estimated: (376 + 7.5*16) / 60 = 496 / 60 = 8.2667
        self.assertAlmostEqual(cgpa["estimated_cgpa"], 496 / 60, places=4)


class TestAttendanceEngine(unittest.TestCase):
    def test_cancelled_excluded_and_safe_absences(self):
        records = (
            [{"status": "Present"}] * 24
            + [{"status": "Absent"}] * 6
            + [{"status": "Cancelled"}] * 5
        )
        res = calculate_attendance(records, threshold=80.0)
        self.assertEqual(res["conducted"], 30)
        self.assertEqual(res["cancelled"], 5)
        self.assertAlmostEqual(res["percentage"], 80.0, places=6)
        self.assertTrue(res["meeting_requirement"])
        self.assertEqual(res["safe_absences"], 0)

        res75 = calculate_attendance(records, threshold=75.0)
        # 24 / 32 = 75.0% -> can miss 2 safely; 24 / 33 = 72.7%
        self.assertEqual(res75["safe_absences"], 2)

    def test_recovery_and_forecast(self):
        records = [{"status": "Present"}] * 5 + [{"status": "Absent"}] * 5
        res = calculate_attendance(records, threshold=75.0)
        self.assertFalse(res["meeting_requirement"])
        # Need 10 more consecutive: (5+10)/(10+10) = 15/20 = 75%
        self.assertEqual(res["classes_needed"], 10)

        fc = forecast_attendance(5, 5, future_attend=10, future_miss=0, threshold=75.0)
        self.assertAlmostEqual(fc["percentage"], 75.0, places=6)
        self.assertTrue(fc["meeting_requirement"])


class TestBackupAndRestore(unittest.TestCase):
    def test_backup_integrity_and_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = pathlib.Path(tmp)
            db = tdir / "test.db"
            bdir = tdir / "backups"

            conn = sqlite3.connect(str(db))
            conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, val TEXT)")
            conn.execute("INSERT INTO items (val) VALUES ('original')")
            conn.commit()
            conn.close()

            backup_path = create_backup("manual", db_path=db, backup_dir=bdir)
            self.assertTrue(backup_path.exists())
            self.assertTrue(check_database_integrity(backup_path)["ok"])

            # Mutate live DB
            conn = sqlite3.connect(str(db))
            conn.execute("UPDATE items SET val = 'changed'")
            conn.commit()
            conn.close()

            safety = restore_backup(backup_path, db_path=db, backup_dir=bdir)
            self.assertTrue(safety.exists())

            conn = sqlite3.connect(str(db))
            val = conn.execute("SELECT val FROM items").fetchone()[0]
            conn.close()
            self.assertEqual(val, "original")

            backups = list_backups(bdir)
            self.assertGreaterEqual(len(backups), 2)


class TestUsabilityHelpers(unittest.TestCase):
    def test_copy_scheme_and_batch_pending(self):
        import app.database as db_mod
        import app.services as svc_mod

        with tempfile.TemporaryDirectory() as tmp:
            tdb = pathlib.Path(tmp) / "usability.db"
            orig_get_conn = db_mod.get_connection
            orig_svc_conn = svc_mod.get_connection

            def _tmp_conn():
                return orig_get_conn(db_path=tdb)

            db_mod.get_connection = _tmp_conn
            svc_mod.get_connection = _tmp_conn
            try:
                db_mod.initialize_database()
                db_mod.add_subject(3, "Math", "M101", "Prof A", 4.0, "Core")
                db_mod.add_subject(3, "Physics", "P101", "Prof B", 3.0, "Core")
                subjs = [dict(s) for s in db_mod.get_subjects(3)]
                src_id = next(s["id"] for s in subjs if s["code"] == "M101")
                dst_id = next(s["id"] for s in subjs if s["code"] == "P101")

                with _tmp_conn() as conn:
                    conn.execute(
                        """
                        INSERT INTO assessment_groups
                        (subject_id, name, weightage, selection_rule, selection_count)
                        VALUES (?, 'Quizzes', 20, 'best', 2)
                        """,
                        (src_id,),
                    )
                    conn.execute(
                        """
                        INSERT INTO assessment_groups
                        (subject_id, name, weightage, selection_rule, selection_count)
                        VALUES (?, 'End-Sem', 80, 'all', 1)
                        """,
                        (src_id,),
                    )

                # Copy scheme to Physics
                res = svc_mod.copy_assessment_scheme(src_id, dst_id)
                self.assertEqual(res["copied"], ["Quizzes", "End-Sem"])
                self.assertEqual(res["skipped"], [])

                # Copying again safely skips duplicates
                res2 = svc_mod.copy_assessment_scheme(src_id, dst_id)
                self.assertEqual(res2["copied"], [])
                self.assertEqual(res2["skipped"], ["Quizzes", "End-Sem"])

                # Batch-create Quiz 1..4 placeholders in Physics -> Quizzes
                dst_groups = svc_mod.get_subject_groups(dst_id)
                quiz_grp = next(g["id"] for g in dst_groups if g["name"] == "Quizzes")
                b1 = svc_mod.batch_create_pending_assessments(
                    quiz_grp, "Quiz", 1, 4, 20.0, "2026-12-26", "Planned"
                )
                self.assertEqual(b1["created"], ["Quiz 1", "Quiz 2", "Quiz 3", "Quiz 4"])
                self.assertEqual(b1["skipped"], [])

                # Re-running skips existing and adds new Quiz 5
                b2 = svc_mod.batch_create_pending_assessments(
                    quiz_grp, "Quiz", 3, 3, 20.0, "2026-12-26"
                )
                self.assertEqual(b2["created"], ["Quiz 5"])
                self.assertEqual(b2["skipped"], ["Quiz 3", "Quiz 4"])

                # Verify all 5 are pending and never count as zero
                calc = svc_mod.get_subject_calculation(dst_id)
                self.assertEqual(calc["total_pending"], 5)
                self.assertIsNone(calc["provisional_percentage"])
            finally:
                db_mod.get_connection = orig_get_conn
                svc_mod.get_connection = orig_svc_conn


if __name__ == "__main__":
    unittest.main()
