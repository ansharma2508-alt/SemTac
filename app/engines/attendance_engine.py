"""
Pure-Python attendance calculation engine with exact, rounding-safe math.
Cancelled classes never count as conducted classes.
"""

from __future__ import annotations


def calculate_attendance(records: list[dict], threshold: float = 75.0) -> dict:
    threshold = max(1.0, min(100.0, float(threshold)))

    present = sum(1 for r in records if r.get("status") == "Present")
    absent = sum(1 for r in records if r.get("status") == "Absent")
    cancelled = sum(1 for r in records if r.get("status") == "Cancelled")
    conducted = present + absent

    percentage = (present / conducted * 100.0) if conducted > 0 else None

    if conducted == 0:
        return {
            "present": present,
            "absent": absent,
            "cancelled": cancelled,
            "conducted": conducted,
            "percentage": None,
            "threshold": threshold,
            "meeting_requirement": None,
            "safe_absences": 0,
            "classes_needed": 0,
        }

    # Compare with tiny epsilon to avoid IEEE-754 boundary errors like 74.99999999999999
    eps = 1e-9
    meeting = percentage >= threshold - eps

    safe_absences = 0
    classes_needed = 0

    if meeting:
        # Find exact maximum additional absences while keeping attendance >= threshold
        miss = 0
        while (present / (conducted + miss + 1)) * 100.0 >= threshold - eps:
            miss += 1
            if miss > 10000:
                break
        safe_absences = miss
    else:
        # Handle threshold == 100% where recovery is impossible once absent > 0
        if threshold >= 100.0 - eps:
            classes_needed = None
        else:
            attend = 0
            while ((present + attend) / (conducted + attend)) * 100.0 < threshold - eps:
                attend += 1
                if attend > 10000:
                    classes_needed = None
                    break
            else:
                classes_needed = attend

    return {
        "present": present,
        "absent": absent,
        "cancelled": cancelled,
        "conducted": conducted,
        "percentage": percentage,
        "threshold": threshold,
        "meeting_requirement": meeting,
        "safe_absences": safe_absences,
        "classes_needed": classes_needed,
    }


def forecast_attendance(present: int, absent: int,
                        future_attend: int, future_miss: int,
                        threshold: float = 75.0) -> dict:
    """Forecast attendance after attending `future_attend` and missing `future_miss` classes."""
    new_present = max(0, int(present)) + max(0, int(future_attend))
    new_absent = max(0, int(absent)) + max(0, int(future_miss))
    new_total = new_present + new_absent
    new_pct = (new_present / new_total * 100.0) if new_total > 0 else None
    meeting = (new_pct >= float(threshold) - 1e-9) if new_pct is not None else None
    return {
        "present": new_present,
        "absent": new_absent,
        "conducted": new_total,
        "percentage": new_pct,
        "meeting_requirement": meeting,
    }
