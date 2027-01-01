from app.database import get_connection


def initialize_rule_history():
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS rule_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER NOT NULL,
                group_id INTEGER NOT NULL,
                category_name TEXT NOT NULL,
                old_weightage REAL,
                new_weightage REAL,
                old_selection_rule TEXT,
                new_selection_rule TEXT,
                old_selection_count INTEGER,
                new_selection_count INTEGER,
                effective_date TEXT NOT NULL,
                reason TEXT NOT NULL,
                changed_at TEXT NOT NULL DEFAULT
                    (datetime('now', 'localtime')),
                FOREIGN KEY (subject_id) REFERENCES subjects(id),
                FOREIGN KEY (group_id) REFERENCES assessment_groups(id)
            )
            """
        )


def save_rule_change(conn, subject_id, group, new_name,
                     new_weightage, new_rule, new_count,
                     effective_date, reason):

    changed = (
        group["name"] != new_name
        or float(group["weightage"]) != float(new_weightage)
        or group["selection_rule"] != new_rule
        or int(group["selection_count"]) != int(new_count)
    )

    if not changed:
        return False

    conn.execute(
        """
        INSERT INTO rule_history (
            subject_id, group_id, category_name,
            old_weightage, new_weightage,
            old_selection_rule, new_selection_rule,
            old_selection_count, new_selection_count,
            effective_date, reason
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            subject_id,
            group["id"],
            group["name"],
            group["weightage"],
            new_weightage,
            group["selection_rule"],
            new_rule,
            group["selection_count"],
            new_count,
            effective_date.isoformat(),
            reason.strip()
        )
    )

    return True


def get_rule_history(subject_id: int) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM rule_history
            WHERE subject_id = ?
            ORDER BY changed_at DESC, id DESC
            """,
            (subject_id,),
        ).fetchall()
        return [dict(r) for r in rows]
