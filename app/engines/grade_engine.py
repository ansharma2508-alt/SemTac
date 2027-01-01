"""
Pure-Python grading, SGPA, and CGPA engine for SemTac.

Never invents a university grading scale: all grade boundaries come from
the user's configured grading_scale table.
"""

from __future__ import annotations


def percentage_to_grade(percentage: float | None,
                        grading_scale: list[dict]) -> dict | None:
    """
    Map a percentage (0-100) to the matching rule in grading_scale.
    Returns None if percentage is None or grading_scale is empty.
    """
    if percentage is None or not grading_scale:
        return None

    ordered = sorted(
        grading_scale,
        key=lambda r: (float(r["min_percentage"]), float(r["grade_point"])),
        reverse=True,
    )

    for row in ordered:
        if percentage >= float(row["min_percentage"]) - 1e-9:
            return {
                "grade": row["grade"],
                "grade_point": float(row["grade_point"]),
                "min_percentage": float(row["min_percentage"]),
                "is_passing": bool(row.get("is_passing", 1)),
                "description": row.get("description", ""),
            }

    # Below lowest defined boundary -> lowest row
    lowest = ordered[-1]
    return {
        "grade": lowest["grade"],
        "grade_point": float(lowest["grade_point"]),
        "min_percentage": float(lowest["min_percentage"]),
        "is_passing": bool(lowest.get("is_passing", 0)),
        "description": lowest.get("description", ""),
    }


def calculate_sgpa_from_items(items: list[dict]) -> float | None:
    """
    Credit-weighted SGPA from items containing {'credits': float, 'grade_point': float | None}.
    Returns None if no item has a valid grade_point and positive credits.
    """
    total_credits = 0.0
    total_points = 0.0
    for item in items:
        gp = item.get("grade_point")
        cr = float(item.get("credits") or 0.0)
        if gp is None or cr <= 0:
            continue
        total_credits += cr
        total_points += cr * float(gp)

    if total_credits <= 0:
        return None
    return total_points / total_credits


