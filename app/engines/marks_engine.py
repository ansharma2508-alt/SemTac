"""
Pure-Python academic performance and projection engine for SemTac.

Rules:
- Pending assessments NEVER count as zero in current standing.
- Exempted assessments are excluded from both current and remaining calculations.
- Absent assessments count as 0 marks (0%).
- `all`: Total obtained marks / Total max marks * 100 (marks-weighted).
- `average`: Simple average of normalized percentages (equal-weighted).
- `best`: Average normalized percentage of the highest N recorded assessments.
- `drop_lowest`: Average normalized percentage after dropping the lowest N assessments.
"""

from __future__ import annotations

VALID_RULES = ("all", "best", "drop_lowest", "average")
VALID_STATUSES = ("graded", "pending", "absent", "exempted")

RULE_LABELS = {
    "all": "Count all (by total marks)",
    "average": "Average all (% equally)",
    "best": "Best N",
    "drop_lowest": "Drop lowest N",
}


def _classify_assessments(assessments: list[dict]) -> dict:
    recorded = []
    pending = []
    absent = []
    exempted = []

    for a in assessments:
        status = (a.get("status") or "pending").lower()
        max_marks = float(a.get("max_marks") or 0)
        name = a.get("name", "Untitled")

        if status == "exempted":
            exempted.append({
                "id": a.get("id"),
                "name": name,
                "max_marks": max_marks,
                "obtained_marks": a.get("obtained_marks"),
                "status": "exempted",
                "percentage": None,
            })
            continue

        if max_marks <= 0:
            continue

        if status == "pending":
            pending.append({
                "id": a.get("id"),
                "name": name,
                "max_marks": max_marks,
                "obtained_marks": None,
                "status": "pending",
                "percentage": None,
            })
            continue

        if status == "absent":
            item = {
                "id": a.get("id"),
                "name": name,
                "max_marks": max_marks,
                "obtained_marks": 0.0,
                "status": "absent",
                "percentage": 0.0,
            }
            absent.append(item)
            recorded.append(item)
            continue

        # Graded assessment — guard against None obtained_marks
        raw_obtained = a.get("obtained_marks")
        if raw_obtained is None:
            pending.append({
                "id": a.get("id"),
                "name": name,
                "max_marks": max_marks,
                "obtained_marks": None,
                "status": "pending",
                "percentage": None,
            })
            continue

        obtained = float(raw_obtained)
        pct = (obtained / max_marks) * 100.0
        recorded.append({
            "id": a.get("id"),
            "name": name,
            "max_marks": max_marks,
            "obtained_marks": obtained,
            "status": "graded",
            "percentage": pct,
        })

    return {
        "recorded": recorded,
        "pending": pending,
        "absent": absent,
        "exempted": exempted,
    }


def _apply_rule(rule: str, count: int, items: list[dict]) -> tuple[list[dict], list[dict]]:
    """Return (selected_items, dropped_items)."""
    if not items:
        return [], []

    rule = (rule or "all").lower()
    count = max(1, int(count or 1))

    if rule == "best":
        ranked = sorted(items, key=lambda x: x["percentage"], reverse=True)
        return ranked[:count], ranked[count:]

    if rule == "drop_lowest":
        ranked = sorted(items, key=lambda x: x["percentage"], reverse=True)
        if count >= len(ranked):
            return [], ranked
        return ranked[:-count], ranked[-count:]

    return list(items), []


def _compute_percentage(rule: str, selected: list[dict]) -> float | None:
    if not selected:
        return None
    if (rule or "all").lower() == "all":
        total_max = sum(x["max_marks"] for x in selected)
        if total_max <= 0:
            return None
        total_obt = sum(x["obtained_marks"] for x in selected)
        return (total_obt / total_max) * 100.0
    return sum(x["percentage"] for x in selected) / len(selected)


def _simulate_group_percentage(group: dict, classified: dict,
                               assumed_pct: float) -> float | None:
    """Evaluate group percentage assuming all pending items score assumed_pct%."""
    simulated = list(classified["recorded"])
    for p in classified["pending"]:
        max_m = p["max_marks"]
        simulated.append({
            "id": p["id"],
            "name": p["name"],
            "max_marks": max_m,
            "obtained_marks": max_m * (assumed_pct / 100.0),
            "status": "simulated",
            "percentage": assumed_pct,
        })

    if not simulated:
        return assumed_pct

    selected, _ = _apply_rule(
        group.get("selection_rule", "all"),
        group.get("selection_count", 1),
        simulated,
    )
    if not selected:
        return assumed_pct
    return _compute_percentage(group.get("selection_rule", "all"), selected)


