from datetime import date
import streamlit as st

from app.database import get_attendance_threshold, get_connection, get_subjects
from app.engines.attendance_engine import calculate_attendance, forecast_attendance
from app.services import get_subject_attendance_summary


def render_attendance(semester_id: int, semester_name: str = ""):
    st.title("Attendance")
    if semester_name:
        st.caption(f"{semester_name} · Cancelled classes never count as conducted.")

    subjects = [dict(s) for s in get_subjects(semester_id)]
    if not subjects:
        st.info("Add subjects first in My Semesters.")
        return

    saved_threshold = get_attendance_threshold()

    tab_quick, tab_track, tab_overview, tab_records = st.tabs([
        "Quick Mark All",
        "Single Subject & Forecast",
        "Semester Overview",
        "Edit / Delete Records",
    ])

    subject_options = {
        s["id"]: f"{s['name']} ({s['code']})" for s in subjects
    }

    # ---- TAB 1: QUICK MARK ALL ----
    with tab_quick:
        st.subheader("Quick attendance for all subjects")
        st.caption(
            "Mark attendance for every subject conducted today in one click. "
            "Leave any subject on **Skip** if you didn't have that class."
        )

        with st.form(f"quick_att_form_{semester_id}"):
            c1, c2 = st.columns([1, 2])
            with c1:
                quick_date = st.date_input("Class date", value=date.today(), key=f"qdate_{semester_id}")
            with c2:
                quick_note = st.text_input(
                    "Common note (optional)",
                    placeholder="e.g. Regular classes",
                    key=f"qnote_{semester_id}",
                )

            st.divider()
            choices = {}
            for s in subjects:
                row_left, row_right = st.columns([2, 3])
                with row_left:
                    st.markdown(f"**{s['name']}**  \n`{s['code']}`")
                with row_right:
                    choices[s["id"]] = st.radio(
                        f"Status for {s['name']}",
                        ["Skip", "Present", "Absent", "Cancelled"],
                        index=0,
                        horizontal=True,
                        label_visibility="collapsed",
                        key=f"qstatus_{semester_id}_{s['id']}",
                    )

            save_quick = st.form_submit_button("Save selected attendance", width="stretch")

            if save_quick:
                to_save = [
                    (sid, quick_date.isoformat(), status, quick_note.strip())
                    for sid, status in choices.items()
                    if status != "Skip"
                ]
                if not to_save:
                    st.warning("No subjects selected. Choose Present, Absent, or Cancelled for at least one subject.")
                else:
                    with get_connection() as conn:
                        conn.executemany(
                            """
                            INSERT INTO attendance_records
                            (subject_id, session_date, status, notes)
                            VALUES (?, ?, ?, ?)
                            """,
                            to_save,
                        )
                    st.success(f"Saved attendance for {len(to_save)} subject(s) on {quick_date.isoformat()}.")
                    st.rerun()

    # ---- TAB 2: MARK & FORECAST ----
    with tab_track:
        subject_id = st.selectbox(
            "Select subject",
            list(subject_options.keys()),
            format_func=lambda sid: subject_options[sid],
            key="att_subject_select",
        )

        with st.form(f"attendance_form_{subject_id}"):
            c1, c2 = st.columns(2)
            with c1:
                session_date = st.date_input("Class date", value=date.today())
            with c2:
                status = st.radio(
                    "Status",
                    ["Present", "Absent", "Cancelled"],
                    horizontal=True,
                )
            notes = st.text_input(
                "Note / Session (optional)",
                placeholder="e.g. Lecture 1, Lab, Extra class",
            )
            submitted = st.form_submit_button("Save attendance", width="stretch")

            if submitted:
                with get_connection() as conn:
                    conn.execute(
                        """
                        INSERT INTO attendance_records
                        (subject_id, session_date, status, notes)
                        VALUES (?, ?, ?, ?)
                        """,
                        (subject_id, session_date.isoformat(), status, notes.strip()),
                    )
                st.success(f"Saved: {status} on {session_date.isoformat()}.")
                st.rerun()

        st.divider()
        st.subheader("Attendance standing")

        threshold = st.number_input(
            "Target attendance threshold (%)",
            min_value=1.0,
            max_value=100.0,
            value=float(saved_threshold),
            step=1.0,
            help="Default is loaded from Settings → Academic & Threshold.",
            key=f"att_threshold_{subject_id}",
        )

        with get_connection() as conn:
            records = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT * FROM attendance_records
                    WHERE subject_id = ?
                    ORDER BY session_date DESC, id DESC
                    """,
                    (subject_id,),
                ).fetchall()
            ]

        stats = calculate_attendance(records, threshold=threshold)

        c1, c2, c3, c4 = st.columns(4)
        c1.metric(
            "Attendance",
            f"{stats['percentage']:.2f}%" if stats["percentage"] is not None else "No classes",
        )
        c2.metric("Present", stats["present"])
        c3.metric("Absent", stats["absent"])
        c4.metric("Cancelled", stats["cancelled"])

        if stats["conducted"] > 0:
            if stats["meeting_requirement"]:
                st.success(
                    f"Meeting requirement ({threshold:g}%). "
                    f"You can safely miss **{stats['safe_absences']}** more class(es)."
                )
            elif stats["classes_needed"] is None:
                st.error(
                    f"Attendance is below {threshold:g}%. Recovery to {threshold:g}% is not mathematically possible once a class is missed."
                )
            else:
                st.warning(
                    f"Below {threshold:g}% requirement. Attend the next "
                    f"**{stats['classes_needed']}** consecutive class(es) to recover."
                )

            st.divider()
            st.subheader("Attendance forecast")
            fc1, fc2 = st.columns(2)
            with fc1:
                future_attend = st.number_input(
                    "Upcoming classes you attend", min_value=0, value=5, step=1,
                    key=f"fa_{subject_id}",
                )
            with fc2:
                future_miss = st.number_input(
                    "Upcoming classes you miss", min_value=0, value=0, step=1,
                    key=f"fm_{subject_id}",
                )

            fc = forecast_attendance(
                stats["present"], stats["absent"], future_attend, future_miss, threshold
            )
            if fc["percentage"] is not None:
                msg = (
                    f"Projected attendance: **{fc['percentage']:.2f}%** "
                    f"({fc['present']} / {fc['conducted']} conducted)"
                )
                if fc["meeting_requirement"]:
                    st.success(msg + f" — above {threshold:g}%.")
                else:
                    st.warning(msg + f" — below {threshold:g}%.")
        else:
            st.info("Record your first conducted class to see attendance calculations.")

    # ---- TAB 2: SEMESTER OVERVIEW ----
    with tab_overview:
        st.subheader(f"All subjects (threshold: {saved_threshold:g}%)")
        rows = []
        tot_p = 0
        tot_a = 0
        tot_c = 0
        for s in subjects:
            st_sum = get_subject_attendance_summary(s["id"], threshold=saved_threshold)
            tot_p += st_sum["present"]
            tot_a += st_sum["absent"]
            tot_c += st_sum["cancelled"]

            if st_sum["conducted"] == 0:
                status_text = "No records"
                action = "—"
            elif st_sum["meeting_requirement"]:
                status_text = "On track"
                action = f"Safe to miss {st_sum['safe_absences']}"
            elif st_sum["classes_needed"] is None:
                status_text = "Below target"
                action = "Recovery N/A"
            else:
                status_text = "Needs attention"
                action = f"Attend next {st_sum['classes_needed']}"

            rows.append({
                "Subject": f"{s['name']} ({s['code']})",
                "Present": st_sum["present"],
                "Absent": st_sum["absent"],
                "Cancelled": st_sum["cancelled"],
                "Attendance": f"{st_sum['percentage']:.2f}%" if st_sum["percentage"] is not None else "—",
                "Status": status_text,
                "Guidance": action,
            })

        overall_conducted = tot_p + tot_a
        overall_pct = (tot_p / overall_conducted * 100.0) if overall_conducted > 0 else None
        oc1, oc2, oc3, oc4 = st.columns(4)
        oc1.metric("Overall attendance", f"{overall_pct:.2f}%" if overall_pct is not None else "—")
        oc2.metric("Total present", tot_p)
        oc3.metric("Total absent", tot_a)
        oc4.metric("Total cancelled", tot_c)

        st.dataframe(rows, width="stretch", hide_index=True)

    # ---- TAB 3: EDIT / DELETE RECORDS ----
    with tab_records:
        rec_subject_id = st.selectbox(
            "Select subject",
            list(subject_options.keys()),
            format_func=lambda sid: subject_options[sid],
            key="att_edit_subject_select",
        )
        with get_connection() as conn:
            records = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT * FROM attendance_records
                    WHERE subject_id = ?
                    ORDER BY session_date DESC, id DESC
                    """,
                    (rec_subject_id,),
                ).fetchall()
            ]

        if not records:
            st.info("No attendance records for this subject yet.")
        else:
            st.dataframe(
                [
                    {
                        "Date": r["session_date"],
                        "Status": r["status"],
                        "Note": r.get("notes") or "",
                    }
                    for r in records
                ],
                width="stretch",
                hide_index=True,
            )

            selected_id = st.selectbox(
                "Select a record to edit or delete",
                [r["id"] for r in records],
                format_func=lambda rid: next(
                    f"{r['session_date']} — {r['status']}"
                    + (f" ({r['notes']})" if r.get("notes") else "")
                    for r in records if r["id"] == rid
                ),
                key=f"att_sel_rec_{rec_subject_id}",
            )
            selected_rec = next(r for r in records if r["id"] == selected_id)

            try:
                ex_date = date.fromisoformat(selected_rec["session_date"])
            except (ValueError, TypeError):
                ex_date = date.today()

            statuses = ["Present", "Absent", "Cancelled"]
            cur_idx = statuses.index(selected_rec["status"]) if selected_rec["status"] in statuses else 0

            with st.form(f"edit_att_form_{selected_id}"):
                c1, c2 = st.columns(2)
                with c1:
                    new_date = st.date_input("Class date", value=ex_date)
                with c2:
                    new_status = st.radio("Status", statuses, index=cur_idx, horizontal=True)
                new_notes = st.text_input("Note", value=selected_rec.get("notes") or "")
                if st.form_submit_button("Update record", width="stretch"):
                    with get_connection() as conn:
                        conn.execute(
                            """
                            UPDATE attendance_records
                            SET session_date = ?, status = ?, notes = ?
                            WHERE id = ?
                            """,
                            (new_date.isoformat(), new_status, new_notes.strip(), selected_id),
                        )
                    st.success("Attendance record updated.")
                    st.rerun()

            if st.checkbox("Confirm deleting this attendance record", key=f"att_del_chk_{selected_id}"):
                if st.button("Delete attendance record"):
                    with get_connection() as conn:
                        conn.execute(
                            "DELETE FROM attendance_records WHERE id = ?",
                            (selected_id,),
                        )
                    st.success("Attendance record deleted.")
                    st.rerun()