def calculate_semester_standing(subject_rows: list[dict],
                                grading_scale: list[dict],
                                target_sgpa: float | None = None) -> dict:
    """
    Compute semester-level metrics from per-subject dicts:
      {
        "id": int,
        "name": str,
        "code": str,
        "credits": float,
        "provisional_percentage": float | None,
        "projected_final": float | None,
        "worst_final": float | None,
        "best_final": float | None,
        "is_final_complete": bool,
        "official_grade": str | None,
        "official_grade_point": float | None,
      }
    """
    scale_ready = len(grading_scale) > 0
    total_semester_credits = sum(float(s["credits"]) for s in subject_rows)

    pct_credits = 0.0
    pct_weighted_sum = 0.0
    proj_pct_credits = 0.0
    proj_pct_sum = 0.0

    current_gp_items = []
    projected_gp_items = []
    worst_gp_items = []
    best_gp_items = []
    official_gp_items = []

    enriched = []
    for s in subject_rows:
        credits = float(s["credits"])
        prov = s.get("provisional_percentage")
        proj = s.get("projected_final")
        worst = s.get("worst_final")
        best = s.get("best_final")
        off_gp = s.get("official_grade_point")

        if prov is not None and credits > 0:
            pct_credits += credits
            pct_weighted_sum += prov * credits

        if proj is not None and credits > 0:
            proj_pct_credits += credits
            proj_pct_sum += proj * credits

        cur_grade = percentage_to_grade(prov, grading_scale) if scale_ready else None
        proj_grade = percentage_to_grade(proj, grading_scale) if scale_ready else None
        worst_grade = percentage_to_grade(worst, grading_scale) if scale_ready else None
        best_grade = percentage_to_grade(best, grading_scale) if scale_ready else None

        if off_gp is not None:
            official_gp_items.append({"credits": credits, "grade_point": float(off_gp)})

        if cur_grade is not None:
            current_gp_items.append({"credits": credits, "grade_point": cur_grade["grade_point"]})
        if proj_grade is not None:
            projected_gp_items.append({"credits": credits, "grade_point": proj_grade["grade_point"]})
        if worst_grade is not None:
            worst_gp_items.append({"credits": credits, "grade_point": worst_grade["grade_point"]})
        if best_grade is not None:
            best_gp_items.append({"credits": credits, "grade_point": best_grade["grade_point"]})

        enriched.append({
            **s,
            "current_grade": cur_grade["grade"] if cur_grade else None,
            "current_gp": cur_grade["grade_point"] if cur_grade else None,
            "projected_grade": proj_grade["grade"] if proj_grade else None,
            "projected_gp": proj_grade["grade_point"] if proj_grade else None,
            "worst_gp": worst_grade["grade_point"] if worst_grade else None,
            "best_gp": best_grade["grade_point"] if best_grade else None,
        })

    credit_weighted_pct = pct_weighted_sum / pct_credits if pct_credits > 0 else None
    projected_weighted_pct = proj_pct_sum / proj_pct_credits if proj_pct_credits > 0 else None

    estimated_sgpa = calculate_sgpa_from_items(current_gp_items) if scale_ready else None
    projected_sgpa = calculate_sgpa_from_items(projected_gp_items) if scale_ready else None
    worst_sgpa = calculate_sgpa_from_items(worst_gp_items) if scale_ready else None
    best_sgpa = calculate_sgpa_from_items(best_gp_items) if scale_ready else None
    official_from_subjects = calculate_sgpa_from_items(official_gp_items)

    # Target SGPA planner
    target_plan = None
    if target_sgpa is not None and scale_ready and total_semester_credits > 0:
        locked_points = 0.0
        locked_credits = 0.0
        open_subjects = []
        for row in enriched:
            credits = float(row["credits"])
            if row.get("official_grade_point") is not None:
                locked_points += credits * float(row["official_grade_point"])
                locked_credits += credits
            elif row.get("is_final_complete") and row.get("current_gp") is not None:
                locked_points += credits * float(row["current_gp"])
                locked_credits += credits
            else:
                open_subjects.append(row)

        open_credits = sum(float(s["credits"]) for s in open_subjects)
        needed_total_points = float(target_sgpa) * total_semester_credits
        needed_open_points = needed_total_points - locked_points
        max_gp = max(float(r["grade_point"]) for r in grading_scale)

        if open_credits <= 0:
            actual = locked_points / locked_credits if locked_credits > 0 else 0.0
            status = "achieved" if actual >= target_sgpa - 1e-6 else "unachievable"
            target_plan = {
                "target_sgpa": float(target_sgpa),
                "status": status,
                "required_avg_gp": None,
                "message": (
                    f"All subjects are finalized with SGPA {actual:.2f}."
                ),
            }
        else:
            req_gp = needed_open_points / open_credits
            if req_gp <= 0:
                target_plan = {
                    "target_sgpa": float(target_sgpa),
                    "status": "guaranteed",
                    "required_avg_gp": 0.0,
                    "message": f"Target SGPA {target_sgpa:.2f} is already secured.",
                }
            elif req_gp > max_gp + 1e-6:
                target_plan = {
                    "target_sgpa": float(target_sgpa),
                    "status": "unachievable",
                    "required_avg_gp": round(req_gp, 2),
                    "message": (
                        f"Requires an average grade point of {req_gp:.2f} across "
                        f"remaining {open_credits:g} credits, which exceeds the max {max_gp:g}."
                    ),
                }
            else:
                # Find lowest grade rule meeting req_gp
                passing_grades = sorted(
                    [r for r in grading_scale if float(r["grade_point"]) >= req_gp - 1e-9],
                    key=lambda r: float(r["grade_point"]),
                )
                suggested = passing_grades[0] if passing_grades else None
                hint = (
                    f" (approx. grade '{suggested['grade']}' / ≥{suggested['min_percentage']:g}%)"
                    if suggested else ""
                )
                target_plan = {
                    "target_sgpa": float(target_sgpa),
                    "status": "achievable",
                    "required_avg_gp": round(req_gp, 2),
                    "suggested_grade": suggested["grade"] if suggested else None,
                    "suggested_min_pct": float(suggested["min_percentage"]) if suggested else None,
                    "open_credits": open_credits,
                    "message": (
                        f"You need an average grade point of {req_gp:.2f} across "
                        f"{open_credits:g} remaining credits{hint}."
                    ),
                }

    return {
        "scale_ready": scale_ready,
        "subjects": enriched,
        "total_semester_credits": total_semester_credits,
        "counted_pct_credits": pct_credits,
        "credit_weighted_pct": credit_weighted_pct,
        "projected_weighted_pct": projected_weighted_pct,
        "estimated_sgpa": estimated_sgpa,
        "projected_sgpa": projected_sgpa,
        "worst_sgpa": worst_sgpa,
        "best_sgpa": best_sgpa,
        "official_sgpa_from_subjects": official_from_subjects,
        "subjects_with_marks": sum(
            1 for s in subject_rows if s.get("provisional_percentage") is not None
        ),
        "target_plan": target_plan,
    }


def calculate_cgpa(semester_entries: list[dict]) -> dict:
    """
    Calculate Official CGPA and Estimated CGPA across semesters.

    Each entry:
      {
        "semester_id": int,
        "semester_name": str,
        "credits": float,              # total credits (official if set, else active subjects)
        "official_sgpa": float | None,
        "official_credits": float | None,
        "estimated_sgpa": float | None,
        "is_completed": bool,
      }
    """
    off_weighted = 0.0
    off_credits = 0.0
    off_sem_count = 0

    est_weighted = 0.0
    est_credits = 0.0
    est_sem_count = 0

    for entry in semester_entries:
        off_sgpa = entry.get("official_sgpa")
        off_cr = entry.get("official_credits")
        active_cr = float(entry.get("credits") or 0.0)
        est_sgpa = entry.get("estimated_sgpa")

        if off_sgpa is not None:
            cr = float(off_cr) if off_cr and float(off_cr) > 0 else active_cr
            if cr > 0:
                off_weighted += float(off_sgpa) * cr
                off_credits += cr
                off_sem_count += 1
                est_weighted += float(off_sgpa) * cr
                est_credits += cr
                est_sem_count += 1
                continue

        if est_sgpa is not None and active_cr > 0:
            est_weighted += float(est_sgpa) * active_cr
            est_credits += active_cr
            est_sem_count += 1

    return {
        "official_cgpa": (off_weighted / off_credits) if off_credits > 0 else None,
        "official_credits": off_credits,
        "official_semesters": off_sem_count,
        "estimated_cgpa": (est_weighted / est_credits) if est_credits > 0 else None,
        "estimated_credits": est_credits,
        "estimated_semesters": est_sem_count,
    }
