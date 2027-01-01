import streamlit as st

from app.database import (
    delete_official_subject_grade,
    get_grading_scale,
    get_semester_result,
    get_setting,
    get_subjects,
    save_official_subject_grade,
    save_semester_result,
)
from app.services import get_all_semesters_overview, get_semester_performance


def _fmt(val, suffix="", decimals=2, empty="—"):
    if val is None:
        return empty
    return f"{val:.{decimals}f}{suffix}"


def render_sgpa(semester_id, semester_name=""):
    st.title("SGPA & CGPA")
    caption = f"Performance estimates and official results"
    if semester_name:
        caption = f"{semester_name} · {caption}"
    st.caption(caption)

    grading_scale = get_grading_scale()
    scale_ready = len(grading_scale) > 0
    try:
        max_gp = max(float(r["grade_point"]) for r in grading_scale) if scale_ready else float(
            get_setting("max_grade_point", "10.0")
        )
    except ValueError:
        max_gp = 10.0

    if not scale_ready:
        st.warning(
            "Your university grading scale is not configured yet. "
            "SemTac is showing percentages and provisional standings only — "
            "go to **Settings → Grading Scale** to enter your official rules."
        )

    tab_sem, tab_target, tab_official, tab_cgpa = st.tabs([
        "Semester Standing",
        "Target SGPA Planner",
        "Official Results Entry",
        "CGPA Overview",
    ])

    # ---- TAB 1: SEMESTER STANDING ----
    with tab_sem:
        subjects = [dict(s) for s in get_subjects(semester_id)]
        if not subjects:
            st.info("Add subjects first in My Semesters.")
        else:
            standing = get_semester_performance(semester_id)
            official_sem = get_semester_result(semester_id)

            c1, c2, c3, c4 = st.columns(4)
            c1.metric(
                "Current weighted %",
                _fmt(standing["credit_weighted_pct"], "%"),
                help="Credit-weighted average based on graded/absent assessments so far.",
            )
            c2.metric(
                "Estimated SGPA",
                _fmt(standing["estimated_sgpa"]) if scale_ready else "Needs scale",
                help="Calculated from current subject grades using your configured grading scale.",
            )
            c3.metric(
                "Projected final SGPA",
                _fmt(standing["projected_sgpa"]) if scale_ready else "Needs scale",
                help="Assumes each subject keeps its current percentage on remaining weightage.",
            )
            c4.metric(
                "Official SGPA",
                _fmt(
                    float(official_sem["official_sgpa"])
                    if official_sem and official_sem.get("official_sgpa") is not None
                    else None,
                    empty="Not entered",
                ),
            )

            if scale_ready and standing["worst_sgpa"] is not None and standing["best_sgpa"] is not None:
                st.caption(
                    f"Possible final SGPA range across remaining assessments: "
                    f"**{standing['worst_sgpa']:.2f}** (worst) to **{standing['best_sgpa']:.2f}** (best). "
                    "Projected SGPA assumes current percentages continue on remaining weightage."
                )

            st.divider()
            st.subheader("Subject-wise breakdown")

            display_rows = []
            for s in standing["subjects"]:
                off_display = "—"
                if s["official_grade_point"] is not None:
                    label = f"{s['official_grade']} " if s["official_grade"] else ""
                    off_display = f"{label}({s['official_grade_point']:.2f})"
                    if s["official_is_legacy"]:
                        off_display += " *"

                display_rows.append({
                    "Subject": f"{s['name']} ({s['code']})",
                    "Credits": s["credits"],
                    "Current %": _fmt(s["provisional_percentage"], "%", empty="No marks"),
                    "Counted Wt.": f"{s['counted_weightage']:.0f}%",
                    "Projected %": _fmt(s["projected_final"], "%", empty="—"),
                    "Est. Grade": s["current_grade"] if (scale_ready and s["current_grade"]) else "—",
                    "Est. GP": _fmt(s["current_gp"]) if scale_ready else "—",
                    "Official": off_display,
                    "Status": (
                        "Official" if s["official_grade_point"] is not None
                        else "Finalized" if s["is_final_complete"]
                        else "In progress"
                    ),
                })

            st.dataframe(display_rows, width="stretch", hide_index=True)
            if any(s["official_is_legacy"] for s in standing["subjects"]):
                st.caption("* Read from an earlier record in the database. You can update it in **Official Results Entry**.")

    # ---- TAB 2: TARGET SGPA PLANNER ----
    with tab_target:
        subjects = [dict(s) for s in get_subjects(semester_id)]
        if not subjects:
            st.info("Add subjects first in My Semesters.")
        elif not scale_ready:
            st.info(
                "Configure your university grading scale in **Settings → Grading Scale** "
                "to use the Target SGPA Planner."
            )
        else:
            st.subheader("Plan your target SGPA")
            default_target = min(max_gp, round(max_gp * 0.85, 2))
            target = st.number_input(
                "Target SGPA",
                min_value=0.0,
                max_value=float(max_gp),
                value=float(default_target),
                step=0.1,
            )
            standing = get_semester_performance(semester_id, target_sgpa=target)
            plan = standing["target_plan"]

            if plan:
                if plan["status"] in ("guaranteed", "achieved"):
                    st.success(plan["message"])
                elif plan["status"] == "unachievable":
                    st.error(plan["message"])
                else:
                    st.info(plan["message"])

                if plan.get("suggested_min_pct") is not None:
                    st.caption(
                        "Note: This assumes equal average grade points across remaining credits. "
                        "Use the **Marks** page for exact subject-level target percentages."
                    )

            st.divider()
            st.subheader("Subject targets vs current standing")
            if plan and plan.get("suggested_min_pct") is not None:
                req_pct = plan["suggested_min_pct"]
                target_rows = []
                for s in standing["subjects"]:
                    if s["official_grade_point"] is not None or s["is_final_complete"]:
                        note = "Locked"
                    elif s["provisional_percentage"] is None:
                        note = f"Aim for ≥ {req_pct:.0f}% overall"
                    elif s["provisional_percentage"] >= req_pct:
                        note = "On track"
                    else:
                        note = f"Below target avg ({s['provisional_percentage']:.1f}% vs {req_pct:.0f}%)"
                    target_rows.append({
                        "Subject": f"{s['name']} ({s['code']})",
                        "Credits": s["credits"],
                        "Current %": _fmt(s["provisional_percentage"], "%", empty="No marks"),
                        "Est. Grade": s["current_grade"] or "—",
                        "Remaining Wt.": f"{s['remaining_weightage']:.0f}%",
                        "Guidance": note,
                    })
                st.dataframe(target_rows, width="stretch", hide_index=True)

    # ---- TAB 3: OFFICIAL RESULTS ENTRY ----
    with tab_official:
        st.subheader("Official semester result")
        st.caption(
            "Enter official university results after they are published. "
            "These are stored separately and never overwrite your marks or estimates."
        )

        existing = get_semester_result(semester_id)
        subjects = [dict(s) for s in get_subjects(semester_id)]
        active_credits = sum(float(s["credits"]) for s in subjects)

        with st.form("official_semester_form"):
            is_completed = st.checkbox(
                "Mark this semester as completed",
                value=bool(existing["is_completed"]) if existing else False,
            )
            col1, col2 = st.columns(2)
            with col1:
                sgpa_text = st.text_input(
                    "Official SGPA (leave blank if not published)",
                    value=(
                        str(existing["official_sgpa"])
                        if existing and existing.get("official_sgpa") is not None
                        else ""
                    ),
                    placeholder="e.g. 8.65",
                )
            with col2:
                credits_text = st.text_input(
                    f"Official total credits (blank uses active: {active_credits:g})",
                    value=(
                        str(existing["official_credits"])
                        if existing and existing.get("official_credits") is not None
                        else ""
                    ),
                    placeholder=f"e.g. {active_credits:g}" if active_credits else "e.g. 20",
                )
            notes = st.text_input(
                "Notes (optional)",
                value=existing.get("notes", "") if existing else "",
                placeholder="e.g. Result declared Jan 2027",
            )
            save_sem = st.form_submit_button("Save official semester result", width="stretch")

            if save_sem:
                err = None
                parsed_sgpa = None
                parsed_credits = None

                if sgpa_text.strip():
                    try:
                        parsed_sgpa = float(sgpa_text.strip())
                        if not (0 <= parsed_sgpa <= max_gp):
                            err = f"Official SGPA must be between 0 and {max_gp:g}."
                    except ValueError:
                        err = "Official SGPA must be a number."

                if credits_text.strip() and not err:
                    try:
                        parsed_credits = float(credits_text.strip())
                        if parsed_credits <= 0:
                            err = "Official credits must be greater than 0."
                    except ValueError:
                        err = "Official credits must be a number."

                if err:
                    st.error(err)
                else:
                    save_semester_result(
                        semester_id, parsed_sgpa, parsed_credits, is_completed, notes
                    )
                    st.success("Official semester result saved.")
                    st.rerun()

        st.divider()
        st.subheader("Official subject grades")

        if not subjects:
            st.info("No active subjects in this semester.")
        else:
            standing = get_semester_performance(semester_id)
            subj_options = {
                s["id"]: f"{s['name']} ({s['code']})" for s in standing["subjects"]
            }
            selected_subj_id = st.selectbox(
                "Select subject",
                list(subj_options.keys()),
                format_func=lambda sid: subj_options[sid],
                key="official_grade_subject",
            )
            selected_subj = next(
                s for s in standing["subjects"] if s["id"] == selected_subj_id
            )

            with st.form("official_subject_grade_form"):
                c1, c2 = st.columns(2)
                with c1:
                    letter = st.text_input(
                        "Official letter grade (optional)",
                        value=selected_subj["official_grade"] or "",
                        placeholder="e.g. A+",
                    )
                with c2:
                    gp_text = st.text_input(
                        "Official grade point",
                        value=(
                            str(selected_subj["official_grade_point"])
                            if selected_subj["official_grade_point"] is not None
                            else ""
                        ),
                        placeholder="e.g. 9.0",
                    )
                g_notes = st.text_input(
                    "Notes (optional)",
                    placeholder="e.g. From marksheet",
                )
                save_g = st.form_submit_button("Save official grade", width="stretch")

                if save_g:
                    if not gp_text.strip():
                        st.error("Enter a grade point.")
                    else:
                        try:
                            gp_val = float(gp_text.strip())
                            if not (0 <= gp_val <= max_gp):
                                st.error(f"Grade point must be between 0 and {max_gp:g}.")
                            else:
                                save_official_subject_grade(
                                    selected_subj_id, letter, gp_val, g_notes
                                )
                                st.success("Official subject grade saved.")
                                st.rerun()
                        except ValueError:
                            st.error("Grade point must be a number.")

            if (
                selected_subj["official_grade_point"] is not None
                and not selected_subj["official_is_legacy"]
            ):
                if st.checkbox("Confirm clearing official grade for this subject", key="clr_og"):
                    if st.button("Clear official grade"):
                        delete_official_subject_grade(selected_subj_id)
                        st.success("Official grade cleared.")
                        st.rerun()

    # ---- TAB 4: CGPA OVERVIEW ----
    with tab_cgpa:
        overview = get_all_semesters_overview()
        cgpa = overview["cgpa"]

        c1, c2, c3, c4 = st.columns(4)
        c1.metric(
            "Official CGPA",
            _fmt(cgpa["official_cgpa"], empty="Not available"),
            help="Credit-weighted across semesters with an official SGPA entered.",
        )
        c2.metric(
            "Official credits",
            f"{cgpa['official_credits']:g}",
            help=f"Across {cgpa['official_semesters']} semester(s) with official SGPA.",
        )
        c3.metric(
            "Estimated CGPA",
            _fmt(cgpa["estimated_cgpa"], empty="Needs scale"),
            help="Uses official SGPA where available, plus estimated SGPA for in-progress semesters.",
        )
        c4.metric(
            "Total credits counted",
            f"{cgpa['estimated_credits']:g}",
        )

        if not overview["scale_ready"] and cgpa["official_cgpa"] is None:
            st.info(
                "Enter official semester SGPAs under **Official Results Entry**, "
                "or configure your grading scale in **Settings** for estimated CGPA."
            )

        st.divider()
        st.subheader("All 8 semesters")

        sem_table = []
        chart_data = {}
        for row in overview["semesters"]:
            display_sgpa = (
                row["official_sgpa"] if row["official_sgpa"] is not None
                else row["estimated_sgpa"]
            )
            if display_sgpa is not None:
                chart_data[f"Sem {row['semester_number']}"] = round(display_sgpa, 2)

            sem_table.append({
                "Semester": row["semester_name"],
                "Academic Year": row["academic_year"] or "—",
                "Subjects": row["subjects_count"],
                "Credits": (
                    f"{row['official_credits']:g} (off.)"
                    if row["official_credits"] is not None
                    else f"{row['credits']:g}"
                ),
                "Current %": _fmt(row["credit_weighted_pct"], "%"),
                "Estimated SGPA": _fmt(row["estimated_sgpa"]),
                "Official SGPA": _fmt(row["official_sgpa"], empty="—"),
                "Status": (
                    "Completed" if row["is_completed"]
                    else "Official entered" if row["official_sgpa"] is not None
                    else "In progress" if row["subjects_count"] > 0
                    else "Upcoming"
                ),
            })

        st.dataframe(sem_table, width="stretch", hide_index=True)

        if chart_data:
            st.subheader("SGPA trend")
            st.bar_chart(chart_data)