def calculate_group(group: dict, assessments: list[dict]) -> dict | None:
    """
    Calculate a category's current standing and breakdown.
    Returns None if no assessments can be counted yet (only pending/exempted/none).
    """
    classified = _classify_assessments(assessments)
    recorded = classified["recorded"]
    if not recorded:
        return None

    rule = (group.get("selection_rule") or "all").lower()
    count = max(1, int(group.get("selection_count") or 1))
    selected, dropped = _apply_rule(rule, count, recorded)
    if not selected:
        return None

    percentage = _compute_percentage(rule, selected)
    weightage = float(group.get("weightage") or 0.0)
    obtained_total = sum(x["obtained_marks"] for x in selected)
    max_total = sum(x["max_marks"] for x in selected)

    return {
        "group_id": group.get("id"),
        "group_name": group.get("name", ""),
        "rule": rule,
        "selection_count": count,
        "percentage": percentage,
        "weightage": weightage,
        "contribution": percentage * weightage / 100.0,
        "obtained_total": obtained_total,
        "max_total": max_total,
        "assessments_counted": len(selected),
        "assessments_recorded": len(recorded),
        "assessments_dropped": len(dropped),
        "assessments_pending": len(classified["pending"]),
        "assessments_absent": len(classified["absent"]),
        "assessments_exempted": len(classified["exempted"]),
        "selected_items": selected,
        "dropped_items": dropped,
        "pending_items": classified["pending"],
        "exempted_items": classified["exempted"],
        "has_pending": len(classified["pending"]) > 0,
    }


def _simulate_subject_final(prepared_groups: list[tuple[dict, dict]],
                            unallocated_weightage: float,
                            assumed_pct: float,
                            total_scale: float) -> float | None:
    if total_scale <= 0:
        return None
    contribution = 0.0
    for group, classified in prepared_groups:
        weightage = float(group.get("weightage") or 0.0)
        pct = _simulate_group_percentage(group, classified, assumed_pct)
        contribution += (pct if pct is not None else assumed_pct) * weightage / 100.0
    if unallocated_weightage > 0:
        contribution += assumed_pct * unallocated_weightage / 100.0
    return (contribution / total_scale) * 100.0


