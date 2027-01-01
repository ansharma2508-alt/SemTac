import streamlit as st

from app.attendance import render_attendance
from app.backup import ensure_daily_backup
from app.database import (
    get_attendance_threshold,
    get_semesters,
    get_setting,
    get_subjects,
    initialize_database,
)
from app.marks import render_marks
from app.semesters import render_semesters
from app.services import (
    get_all_semesters_overview,
    get_semester_performance,
    get_subject_attendance_summary,
)
from app.settings import render_settings
from app.sgpa import render_sgpa

st.set_page_config(page_title="SemTac", page_icon="🎓", layout="wide")

# Clean Apple-inspired dark-mode styling (no flashy animations or clutter)
st.markdown(
    """
    <style>
    html, body, [class*="css"] {
        font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display",
                     "SF Pro Text", "Segoe UI", Roboto, sans-serif;
        letter-spacing: -0.01em;
    }

    .block-container {
        padding-top: 2rem;
        padding-bottom: 2.5rem;
        max-width: 1180px;
    }

    h1 {
        font-weight: 700 !important;
        letter-spacing: -0.03em !important;
        color: #F5F5F7 !important;
        margin-bottom: 0.2rem !important;
    }

    h2, h3 {
        font-weight: 600 !important;
        letter-spacing: -0.02em !important;
        color: #F5F5F7 !important;
    }

    /* Sidebar */
    section[data-testid="stSidebar"] {
        background-color: #141416 !important;
        border-right: 1px solid rgba(255, 255, 255, 0.08);
    }

    /* Metric cards */
    div[data-testid="stMetric"] {
        background-color: #1C1C1E;
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 14px;
        padding: 1rem 1.15rem;
        font-variant-numeric: tabular-nums;
    }
    div[data-testid="stMetricLabel"] p {
        color: #98989D !important;
        font-size: 0.8rem !important;
        font-weight: 500 !important;
    }
    div[data-testid="stMetricValue"] {
        color: #F5F5F7 !important;
        font-weight: 600 !important;
        letter-spacing: -0.02em !important;
    }

    /* Forms & expanders */
    div[data-testid="stForm"],
    div[data-testid="stExpander"] {
        background-color: #1C1C1E;
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 14px;
    }
    div[data-testid="stForm"] {
        padding: 1.15rem;
    }

    /* Buttons */
    div.stButton > button,
    div[data-testid="stFormSubmitButton"] > button,
    div.stDownloadButton > button {
        border-radius: 10px !important;
        font-weight: 500 !important;
        border: 1px solid rgba(255, 255, 255, 0.12) !important;
        transition: background-color 0.15s ease, border-color 0.15s ease;
    }
    div[data-testid="stFormSubmitButton"] > button {
        background-color: #0A84FF !important;
        color: #FFFFFF !important;
        border-color: #0A84FF !important;
    }
    div[data-testid="stFormSubmitButton"] > button:hover {
        background-color: #0077ED !important;
        border-color: #0077ED !important;
    }

    /* Segmented-style tabs */
    button[data-baseweb="tab"] {
        border-radius: 8px !important;
        font-weight: 500 !important;
        color: #98989D !important;
        padding: 0.45rem 0.9rem !important;
    }
    button[data-baseweb="tab"][aria-selected="true"] {
        color: #F5F5F7 !important;
        background-color: rgba(255, 255, 255, 0.08) !important;
    }
    div[data-baseweb="tab-highlight"] {
        background-color: #0A84FF !important;
    }

    /* Dataframes */
    div[data-testid="stDataFrame"] {
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 12px;
        overflow: hidden;
    }

    /* Hairline dividers */
    hr {
        border-color: rgba(255, 255, 255, 0.08) !important;
    }

    /* Soft rounded alerts */
    div[data-testid="stAlert"] {
        border-radius: 12px !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

initialize_database()
if "daily_backup_checked" not in st.session_state:
    try:
        ensure_daily_backup()
    except Exception:
        pass
    st.session_state["daily_backup_checked"] = True

semesters = [dict(s) for s in get_semesters()]
semester_names = {row["id"]: row["name"] for row in semesters}

default_sem_id = int(get_setting("current_semester_id", "3") or 3)
sem_ids = list(semester_names.keys())
default_index = sem_ids.index(default_sem_id) if default_sem_id in sem_ids else 0

st.sidebar.title("SemTac")
st.sidebar.caption("Personal Academic Management")

page = st.sidebar.radio(
    "Navigation",
    ["Dashboard", "My Semesters", "Marks", "Attendance", "SGPA & CGPA", "Settings"],
)

st.sidebar.divider()

selected_id = st.sidebar.selectbox(
    "Selected semester",
    sem_ids,
    index=default_index,
    format_func=lambda sid: semester_names[sid],
)
selected_name = semester_names[selected_id]

st.sidebar.caption("Local SQLite · Personal use")


def render_dashboard():
    st.title("SemTac Dashboard")
    program = get_setting("program_name", "B.Tech")
    univ = get_setting("university_name", "")
    header = f"{selected_name} · {program}"
    if univ:
        header = f"{header} · {univ}"
    st.caption(header)

    subjects = [dict(s) for s in get_subjects(selected_id)]
    standing = get_semester_performance(selected_id)
    overview = get_all_semesters_overview()
    cgpa = overview["cgpa"]
    threshold = get_attendance_threshold()

    # Calculate overall semester attendance
    total_present = 0
    total_absent = 0
    att_by_subject = {}
    for s in subjects:
        att = get_subject_attendance_summary(s["id"], threshold=threshold)
        att_by_subject[s["id"]] = att
        total_present += att["present"]
        total_absent += att["absent"]

    conducted = total_present + total_absent
    overall_att_pct = (total_present / conducted * 100.0) if conducted > 0 else None

    c1, c2, c3, c4 = st.columns(4)
    c1.metric(
        "Active subjects",
        f"{len(subjects)}",
        help=f"{standing['total_semester_credits']:g} total credits in {selected_name}.",
    )
    c2.metric(
        "Current performance",
        f"{standing['credit_weighted_pct']:.2f}%"
        if standing["credit_weighted_pct"] is not None else "No marks",
        help="Credit-weighted average across graded/absent assessments so far.",
    )
    c3.metric(
        "Estimated SGPA",
        f"{standing['estimated_sgpa']:.2f}"
        if (overview["scale_ready"] and standing["estimated_sgpa"] is not None)
        else ("Needs scale" if not overview["scale_ready"] else "No marks"),
    )
    c4.metric(
        "Official CGPA" if cgpa["official_cgpa"] is not None else "Attendance",
        f"{cgpa['official_cgpa']:.2f}"
        if cgpa["official_cgpa"] is not None
        else (f"{overall_att_pct:.1f}%" if overall_att_pct is not None else "No records"),
    )

    if cgpa["official_cgpa"] is not None and overall_att_pct is not None:
        st.caption(
            f"Overall attendance this semester: **{overall_att_pct:.1f}%** "
            f"({total_present}/{conducted} classes, threshold {threshold:g}%)."
        )

    if not overview["scale_ready"]:
        st.info(
            "Grading scale not configured yet — showing credit-weighted percentages. "
            "Add your university's official rules in **Settings → Grading Scale** when ready."
        )

    st.divider()

    # Attention alerts
    attention = []
    for s in standing["subjects"]:
        att = att_by_subject.get(s["id"])
        if att and att["conducted"] > 0 and not att["meeting_requirement"]:
            need = att["classes_needed"]
            extra = (
                f"attend next {need} class(es)"
                if need is not None else "recovery not possible"
            )
            attention.append(
                f"**{s['name']}**: Attendance is **{att['percentage']:.1f}%** "
                f"(below {threshold:g}%) — {extra}."
            )
        if s["configured_weightage"] > 100.001:
            attention.append(
                f"**{s['name']}**: Category weightages total "
                f"**{s['configured_weightage']:.1f}%** (exceeds 100%)."
            )
        if s["total_pending"] > 0:
            attention.append(
                f"**{s['name']}**: {s['total_pending']} pending assessment(s) awaiting marks."
            )

    if attention:
        st.subheader("Subjects requiring attention")
        for item in attention:
            st.warning(item)
        st.divider()

    st.subheader("Active subjects")
    if subjects:
        rows = []
        for s in standing["subjects"]:
            att = att_by_subject.get(s["id"])
            rows.append({
                "Subject": s["name"],
                "Code": s["code"],
                "Credits": s["credits"],
                "Current %": (
                    f"{s['provisional_percentage']:.2f}%"
                    if s["provisional_percentage"] is not None else "No marks"
                ),
                "Projected %": (
                    f"{s['projected_final']:.2f}%"
                    if s["projected_final"] is not None else "—"
                ),
                "Est. Grade": (
                    s["current_grade"] if (overview["scale_ready"] and s["current_grade"]) else "—"
                ),
                "Attendance": (
                    f"{att['percentage']:.1f}%"
                    if att and att["percentage"] is not None else "No records"
                ),
            })
        st.dataframe(rows, width="stretch", hide_index=True)
    else:
        st.info("Add subjects in **My Semesters** to start tracking.")


if page == "Dashboard":
    render_dashboard()
elif page == "My Semesters":
    render_semesters(selected_id, selected_name)
elif page == "Marks":
    render_marks(selected_id, selected_name)
elif page == "Attendance":
    render_attendance(selected_id, selected_name)
elif page == "SGPA & CGPA":
    render_sgpa(selected_id, selected_name)
elif page == "Settings":
    render_settings()
