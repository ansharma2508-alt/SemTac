import sqlite3
import streamlit as st

from app.database import (
    add_subject,
    archive_subject,
    get_semesters,
    get_subjects,
    restore_subject,
    update_subject,
)


def render_semesters(semester_id, semester_name):
    st.title("My Semesters")
    st.caption(semester_name)

    subjects = [dict(s) for s in get_subjects(semester_id, include_archived=True)]
    active = [s for s in subjects if not s["is_archived"]]
    archived = [s for s in subjects if s["is_archived"]]
    total_credits = sum(float(s["credits"]) for s in active)

    c1, c2, c3 = st.columns(3)
    c1.metric("Active subjects", len(active))
    c2.metric("Total credits", f"{total_credits:g}")
    c3.metric("Archived subjects", len(archived))

    tab_subjects, tab_add, tab_manage, tab_all = st.tabs([
        "Active Subjects",
        "Add Subject",
        "Edit / Archive / Restore",
        "All 8 Semesters",
    ])

    with tab_subjects:
        if active:
            st.dataframe(
                [
                    {
                        "Subject": s["name"],
                        "Code": s["code"],
                        "Faculty": s["faculty"] or "Not entered",
                        "Credits": s["credits"],
                        "Type": s["subject_type"],
                    }
                    for s in active
                ],
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("No active subjects in this semester yet. Use the **Add Subject** tab.")

    with tab_add:
        with st.form("add_subject_form"):
            c1, c2 = st.columns(2)
            with c1:
                name = st.text_input("Subject name", placeholder="e.g. Data Structures")
                faculty = st.text_input("Faculty name (optional)")
            with c2:
                code = st.text_input("Subject code", placeholder="e.g. CS201")
                subject_type = st.selectbox(
                    "Subject type",
                    ["Core", "Elective", "Lab", "Project", "Other"],
                )

            credits = st.number_input(
                "Credits",
                min_value=0.5,
                max_value=20.0,
                value=3.0,
                step=0.5,
            )

            submitted = st.form_submit_button("Add subject", width="stretch")

            if submitted:
                if not name.strip() or not code.strip():
                    st.error("Subject name and code are required.")
                else:
                    try:
                        add_subject(
                            semester_id, name, code, faculty, credits, subject_type
                        )
                        st.success(f"Added {name.strip()} ({code.strip().upper()}).")
                        st.rerun()
                    except sqlite3.IntegrityError:
                        st.error("This subject code already exists in this semester.")
                    except ValueError as exc:
                        st.error(str(exc))

    with tab_manage:
        if active:
            st.subheader("Edit an active subject")
            selected_id = st.selectbox(
                "Choose a subject",
                [s["id"] for s in active],
                format_func=lambda sid: next(
                    f"{s['name']} ({s['code']})" for s in active if s["id"] == sid
                ),
                key="edit_subject_selection",
            )
            selected = next(s for s in active if s["id"] == selected_id)
            types = ["Core", "Elective", "Lab", "Project", "Other"]
            if selected["subject_type"] not in types:
                types.append(selected["subject_type"])

            with st.form(f"edit_subject_form_{selected_id}"):
                c1, c2 = st.columns(2)
                with c1:
                    edit_name = st.text_input("Subject name", value=selected["name"])
                    edit_faculty = st.text_input("Faculty", value=selected["faculty"] or "")
                with c2:
                    edit_code = st.text_input("Subject code", value=selected["code"])
                    edit_type = st.selectbox(
                        "Subject type",
                        types,
                        index=types.index(selected["subject_type"]),
                    )
                edit_credits = st.number_input(
                    "Credits",
                    min_value=0.5,
                    max_value=20.0,
                    value=float(selected["credits"]),
                    step=0.5,
                )

                if st.form_submit_button("Save changes", width="stretch"):
                    if not edit_name.strip() or not edit_code.strip():
                        st.error("Subject name and code are required.")
                    else:
                        try:
                            update_subject(
                                selected_id, semester_id, edit_name, edit_code,
                                edit_faculty, edit_credits, edit_type,
                            )
                            st.success("Subject updated.")
                            st.rerun()
                        except sqlite3.IntegrityError:
                            st.error("That subject code is already in use in this semester.")
                        except ValueError as exc:
                            st.error(str(exc))

            st.subheader("Archive subject")
            confirm_archive = st.checkbox(
                f"I want to archive {selected['name']} (its marks and attendance are preserved).",
                key=f"confirm_archive_{selected_id}",
            )
            if st.button("Archive selected subject", disabled=not confirm_archive):
                archive_subject(selected_id, semester_id)
                st.success("Subject archived. Its records are preserved.")
                st.rerun()
        else:
            st.info("No active subjects to edit.")

        st.divider()
        st.subheader("Archived subjects")
        if archived:
            for subject in archived:
                with st.container(border=True):
                    col1, col2 = st.columns([4, 1])
                    with col1:
                        st.write(
                            f"**{subject['name']}** · `{subject['code']}` · "
                            f"{subject['credits']:g} credits"
                        )
                    with col2:
                        if st.button("Restore", key=f"restore_{subject['id']}", width="stretch"):
                            try:
                                restore_subject(subject["id"], semester_id)
                                st.success("Subject restored.")
                                st.rerun()
                            except sqlite3.IntegrityError:
                                st.error("Cannot restore: subject code is already in use.")
        else:
            st.caption("No archived subjects in this semester.")

    with tab_all:
        st.subheader("4-Year B.Tech overview")
        all_sems = [dict(s) for s in get_semesters()]
        rows = []
        for sem in all_sems:
            sem_subjects = [dict(s) for s in get_subjects(sem["id"])]
            rows.append({
                "Semester": sem["name"],
                "Year": f"Year {sem['year_number']}",
                "Academic Year": sem.get("academic_year") or "—",
                "Active Subjects": len(sem_subjects),
                "Credits": sum(float(s["credits"]) for s in sem_subjects),
            })
        st.dataframe(rows, width="stretch", hide_index=True)