def calculate_subject(groups: list[tuple[dict, list[dict]]],
                      target_percentage: float | None = None,
                      assumed_future_pct: float | None = None) -> dict:
    """
    Calculate a subject's complete current standing, projections, and target plan.

    Parameters
    ----------
    groups : list of (group_dict, assessments_list)
    target_percentage : optional target final percentage (0-100)
    assumed_future_pct : optional user assumption for pending/unassessed items (0-100).
        If None, uses the current provisional percentage as the assumption
        (and flags this explicitly via `assumption_source`).
    """
    group_results = []
    all_groups_status = []
    prepared_groups = []

    total_contribution = 0.0
    counted_weightage = 0.0
    configured_weightage = 0.0
    total_obtained_raw = 0.0
    total_max_raw = 0.0
    total_pending = 0
    total_absent = 0
    total_exempted = 0
    total_recorded = 0
    has_incomplete_group = False

    for group, assessments in groups:
        weightage = float(group.get("weightage") or 0.0)
        configured_weightage += weightage
        classified = _classify_assessments(assessments)
        prepared_groups.append((group, classified))

        total_pending += len(classified["pending"])
        total_absent += len(classified["absent"])
        total_exempted += len(classified["exempted"])
        total_recorded += len(classified["recorded"])

        for item in classified["recorded"]:
            total_obtained_raw += item["obtained_marks"]
            total_max_raw += item["max_marks"]

        result = calculate_group(group, assessments)

        is_started = len(classified["recorded"]) > 0
        is_finalized = (
            is_started
            and len(classified["pending"]) == 0
            and result is not None
        )

        if not is_finalized:
            has_incomplete_group = True

        all_groups_status.append({
            "group_id": group.get("id"),
            "group_name": group.get("name", ""),
            "weightage": weightage,
            "rule": (group.get("selection_rule") or "all").lower(),
            "selection_count": max(1, int(group.get("selection_count") or 1)),
            "recorded_count": len(classified["recorded"]),
            "pending_count": len(classified["pending"]),
            "absent_count": len(classified["absent"]),
            "exempted_count": len(classified["exempted"]),
            "is_finalized": is_finalized,
            "percentage": result["percentage"] if result else None,
            "contribution": result["contribution"] if result else 0.0,
            "obtained_total": result["obtained_total"] if result else 0.0,
            "max_total": result["max_total"] if result else 0.0,
            "selected_items": result["selected_items"] if result else [],
            "dropped_items": result["dropped_items"] if result else [],
            "pending_items": classified["pending"],
            "exempted_items": classified["exempted"],
        })

        if result is not None:
            group_results.append(result)
            total_contribution += result["contribution"]
            counted_weightage += result["weightage"]

    provisional_percentage = (
        (total_contribution / counted_weightage) * 100.0
        if counted_weightage > 0
        else None
    )

    unallocated_weightage = max(0.0, 100.0 - configured_weightage)
    weightage_overflow = configured_weightage > 100.001
    total_scale = configured_weightage if weightage_overflow else 100.0

    # Remaining weightage that can still change final score
    remaining_weightage = unallocated_weightage
    for status in all_groups_status:
        if not status["is_finalized"]:
            if status["recorded_count"] == 0:
                remaining_weightage += status["weightage"]
            else:
                total_items = status["recorded_count"] + status["pending_count"]
                frac = status["pending_count"] / total_items if total_items > 0 else 1.0
                remaining_weightage += status["weightage"] * frac

    has_remaining = (unallocated_weightage > 0.001) or has_incomplete_group
    is_final_complete = (
        configured_weightage > 0
        and not weightage_overflow
        and not has_remaining
        and provisional_percentage is not None
    )

    # Best & worst possible final percentages (accurate simulation!)
    if configured_weightage > 0:
        worst_final = _simulate_subject_final(
            prepared_groups, unallocated_weightage, 0.0, total_scale
        )
        best_final = _simulate_subject_final(
            prepared_groups, unallocated_weightage, 100.0, total_scale
        )
    else:
        worst_final = None
        best_final = None

    # Expected / projected final percentage
    if is_final_complete:
        assumed_used = None
        assumption_source = "All assessments complete — no assumption needed."
        projected_final = provisional_percentage
    elif assumed_future_pct is not None:
        assumed_used = max(0.0, min(100.0, float(assumed_future_pct)))
        assumption_source = f"Assumes {assumed_used:.1f}% on remaining assessments/weightage."
        projected_final = (
            _simulate_subject_final(
                prepared_groups, unallocated_weightage, assumed_used, total_scale
            )
            if configured_weightage > 0 else None
        )
    elif provisional_percentage is not None:
        assumed_used = provisional_percentage
        assumption_source = (
            f"Assumes you maintain your current {provisional_percentage:.1f}% "
            "on remaining assessments/weightage."
        )
        projected_final = _simulate_subject_final(
            prepared_groups, unallocated_weightage, assumed_used, total_scale
        )
    else:
        assumed_used = None
        assumption_source = "No graded assessments yet to base a projection on."
        projected_final = None

    # Target calculator
    target_info = None
    if target_percentage is not None and configured_weightage > 0:
        target = max(0.0, min(100.0, float(target_percentage)))
        if worst_final is not None and worst_final >= target - 1e-9:
            target_info = {
                "target": target,
                "status": "guaranteed",
                "required_pct": 0.0,
                "message": f"Target {target:.1f}% is already guaranteed (worst possible is {worst_final:.2f}%).",
            }
        elif best_final is not None and best_final < target - 1e-9:
            target_info = {
                "target": target,
                "status": "unachievable",
                "required_pct": None,
                "message": f"Target {target:.1f}% is not achievable (best possible is {best_final:.2f}%).",
            }
        else:
            lo, hi = 0.0, 100.0
            for _ in range(60):
                mid = (lo + hi) / 2.0
                val = _simulate_subject_final(
                    prepared_groups, unallocated_weightage, mid, total_scale
                )
                if val is not None and val >= target:
                    hi = mid
                else:
                    lo = mid
            req = round(hi, 2)
            target_info = {
                "target": target,
                "status": "achievable",
                "required_pct": req,
                "message": (
                    f"You need about {req:.2f}% average across remaining "
                    f"assessments/weightage to reach {target:.1f}%."
                ),
            }

    return {
        "groups": group_results,
        "all_groups": all_groups_status,
        "weighted_contribution": total_contribution,
        "counted_weightage": counted_weightage,
        "configured_weightage": configured_weightage,
        "unallocated_weightage": unallocated_weightage,
        "weightage_overflow": weightage_overflow,
        "remaining_weightage": remaining_weightage,
        "provisional_percentage": provisional_percentage,
        "obtained_total_raw": total_obtained_raw,
        "max_total_raw": total_max_raw,
        "total_recorded": total_recorded,
        "total_pending": total_pending,
        "total_absent": total_absent,
        "total_exempted": total_exempted,
        "has_remaining": has_remaining,
        "is_final_complete": is_final_complete,
        "worst_final": worst_final,
        "best_final": best_final,
        "projected_final": projected_final,
        "assumed_future_pct": assumed_used,
        "assumption_source": assumption_source,
        "target_info": target_info,
    }
