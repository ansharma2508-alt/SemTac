from pathlib import Path
import sqlite3
import streamlit as st

from app.backup import (
    BACKUP_DIR,
    DB_PATH,
    check_database_integrity,
    create_backup,
    list_backups,
    restore_backup,
)
from app.database import (
    delete_grading_rule,
    get_attendance_threshold,
    get_grading_scale,
    get_semesters,
    get_setting,
    replace_grading_scale,
    save_grading_rule,
    set_setting,
    update_semester_info,
)


def render_settings():
    st.title("Settings")
    st.caption("Configure university grading rules, attendance threshold, semesters, and backups.")

    tab_grading, tab_academic, tab_backup, tab_info = st.tabs([
        "Grading Scale",
        "Academic & Threshold",
        "Backup & Restore",
        "App Info",
    ])

    # ---- TAB 1: GRADING SCALE ----
    with tab_grading:
        st.subheader("University grading scale")
        st.caption(
            "SemTac never invents your university's grading rules. "
            "Enter the official percentage boundaries and grade points from your university handbook."
        )

        scheme_name = get_setting("grading_scheme_name", "Not configured")
        max_gp_val = float(get_setting("max_grade_point", "10.0") or 10.0)

        with st.form("scheme_meta_form"):
            c1, c2 = st.columns([2, 1])
            with c1:
                new_scheme_name = st.text_input(
                    "Grading scheme name",
                    value="" if scheme_name == "Not configured" else scheme_name,
                    placeholder="e.g. Official B.Tech 10-Point Relative/Absolute Scale",
                )
            with c2:
                new_max_gp = st.number_input(
                    "Maximum grade point",
                    min_value=1.0,
                    max_value=100.0,
                    value=max_gp_val,
                    step=0.5,
                )
            if st.form_submit_button("Save scheme details"):
                set_setting("grading_scheme_name", new_scheme_name.strip() or "Custom scale")
                set_setting("max_grade_point", str(new_max_gp))
                st.success("Scheme details saved.")
                st.rerun()

        scale = get_grading_scale()

        if scale:
            st.dataframe(
                [
                    {
                        "Grade": r["grade"],
                        "Min %": f"{r['min_percentage']:g}%",
                        "Grade Point": r["grade_point"],
                        "Passing": "Yes" if r["is_passing"] else "No",
                        "Description": r["description"] or "",
                    }
                    for r in scale
                ],
                width="stretch",
                hide_index=True,
            )
        else:
            st.info(
                "No grading scale rules configured yet. "
                "Add your official grades below when you have them."
            )

        with st.expander("Add a grade boundary", expanded=not scale):
            with st.form("add_grade_rule_form"):
                c1, c2, c3, c4 = st.columns(4)
                with c1:
                    g_label = st.text_input("Grade", placeholder="e.g. A+")
                with c2:
                    g_min = st.number_input("Min %", min_value=0.0, max_value=100.0, value=90.0, step=1.0)
                with c3:
                    g_pt = st.number_input("Grade point", min_value=0.0, max_value=100.0, value=10.0, step=0.5)
                with c4:
                    g_pass = st.checkbox("Passing grade", value=True)
                g_desc = st.text_input("Description (optional)", placeholder="e.g. Outstanding")
                if st.form_submit_button("Add grade rule", width="stretch"):
                    try:
                        save_grading_rule(g_label, g_min, g_pt, g_pass, g_desc)
                        if scheme_name == "Not configured":
                            set_setting("grading_scheme_name", "Custom scale")
                        st.success(f"Added grade rule '{g_label}'.")
                        st.rerun()
                    except (ValueError, sqlite3.IntegrityError) as exc:
                        st.error(str(exc))

        if scale:
            with st.expander("Edit or delete a grade boundary"):
                selected_id = st.selectbox(
                    "Select grade rule",
                    [r["id"] for r in scale],
                    format_func=lambda rid: next(
                        f"{r['grade']} (≥{r['min_percentage']:g}% → {r['grade_point']})"
                        for r in scale if r["id"] == rid
                    ),
                    key="edit_grade_rule_select",
                )
                selected = next(r for r in scale if r["id"] == selected_id)
                with st.form("edit_grade_rule_form"):
                    c1, c2, c3, c4 = st.columns(4)
                    with c1:
                        eg_label = st.text_input("Grade", value=selected["grade"])
                    with c2:
                        eg_min = st.number_input(
                            "Min %", min_value=0.0, max_value=100.0,
                            value=float(selected["min_percentage"]), step=1.0,
                        )
                    with c3:
                        eg_pt = st.number_input(
                            "Grade point", min_value=0.0, max_value=100.0,
                            value=float(selected["grade_point"]), step=0.5,
                        )
                    with c4:
                        eg_pass = st.checkbox("Passing grade", value=bool(selected["is_passing"]))
                    eg_desc = st.text_input("Description", value=selected["description"] or "")
                    if st.form_submit_button("Save grade rule", width="stretch"):
                        try:
                            save_grading_rule(
                                eg_label, eg_min, eg_pt, eg_pass, eg_desc, rule_id=selected_id
                            )
                            st.success("Grade rule updated.")
                            st.rerun()
                        except (ValueError, sqlite3.IntegrityError) as exc:
                            st.error(str(exc))

                if st.checkbox("Confirm deleting this grade rule", key="confirm_del_grade"):
                    if st.button("Delete grade rule"):
                        delete_grading_rule(selected_id)
                        st.success("Grade rule deleted.")
                        st.rerun()

        with st.expander("Quick-start with an editable 10-point example (optional)"):
            st.warning(
                "This is ONLY a generic placeholder example so you can test SGPA features. "
                "Replace every boundary with your university's official rules before relying on it."
            )
            confirm_tpl = st.checkbox(
                "I understand this is a placeholder example, not my official university scale.",
                key="confirm_load_tpl",
            )
            if st.button("Load editable example template", disabled=not confirm_tpl):
                example_scale = [
                    {"grade": "O", "min_percentage": 90, "grade_point": 10.0, "is_passing": True, "description": "Example — edit me"},
                    {"grade": "A+", "min_percentage": 80, "grade_point": 9.0, "is_passing": True, "description": "Example — edit me"},
                    {"grade": "A", "min_percentage": 70, "grade_point": 8.0, "is_passing": True, "description": "Example — edit me"},
                    {"grade": "B+", "min_percentage": 60, "grade_point": 7.0, "is_passing": True, "description": "Example — edit me"},
                    {"grade": "B", "min_percentage": 55, "grade_point": 6.0, "is_passing": True, "description": "Example — edit me"},
                    {"grade": "C", "min_percentage": 50, "grade_point": 5.0, "is_passing": True, "description": "Example — edit me"},
                    {"grade": "P", "min_percentage": 40, "grade_point": 4.0, "is_passing": True, "description": "Example — edit me"},
                    {"grade": "F", "min_percentage": 0, "grade_point": 0.0, "is_passing": False, "description": "Example — edit me"},
                ]
                replace_grading_scale(example_scale)
                set_setting("max_grade_point", "10.0")
                set_setting("grading_scheme_name", "Example Template (replace with official)")
                st.success("Loaded editable example template.")
                st.rerun()

    # ---- TAB 2: ACADEMIC & THRESHOLD ----
    with tab_academic:
        st.subheader("Attendance & default semester")

        semesters = [dict(s) for s in get_semesters()]
        sem_map = {s["id"]: s["name"] for s in semesters}
        cur_sem_id = int(get_setting("current_semester_id", "3") or 3)
        if cur_sem_id not in sem_map and semesters:
            cur_sem_id = semesters[0]["id"]

        with st.form("general_settings_form"):
            threshold = st.number_input(
                "Required attendance threshold (%)",
                min_value=1.0,
                max_value=100.0,
                value=float(get_attendance_threshold()),
                step=1.0,
            )
            selected_cur_sem = st.selectbox(
                "Default active semester (selected when SemTac opens)",
                list(sem_map.keys()),
                index=list(sem_map.keys()).index(cur_sem_id) if cur_sem_id in sem_map else 0,
                format_func=lambda sid: sem_map[sid],
            )
            univ = st.text_input(
                "University / College name (optional)",
                value=get_setting("university_name", ""),
            )
            program = st.text_input(
                "Program",
                value=get_setting("program_name", "B.Tech"),
            )
            if st.form_submit_button("Save settings", width="stretch"):
                set_setting("attendance_threshold", str(threshold))
                set_setting("current_semester_id", str(selected_cur_sem))
                set_setting("university_name", univ.strip())
                set_setting("program_name", program.strip() or "B.Tech")
                st.success("Settings saved.")
                st.rerun()

        st.divider()
        st.subheader("Academic year labels")
        st.caption("Optionally add labels like '2026–27' for each semester.")

        with st.form("academic_years_form"):
            inputs = {}
            for s in semesters:
                inputs[s["id"]] = st.text_input(
                    s["name"],
                    value=s.get("academic_year") or "",
                    placeholder="e.g. 2026-27",
                    key=f"ay_{s['id']}",
                )
            if st.form_submit_button("Save academic year labels", width="stretch"):
                for sid, label in inputs.items():
                    update_semester_info(sid, label)
                st.success("Academic year labels saved.")
                st.rerun()

    # ---- TAB 3: BACKUP & RESTORE ----
    with tab_backup:
        st.subheader("Backups & database safety")
        st.caption(f"Backups are stored locally in `{BACKUP_DIR}`.")

        col1, col2 = st.columns(2)
        with col1:
            if st.button("Create manual backup now", width="stretch"):
                try:
                    path = create_backup("manual")
                    st.success(f"Backup created: `{path.name}`")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Backup failed: {exc}")

        with col2:
            if DB_PATH.exists():
                db_bytes = DB_PATH.read_bytes()
                st.download_button(
                    "Download database copy",
                    data=db_bytes,
                    file_name="semtac_backup.db",
                    mime="application/octet-stream",
                    width="stretch",
                )

        st.divider()
        st.subheader("Saved backups")
        backups = list_backups()

        if not backups:
            st.info("No backups found yet.")
        else:
            st.dataframe(
                [
                    {
                        "File": b["name"],
                        "Type": b["kind"],
                        "Size (KB)": b["size_kb"],
                        "Created": b["modified"],
                    }
                    for b in backups
                ],
                width="stretch",
                hide_index=True,
            )

            with st.expander("Restore from a backup"):
                st.warning(
                    "Restoring replaces your active database with the selected backup. "
                    "SemTac automatically saves a safety backup of your current data first."
                )
                selected_path = st.selectbox(
                    "Choose a backup to restore",
                    [b["path"] for b in backups],
                    format_func=lambda p: next(
                        f"{b['name']} ({b['modified']})" for b in backups if b["path"] == p
                    ),
                )
                confirm_restore = st.checkbox(
                    "I confirm I want to restore the selected backup.",
                    key="confirm_restore_db",
                )
                if st.button("Restore selected backup", disabled=not confirm_restore):
                    try:
                        safety = restore_backup(selected_path)
                        st.success(
                            f"Database restored. Safety copy of previous data saved as `{safety.name}`."
                        )
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Restore failed: {exc}")

        st.divider()
        st.subheader("Database integrity check")
        if st.button("Run integrity check"):
            check = check_database_integrity()
            if check["ok"]:
                st.success("Database integrity check passed with no issues.")
            else:
                st.error(f"Integrity issues found: {check['integrity']} | FK: {check['foreign_keys']}")
            st.dataframe(
                [{"Table": t, "Rows": c} for t, c in check["tables"].items()],
                width="stretch",
                hide_index=True,
            )

    # ---- TAB 4: APP INFO ----
    with tab_info:
        st.subheader("Application information")
        st.write("**Application:** SemTac — Personal Academic Management")
        st.write(f"**Database path:** `{DB_PATH}`")
        st.write(f"**Backup folder:** `{BACKUP_DIR}`")
        st.write("**Storage:** Local SQLite (100% offline, zero paid services)")
        if DB_PATH.exists():
            size_kb = round(Path(DB_PATH).stat().st_size / 1024, 1)
            st.write(f"**Database size:** {size_kb} KB")
        st.success("All academic data stays locally on your computer.")
