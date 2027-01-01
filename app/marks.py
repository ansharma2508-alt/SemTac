from datetime import date
import sqlite3
import streamlit as st

from app.database import (
    get_connection,
    get_grading_scale,
    get_official_subject_grades,
    get_subjects,
)
from app.engines.grade_engine import percentage_to_grade
from app.engines.marks_engine import RULE_LABELS, VALID_RULES, VALID_STATUSES
from app.rule_history import get_rule_history, initialize_rule_history, save_rule_change
from app.services import (
    batch_create_pending_assessments,
    copy_assessment_scheme,
    get_subject_calculation,
    get_subject_groups,
    get_subjects_with_schemes,
)


def _get_records(subject_id: int) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT a.id, a.name, a.assessment_date,
                   a.max_marks, a.obtained_marks, a.status, a.notes,
                   g.name AS category, g.id AS group_id
            FROM assessments a
            JOIN assessment_groups g ON a.group_id = g.id
            WHERE g.subject_id = ?
            ORDER BY a.assessment_date DESC, a.id DESC
            """,
            (subject_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def _fmt_rule(rule: str, count: int) -> str:
    label = RULE_LABELS.get(rule, rule.replace("_", " ").title())
    if rule in ("best", "drop_lowest"):
        return f"{label} ({count})"
    return label


def render_marks(semester_id: int, semester_name: str = ""):
    initialize_rule_history()

    st.title("Marks & Performance")
    if semester_name:
        st.caption(f"{semester_name} · Automatic calculation of current standing and projections.")

    subjects = [dict(s) for s in get_subjects(semester_id)]
    if not subjects:
        st.info("Add subjects first in My Semesters.")
        return

    subject_options = {
        s["id"]: f"{s['name']} ({s['code']})" for s in subjects
    }
    subject_id = st.selectbox(
        "Select subject",
        list(subject_options.keys()),
        format_func=lambda sid: subject_options[sid],
        key="marks_subject_select",
    )
    subject = next(s for s in subjects if s["id"] == subject_id)
    groups = get_subject_groups(subject_id)
    grading_scale = get_grading_scale()
    official_grades = get_official_subject_grades(semester_id)
    official_subj = official_grades.get(subject_id)

    tab_overview, tab_entries, tab_categories, tab_history = st.tabs([
        "Overview & Projections",
        "Add & Edit Marks",
        "Categories & Rules",
        "Rule History",
    ])

    # ---- TAB 1: OVERVIEW & PROJECTIONS ----
    with tab_overview:
        if not groups:
            st.info(
                "No assessment categories configured for this subject yet. "
                "Go to the **Categories & Rules** tab to add your marking scheme."
            )
        else:
            base_calc = get_subject_calculation(subject_id)

            if base_calc["weightage_overflow"]:
                st.error(
                    f"Configured category weightages add up to "
                    f"{base_calc['configured_weightage']:.1f}% (exceeds 100%). "
                    "Fix this in **Categories & Rules** for accurate projections."
                )
            elif base_calc["unallocated_weightage"] > 0.001:
                st.warning(
                    f"Configured weightage: {base_calc['configured_weightage']:.1f}%. "
                    f"**{base_calc['unallocated_weightage']:.1f}%** is not yet allocated to any category."
                )

            # Key standing cards
            c1, c2, c3, c4 = st.columns(4)
            c1.metric(
                "Current standing",
                f"{base_calc['provisional_percentage']:.2f}%"
                if base_calc["provisional_percentage"] is not None else "No marks",
                help="Normalized percentage based on graded and absent assessments so far.",
            )
            c2.metric(
                "Weighted earned",
                f"{base_calc['weighted_contribution']:.2f} / 100",
                help=f"Earned across {base_calc['counted_weightage']:.1f}% counted weightage.",
            )
            c3.metric(
                "Projected final",
                f"{base_calc['projected_final']:.2f}%"
                if base_calc["projected_final"] is not None else "—",
                help=base_calc["assumption_source"],
            )

            off_label = "Not entered"
            if official_subj and official_subj.get("grade_point") is not None:
                lg = f"{official_subj['letter_grade']} " if official_subj.get("letter_grade") else ""
                off_label = f"{lg}({float(official_subj['grade_point']):.2f})"
            elif grading_scale and base_calc["provisional_percentage"] is not None:
                est_g = percentage_to_grade(base_calc["provisional_percentage"], grading_scale)
                if est_g:
                    off_label = f"Est. {est_g['grade']} ({est_g['grade_point']:.1f})"
            c4.metric(
                "Official grade" if (official_subj and official_subj.get("grade_point") is not None) else "Grade estimate",
                off_label,
            )

            # Status bar distinguishing current / projected / official
            if base_calc["is_final_complete"]:
                st.success(
                    f"All assessments complete (100% weightage finalized). "
                    f"Calculated final percentage: **{base_calc['provisional_percentage']:.2f}%**."
                )
            elif base_calc["provisional_percentage"] is not None:
                best_txt = f"{base_calc['best_final']:.2f}%" if base_calc["best_final"] is not None else "—"
                worst_txt = f"{base_calc['worst_final']:.2f}%" if base_calc["worst_final"] is not None else "—"
                st.caption(
                    f"**Current** uses {base_calc['counted_weightage']:.1f}% weightage "
                    f"(pending: {base_calc['total_pending']}, absent: {base_calc['total_absent']}, "
                    f"exempted: {base_calc['total_exempted']}). "
                    f"**Possible final range:** {worst_txt} (worst) – {best_txt} (best). "
                    f"*{base_calc['assumption_source']}*"
                )
            else:
                st.info(
                    "No graded or absent assessments recorded yet. "
                    "Pending assessments do not count as zero."
                )

            st.divider()
            st.subheader("Category breakdown")

            cat_rows = []
            for g in base_calc["all_groups"]:
                status_text = (
                    "Finalized" if g["is_finalized"]
                    else "In progress" if g["recorded_count"] > 0
                    else "Pending" if g["pending_count"] > 0
                    else "No entries"
                )
                marks_str = (
                    f"{g['obtained_total']:g} / {g['max_total']:g}"
                    if g["max_total"] > 0 else "—"
                )
                cat_rows.append({
                    "Category": g["group_name"],
                    "Weightage": f"{g['weightage']:g}%",
                    "Rule": _fmt_rule(g["rule"], g["selection_count"]),
                    "Counted Marks": marks_str,
                    "Current %": f"{g['percentage']:.2f}%" if g["percentage"] is not None else "—",
                    "Contribution": f"{g['contribution']:.2f}",
                    "Pending": g["pending_count"],
                    "Status": status_text,
                })
            st.dataframe(cat_rows, width="stretch", hide_index=True)

            with st.expander("See which assessments were counted or dropped"):
                for g in base_calc["all_groups"]:
                    st.markdown(f"**{g['group_name']}** ({g['weightage']:g}%, {_fmt_rule(g['rule'], g['selection_count'])})")
                    detail_rows = []
                    for item in g["selected_items"]:
                        detail_rows.append({
                            "Assessment": item["name"],
                            "Marks": f"{item['obtained_marks']:g} / {item['max_marks']:g}",
                            "Percentage": f"{item['percentage']:.2f}%",
                            "Result": "Counted (absent = 0)" if item["status"] == "absent" else "Counted",
                        })
                    for item in g["dropped_items"]:
                        detail_rows.append({
                            "Assessment": item["name"],
                            "Marks": f"{item['obtained_marks']:g} / {item['max_marks']:g}",
                            "Percentage": f"{item['percentage']:.2f}%",
                            "Result": "Dropped by rule",
                        })
                    for item in g["pending_items"]:
                        detail_rows.append({
                            "Assessment": item["name"],
                            "Marks": f"— / {item['max_marks']:g}",
                            "Percentage": "—",
                            "Result": "Pending (not counted)",
                        })
                    for item in g["exempted_items"]:
                        detail_rows.append({
                            "Assessment": item["name"],
                            "Marks": f"— / {item['max_marks']:g}",
                            "Percentage": "—",
                            "Result": "Exempted (excluded)",
                        })
                    if detail_rows:
                        st.dataframe(detail_rows, width="stretch", hide_index=True)
                    else:
                        st.caption("No assessments recorded in this category yet.")

            # Interactive projection & target calculator
            st.divider()
            st.subheader("What-if projection & target calculator")

            col_a, col_b = st.columns(2)
            with col_a:
                default_assume = (
                    round(base_calc["provisional_percentage"], 1)
                    if base_calc["provisional_percentage"] is not None
                    else 75.0
                )
                assumed_pct = st.slider(
                    "Assumed average % in remaining assessments",
                    min_value=0.0,
                    max_value=100.0,
                    value=float(max(0.0, min(100.0, default_assume))),
                    step=0.5,
                    key=f"assume_{subject_id}",
                    help="Explicit assumption used to calculate expected final percentage below.",
                )
            with col_b:
                target_pct = st.number_input(
                    "Target final percentage (%)",
                    min_value=0.0,
                    max_value=100.0,
                    value=75.0,
                    step=1.0,
                    key=f"target_{subject_id}",
                )

            sim_calc = get_subject_calculation(
                subject_id,
                target_percentage=target_pct,
                assumed_future_pct=assumed_pct,
            )

            sc1, sc2, sc3 = st.columns(3)
            sc1.metric(
                "Expected final (at assumption)",
                f"{sim_calc['projected_final']:.2f}%"
                if sim_calc["projected_final"] is not None else "—",
            )
            sc2.metric(
                "Worst possible (0% left)",
                f"{sim_calc['worst_final']:.2f}%"
                if sim_calc["worst_final"] is not None else "—",
            )
            sc3.metric(
                "Best possible (100% left)",
                f"{sim_calc['best_final']:.2f}%"
                if sim_calc["best_final"] is not None else "—",
            )
            st.caption(f"Assumption: {sim_calc['assumption_source']}")

            if sim_calc["target_info"]:
                tinfo = sim_calc["target_info"]
                if tinfo["status"] == "guaranteed":
                    st.success(tinfo["message"])
                elif tinfo["status"] == "unachievable":
                    st.error(tinfo["message"])
                else:
                    st.info(tinfo["message"])

    # ---- TAB 2: ADD & EDIT MARKS ----
    with tab_entries:
        if not groups:
            st.info("Create at least one category in **Categories & Rules** before entering marks.")
        else:
            st.subheader("Add an assessment or mark")
            group_options = {
                g["id"]: f"{g['name']} ({g['weightage']:g}%)" for g in groups
            }

            add_status = st.radio(
                "Assessment status",
                list(VALID_STATUSES),
                horizontal=True,
                format_func=lambda s: {
                    "graded": "Graded",
                    "pending": "Pending (not yet graded)",
                    "absent": "Absent (counts as 0)",
                    "exempted": "Exempted (excluded)",
                }[s],
                key=f"add_status_{subject_id}",
            )

            with st.form(f"add_mark_entry_{subject_id}"):
                c1, c2 = st.columns(2)
                with c1:
                    group_id = st.selectbox(
                        "Category",
                        list(group_options.keys()),
                        format_func=lambda gid: group_options[gid],
                    )
                    assessment_name = st.text_input(
                        "Assessment name",
                        placeholder="e.g. Quiz 1, Mid-Sem, Lab 3",
                    )
                with c2:
                    assessment_date = st.date_input("Date", value=date.today())
                    total_marks = st.number_input(
                        "Maximum marks",
                        min_value=0.5,
                        value=20.0,
                        step=0.5,
                    )

                if add_status == "graded":
                    obtained_marks = st.number_input(
                        "Obtained marks",
                        min_value=0.0,
                        value=0.0,
                        step=0.5,
                    )
                else:
                    obtained_marks = None
                    st.caption(
                        "Obtained marks are not needed for pending, absent, or exempted assessments."
                    )

                notes = st.text_input(
                    "Notes (optional)",
                    placeholder="e.g. Chapter 1-3, bonus included",
                )

                submitted = st.form_submit_button("Save assessment", width="stretch")

                if submitted:
                    if not assessment_name.strip():
                        st.error("Enter an assessment name.")
                    elif add_status == "graded" and obtained_marks > total_marks:
                        st.error("Obtained marks cannot exceed maximum marks.")
                    else:
                        with get_connection() as conn:
                            conn.execute(
                                """
                                INSERT INTO assessments
                                (group_id, name, max_marks, obtained_marks,
                                 status, assessment_date, notes)
                                VALUES (?, ?, ?, ?, ?, ?, ?)
                                """,
                                (
                                    group_id,
                                    assessment_name.strip(),
                                    float(total_marks),
                                    float(obtained_marks) if add_status == "graded" else None,
                                    add_status,
                                    assessment_date.isoformat(),
                                    notes.strip(),
                                ),
                            )
                        st.success("Assessment saved. Academic standing updated.")
                        st.rerun()

            with st.expander("Batch-create pending placeholders (e.g. Quiz 1–4)"):
                st.caption(
                    "Add multiple upcoming assessments at once as **Pending** so your "
                    "projections stay accurate. Pending assessments never count as zero."
                )
                with st.form(f"batch_pending_form_{subject_id}"):
                    bc1, bc2 = st.columns(2)
                    with bc1:
                        b_group_id = st.selectbox(
                            "Category",
                            list(group_options.keys()),
                            format_func=lambda gid: group_options[gid],
                            key=f"batch_grp_{subject_id}",
                        )
                        b_prefix = st.text_input(
                            "Name prefix",
                            value="Quiz",
                            placeholder="e.g. Quiz, Lab, Assignment",
                            key=f"batch_prefix_{subject_id}",
                        )
                    with bc2:
                        b_start = st.number_input("Start number", min_value=1, value=1, step=1)
                        b_count = st.number_input("How many to add", min_value=1, max_value=30, value=4, step=1)
                    bc3, bc4 = st.columns(2)
                    with bc3:
                        b_max = st.number_input("Max marks each", min_value=0.5, value=20.0, step=0.5)
                    with bc4:
                        b_note = st.text_input("Notes (optional)", placeholder="e.g. Planned for semester")

                    if st.form_submit_button("Create pending placeholders", width="stretch"):
                        try:
                            res = batch_create_pending_assessments(
                                b_group_id,
                                b_prefix,
                                int(b_start),
                                int(b_count),
                                float(b_max),
                                assessment_date=date.today().isoformat(),
                                notes=b_note,
                            )
                            if res["created"]:
                                msg = f"Created {len(res['created'])} pending assessment(s): {', '.join(res['created'])}."
                                if res["skipped"]:
                                    msg += f" Skipped existing: {', '.join(res['skipped'])}."
                                st.success(msg)
                                st.rerun()
                            else:
                                st.info(
                                    "All requested names already exist in this category "
                                    f"({', '.join(res['skipped'])})."
                                )
                        except ValueError as exc:
                            st.error(str(exc))

        st.divider()
        st.subheader("Recorded assessments")

        records = _get_records(subject_id)
        if not records:
            st.info("No assessments recorded for this subject yet.")
        else:
            table_rows = []
            for r in records:
                status = (r["status"] or "pending").lower()
                if status == "graded" and r["obtained_marks"] is not None:
                    marks_str = f"{float(r['obtained_marks']):g} / {float(r['max_marks']):g}"
                    pct_str = f"{(float(r['obtained_marks']) / float(r['max_marks']) * 100):.1f}%"
                elif status == "absent":
                    marks_str = f"0 / {float(r['max_marks']):g}"
                    pct_str = "0.0%"
                else:
                    marks_str = f"— / {float(r['max_marks']):g}"
                    pct_str = "—"

                table_rows.append({
                    "Assessment": r["name"],
                    "Category": (
                        "Older entries" if r["category"] == "__simple_entries__"
                        else r["category"]
                    ),
                    "Status": status.title(),
                    "Marks": marks_str,
                    "%": pct_str,
                    "Date": r["assessment_date"] or "—",
                    "Notes": r.get("notes") or "",
                })
            st.dataframe(table_rows, width="stretch", hide_index=True)

            st.divider()
            st.subheader("Edit or delete an assessment")

            record_options = {
                r["id"]: f"{r['name']} — {r['category']} ({r['status'].title()})"
                for r in records
            }
            selected_id = st.selectbox(
                "Choose an entry",
                list(record_options.keys()),
                format_func=lambda rid: record_options[rid],
                key=f"edit_marks_entry_{subject_id}",
            )
            selected_record = next(r for r in records if r["id"] == selected_id)

            try:
                existing_date = date.fromisoformat(selected_record["assessment_date"])
            except (ValueError, TypeError):
                existing_date = date.today()

            cur_status = (selected_record["status"] or "graded").lower()
            if cur_status not in VALID_STATUSES:
                cur_status = "pending"

            edit_status = st.radio(
                "Status",
                list(VALID_STATUSES),
                index=VALID_STATUSES.index(cur_status),
                horizontal=True,
                format_func=lambda s: s.title(),
                key=f"edit_status_{selected_id}",
            )

            all_group_options = {g["id"]: g["name"] for g in groups}
            cur_group_id = selected_record["group_id"]
            if cur_group_id not in all_group_options:
                all_group_options[cur_group_id] = (
                    "Older entries"
                    if selected_record["category"] == "__simple_entries__"
                    else selected_record["category"]
                )

            with st.form(f"edit_mark_entry_{selected_id}"):
                c1, c2 = st.columns(2)
                with c1:
                    new_name = st.text_input("Assessment name", value=selected_record["name"])
                    new_group_id = st.selectbox(
                        "Category",
                        list(all_group_options.keys()),
                        index=list(all_group_options.keys()).index(cur_group_id),
                        format_func=lambda gid: all_group_options[gid],
                    )
                with c2:
                    new_date = st.date_input("Date", value=existing_date)
                    new_total = st.number_input(
                        "Maximum marks",
                        min_value=0.5,
                        value=max(0.5, float(selected_record["max_marks"])),
                        step=0.5,
                    )

                if edit_status == "graded":
                    existing_obt = (
                        float(selected_record["obtained_marks"])
                        if selected_record["obtained_marks"] is not None
                        else 0.0
                    )
                    new_obtained = st.number_input(
                        "Obtained marks",
                        min_value=0.0,
                        value=max(0.0, existing_obt),
                        step=0.5,
                    )
                else:
                    new_obtained = None
                    st.caption("Obtained marks will be cleared for non-graded status.")

                new_notes = st.text_input(
                    "Notes (optional)",
                    value=selected_record.get("notes") or "",
                )

                if st.form_submit_button("Update assessment", width="stretch"):
                    if not new_name.strip():
                        st.error("Assessment name cannot be empty.")
                    elif edit_status == "graded" and new_obtained > new_total:
                        st.error("Obtained marks cannot exceed maximum marks.")
                    else:
                        with get_connection() as conn:
                            conn.execute(
                                """
                                UPDATE assessments
                                SET group_id = ?, name = ?, assessment_date = ?,
                                    max_marks = ?, obtained_marks = ?,
                                    status = ?, notes = ?
                                WHERE id = ?
                                """,
                                (
                                    new_group_id,
                                    new_name.strip(),
                                    new_date.isoformat(),
                                    float(new_total),
                                    float(new_obtained) if edit_status == "graded" else None,
                                    edit_status,
                                    new_notes.strip(),
                                    selected_id,
                                ),
                            )
                        st.success("Assessment updated.")
                        st.rerun()

            confirm_delete = st.checkbox(
                "I confirm that I want to delete this assessment entry.",
                key=f"confirm_del_mark_{selected_id}",
            )
            if st.button("Delete assessment", disabled=not confirm_delete):
                with get_connection() as conn:
                    conn.execute("DELETE FROM assessments WHERE id = ?", (selected_id,))
                st.success("Assessment deleted.")
                st.rerun()

    # ---- TAB 3: CATEGORIES & RULES ----
    with tab_categories:
        st.subheader("Assessment scheme for this subject")

        if groups:
            total_weightage = sum(float(g["weightage"]) for g in groups)
            st.dataframe(
                [
                    {
                        "Category": g["name"],
                        "Weightage": f"{g['weightage']:g}%",
                        "Rule": _fmt_rule(g["selection_rule"], int(g["selection_count"])),
                    }
                    for g in groups
                ],
                width="stretch",
                hide_index=True,
            )

            if total_weightage > 100.001:
                st.error(
                    f"Total category weightage is {total_weightage:g}%. It exceeds 100%."
                )
            elif total_weightage < 99.999:
                st.warning(
                    f"Configured weightage: {total_weightage:g}%. "
                    f"{100 - total_weightage:g}% is not yet allocated."
                )
            else:
                st.success("Total weightage is 100%.")

        with st.expander("Add an assessment category", expanded=not groups):
            add_rule_choice = st.selectbox(
                "Calculation rule",
                list(VALID_RULES),
                format_func=lambda x: RULE_LABELS[x],
                key=f"add_cat_rule_{subject_id}",
            )
            with st.form(f"add_assessment_category_{subject_id}"):
                c1, c2 = st.columns(2)
                with c1:
                    group_name = st.text_input(
                        "Category name",
                        placeholder="e.g. Quizzes, Mid-Sem, Lab, End-Sem",
                    )
                with c2:
                    weightage = st.number_input(
                        "Weightage (%)",
                        min_value=0.5,
                        max_value=100.0,
                        value=20.0,
                        step=0.5,
                    )
                count = 1
                if add_rule_choice in ("best", "drop_lowest"):
                    count = st.number_input(
                        "Number of assessments (N)",
                        min_value=1,
                        value=2,
                        step=1,
                    )

                if st.form_submit_button("Add category", width="stretch"):
                    if not group_name.strip():
                        st.error("Enter a category name.")
                    elif group_name.strip() == "__simple_entries__":
                        st.error("This category name is reserved.")
                    elif any(g["name"].lower() == group_name.strip().lower() for g in groups):
                        st.error("This category already exists.")
                    else:
                        with get_connection() as conn:
                            conn.execute(
                                """
                                INSERT INTO assessment_groups
                                (subject_id, name, weightage, selection_rule, selection_count)
                                VALUES (?, ?, ?, ?, ?)
                                """,
                                (subject_id, group_name.strip(), float(weightage),
                                 add_rule_choice, int(count)),
                            )
                        st.success("Category added.")
                        st.rerun()

        scheme_sources = get_subjects_with_schemes(exclude_subject_id=subject_id)
        if scheme_sources:
            with st.expander("Copy assessment scheme from another subject"):
                st.caption(
                    "Copies categories, weightages, and calculation rules from another subject. "
                    "Categories that already exist here are skipped safely (no marks are affected)."
                )
                src_options = {
                    r["id"]: (
                        f"{r['name']} ({r['code']}) — {r['semester_name']} "
                        f"[{r['group_count']} categories, {r['total_weightage']:g}%]"
                    )
                    for r in scheme_sources
                }
                with st.form(f"copy_scheme_form_{subject_id}"):
                    src_id = st.selectbox(
                        "Copy from subject",
                        list(src_options.keys()),
                        format_func=lambda sid: src_options[sid],
                    )
                    if st.form_submit_button("Copy assessment scheme", width="stretch"):
                        try:
                            res = copy_assessment_scheme(src_id, subject_id)
                            if res["copied"]:
                                msg = f"Copied {len(res['copied'])} category(s): {', '.join(res['copied'])}."
                                if res["skipped"]:
                                    msg += f" Skipped existing: {', '.join(res['skipped'])}."
                                st.success(msg)
                                st.rerun()
                            else:
                                st.info(
                                    "All categories from that subject already exist here "
                                    f"({', '.join(res['skipped'])})."
                                )
                        except ValueError as exc:
                            st.error(str(exc))

        if groups:
            with st.expander("Edit or delete a category"):
                selected_group_id = st.selectbox(
                    "Choose category",
                    [g["id"] for g in groups],
                    format_func=lambda gid: next(
                        g["name"] for g in groups if g["id"] == gid
                    ),
                    key=f"edit_category_select_{subject_id}",
                )
                selected_group = next(g for g in groups if g["id"] == selected_group_id)

                existing_rule = selected_group["selection_rule"]
                if existing_rule not in VALID_RULES:
                    existing_rule = "all"

                edited_rule = st.selectbox(
                    "Calculation rule",
                    list(VALID_RULES),
                    index=VALID_RULES.index(existing_rule),
                    format_func=lambda x: RULE_LABELS[x],
                    key=f"edit_cat_rule_{selected_group_id}",
                )

                with st.form(f"edit_category_form_{selected_group_id}"):
                    c1, c2 = st.columns(2)
                    with c1:
                        edited_name = st.text_input("Category name", value=selected_group["name"])
                    with c2:
                        edited_weightage = st.number_input(
                            "Weightage (%)",
                            min_value=0.5,
                            max_value=100.0,
                            value=float(selected_group["weightage"]),
                            step=0.5,
                        )
                    edited_count = 1
                    if edited_rule in ("best", "drop_lowest"):
                        edited_count = st.number_input(
                            "Number of assessments (N)",
                            min_value=1,
                            value=max(1, int(selected_group["selection_count"])),
                            step=1,
                        )
                    effective_date = st.date_input("New rule effective from", value=date.today())
                    change_reason = st.text_input(
                        "Reason / Source",
                        placeholder="e.g. Teacher updated quiz weightage",
                    )

                    if st.form_submit_button("Save category settings", width="stretch"):
                        if not edited_name.strip():
                            st.error("Category name cannot be empty.")
                        elif not change_reason.strip():
                            st.error("Enter the reason for this change.")
                        elif any(
                            g["id"] != selected_group_id
                            and g["name"].lower() == edited_name.strip().lower()
                            for g in groups
                        ):
                            st.error("Another category already has this name.")
                        else:
                            try:
                                with get_connection() as conn:
                                    save_rule_change(
                                        conn,
                                        subject_id,
                                        selected_group,
                                        edited_name.strip(),
                                        float(edited_weightage),
                                        edited_rule,
                                        int(edited_count),
                                        effective_date,
                                        change_reason,
                                    )
                                    conn.execute(
                                        """
                                        UPDATE assessment_groups
                                        SET name = ?, weightage = ?,
                                            selection_rule = ?, selection_count = ?
                                        WHERE id = ?
                                        """,
                                        (
                                            edited_name.strip(),
                                            float(edited_weightage),
                                            edited_rule,
                                            int(edited_count),
                                            selected_group_id,
                                        ),
                                    )
                                st.success("Category updated. Old marks were preserved and rule change saved.")
                                st.rerun()
                            except sqlite3.IntegrityError:
                                st.error("Could not update this category.")

                # Safe category deletion only when empty
                with get_connection() as conn:
                    entry_count = conn.execute(
                        "SELECT COUNT(*) FROM assessments WHERE group_id = ?",
                        (selected_group_id,),
                    ).fetchone()[0]
                    hist_count = conn.execute(
                        "SELECT COUNT(*) FROM rule_history WHERE group_id = ?",
                        (selected_group_id,),
                    ).fetchone()[0]

                if entry_count > 0:
                    st.caption(
                        f"Cannot delete '{selected_group['name']}' because it has "
                        f"{entry_count} assessment(s). Move or delete them first."
                    )
                elif hist_count > 0:
                    st.caption(
                        f"Cannot delete '{selected_group['name']}' because it is referenced "
                        "by rule change history."
                    )
                else:
                    if st.checkbox(
                        f"Confirm deleting empty category '{selected_group['name']}'",
                        key=f"confirm_del_cat_{selected_group_id}",
                    ):
                        if st.button("Delete empty category"):
                            with get_connection() as conn:
                                conn.execute(
                                    "DELETE FROM assessment_groups WHERE id = ?",
                                    (selected_group_id,),
                                )
                            st.success("Category deleted.")
                            st.rerun()

    # ---- TAB 4: RULE HISTORY ----
    with tab_history:
        st.subheader(f"Rule change history — {subject['name']}")
        history = get_rule_history(subject_id)
        if not history:
            st.info("No assessment rule changes have been recorded for this subject.")
        else:
            st.dataframe(
                [
                    {
                        "Changed At": h["changed_at"],
                        "Effective Date": h["effective_date"],
                        "Category": h["category_name"],
                        "Weightage": f"{h['old_weightage']:g}% → {h['new_weightage']:g}%",
                        "Rule": (
                            f"{_fmt_rule(h['old_selection_rule'], int(h['old_selection_count'] or 1))} → "
                            f"{_fmt_rule(h['new_selection_rule'], int(h['new_selection_count'] or 1))}"
                        ),
                        "Reason": h["reason"],
                    }
                    for h in history
                ],
                width="stretch",
                hide_index=True,
            )
