"""TaskMesh execution sessions for ECDICT's existing read-review workflow.

The read-book mastery engine remains authoritative. This module only binds a
TaskMesh execution to the exact sense IDs exported for its review date, routes
questions through mastery.create_question/submit_answer, and reports completion.
"""
from datetime import date, datetime, timezone
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, ProxyHandler, build_opener
from uuid import uuid4

from .db import get_db
from .mastery import create_question

PROVIDER_KEY = "ecdict-read-vocabulary"


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def initialize_taskmesh_read_sessions():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS taskmesh_read_sessions (
                session_id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                execution_id TEXT NOT NULL,
                external_key TEXT NOT NULL,
                review_date TEXT NOT NULL,
                expected_sense_ids_json TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                reported_at TEXT,
                report_error TEXT,
                created_at TEXT NOT NULL,
                UNIQUE(task_id, execution_id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS taskmesh_read_session_questions (
                session_id TEXT NOT NULL,
                question_id TEXT NOT NULL,
                sense_id INTEGER NOT NULL,
                answered_at TEXT,
                PRIMARY KEY(session_id, question_id),
                FOREIGN KEY(session_id) REFERENCES taskmesh_read_sessions(session_id) ON DELETE CASCADE
            )
        """)
        conn.commit()


def _get_session(session_id):
    initialize_taskmesh_read_sessions()
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM taskmesh_read_sessions WHERE session_id=?", (session_id,)
        ).fetchone()
    if row is None:
        raise KeyError("TaskMesh read-review session not found.")
    data = dict(row)
    data["expected_sense_ids"] = json.loads(data.pop("expected_sense_ids_json"))
    return data


def create_taskmesh_read_session(task_id: str, execution_id: str, external_key: str):
    match = re.fullmatch(r"ecdict-read-vocabulary-(\d{4}-\d{2}-\d{2})", external_key or "")
    if not match:
        raise ValueError("TaskMesh task external key is not a dated ECDICT read-review task.")
    review_date = date.fromisoformat(match.group(1)).isoformat()
    initialize_taskmesh_read_sessions()
    # The plan table may not exist when TaskMesh starts an older imported task.
    # Create it here as well as in the export path, then reconstruct this date's
    # allocation from ECDICT's authoritative next_review_date values if needed.
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS taskmesh_read_plan_snapshots (
                external_key TEXT PRIMARY KEY,
                review_date TEXT NOT NULL,
                sense_ids_json TEXT NOT NULL,
                generated_at TEXT NOT NULL
            )
        """)
        snapshot = conn.execute(
            "SELECT review_date,sense_ids_json FROM taskmesh_read_plan_snapshots WHERE external_key=?",
            (external_key,),
        ).fetchone()
        if snapshot is None:
            from .book_mastery import initialize_books_mastery
            initialize_books_mastery()
            today = date.today().isoformat()
            rows = conn.execute(
                """SELECT s.id AS sense_id,m.next_review_date
                   FROM word_senses s
                   JOIN vocabulary_books b
                     ON b.word=s.word COLLATE NOCASE AND b.mode='read'
                   JOIN sense_mastery m
                     ON m.sense_id=s.id AND m.mode='read'
                   WHERE s.mode='read' AND s.review_state='active'
                     AND m.next_review_date IS NOT NULL
                   ORDER BY m.next_review_date,s.id"""
            ).fetchall()
            sense_ids = []
            for row in rows:
                try:
                    due_date = date.fromisoformat(str(row["next_review_date"]))
                except (TypeError, ValueError):
                    continue
                scheduled_date = max(due_date, date.today()).isoformat()
                if scheduled_date == review_date:
                    sense_ids.append(int(row["sense_id"]))
            sense_ids = list(dict.fromkeys(sense_ids))
            if sense_ids:
                conn.execute(
                    """INSERT INTO taskmesh_read_plan_snapshots
                       (external_key,review_date,sense_ids_json,generated_at)
                       VALUES(?,?,?,?)""",
                    (external_key, review_date, json.dumps(sense_ids), _now()),
                )
                conn.commit()
                snapshot = conn.execute(
                    "SELECT review_date,sense_ids_json FROM taskmesh_read_plan_snapshots WHERE external_key=?",
                    (external_key,),
                ).fetchone()
    if snapshot is None:
        raise ValueError(
            f"No active ECDICT read-review senses are due for {review_date}. "
            "Refresh the ECDICT Provider in TaskMesh to synchronize the review plan."
        )
    sense_ids = list(dict.fromkeys(int(value) for value in json.loads(snapshot["sense_ids_json"])))
    if snapshot["review_date"] != review_date or not sense_ids:
        raise ValueError(f"The saved ECDICT read-review plan for {review_date} is invalid.")
    with get_db() as conn:
        existing = conn.execute(
            "SELECT session_id,review_date,expected_sense_ids_json FROM taskmesh_read_sessions WHERE task_id=? AND execution_id=?",
            (task_id, execution_id),
        ).fetchone()
        if existing:
            ids = json.loads(existing["expected_sense_ids_json"])
            return {
                "sessionId": existing["session_id"],
                "reviewDate": existing["review_date"],
                "expectedSenseCount": len(ids),
            }
        session_id = str(uuid4())
        conn.execute(
            """INSERT INTO taskmesh_read_sessions
               (session_id,task_id,execution_id,external_key,review_date,expected_sense_ids_json,status,created_at)
               VALUES(?,?,?,?,?,?,'active',?)""",
            (session_id, task_id, execution_id, external_key, review_date,
             json.dumps(sense_ids), _now()),
        )
        conn.commit()
    return {"sessionId": session_id, "reviewDate": review_date, "expectedSenseCount": len(sense_ids)}


def _report_to_taskmesh(session, result):
    base_url = os.environ.get("TASKMESH_BASE_URL", "http://127.0.0.1:5080").rstrip("/")
    url = (
        f"{base_url}/api/integrations/providers/{PROVIDER_KEY}/tasks/"
        f"{session['task_id']}/executions/{session['execution_id']}/report"
    )
    body = json.dumps({
        "status": "succeeded",
        "resultJson": json.dumps(result, ensure_ascii=False, separators=(",", ":")),
        "error": None,
    }, ensure_ascii=False).encode("utf-8")
    request = Request(url, data=body, headers={
        "Content-Type": "application/json", "Accept": "application/json"
    }, method="POST")
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(request, timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
        raise RuntimeError(f"TaskMesh read-review execution report failed: {exc}") from exc


def next_taskmesh_read_question(session_id: str):
    session = _get_session(session_id)
    if session["status"] == "reported":
        return {"done": True, "reported": True, "review_date": session["review_date"]}

    with get_db() as conn:
        pending = conn.execute(
            """SELECT q.question_id,q.prompt,q.options_json,s.id AS sense_id,s.word,s.pos,m.next_review_date
               FROM taskmesh_read_session_questions sq
               JOIN mastery_questions q ON q.question_id=sq.question_id
               JOIN word_senses s ON s.id=q.sense_id AND s.mode='read'
               JOIN sense_mastery m ON m.sense_id=s.id AND m.mode='read'
               WHERE sq.session_id=? AND sq.answered_at IS NULL AND q.answered_at IS NULL
               LIMIT 1""",
            (session_id,),
        ).fetchone()
        completed_rows = conn.execute(
            """SELECT sense_id FROM sense_mastery
               WHERE mode='read' AND last_test_date=? AND sense_id IN (%s)"""
            % ",".join("?" for _ in session["expected_sense_ids"]),
            [date.today().isoformat(), *session["expected_sense_ids"]],
        ).fetchall()
    if pending:
        return {
            "done": False, "question_id": pending["question_id"], "word": pending["word"],
            "pos": pending["pos"], "options": json.loads(pending["options_json"]),
            "due_date": pending["next_review_date"], "is_unknown": False, "taskmesh_session_id": session_id,
        }

    completed_ids = {int(row["sense_id"]) for row in completed_rows}
    remaining = [sense_id for sense_id in session["expected_sense_ids"] if sense_id not in completed_ids]
    if not remaining:
        result = {
            "protocol": "ecdict-taskmesh-read-review-v1",
            "reviewDate": session["review_date"],
            "expectedSenseCount": len(session["expected_sense_ids"]),
            "completedSenseCount": len(completed_ids),
            "persisted": True,
            "masteryManagedBy": "ECDICT",
        }
        try:
            _report_to_taskmesh(session, result)
            with get_db() as conn:
                conn.execute(
                    "UPDATE taskmesh_read_sessions SET status='reported',reported_at=?,report_error=NULL WHERE session_id=?",
                    (_now(), session_id),
                )
                conn.commit()
            return {"done": True, "reported": True, "result": result}
        except RuntimeError as exc:
            with get_db() as conn:
                conn.execute(
                    "UPDATE taskmesh_read_sessions SET report_error=? WHERE session_id=?",
                    (str(exc)[:2000], session_id),
                )
                conn.commit()
            return {"done": True, "reported": False, "report_error": str(exc), "result": result}

    question = create_question(include_future=True, allowed_sense_ids=remaining)
    if question.get("done"):
        return {
            "done": True, "reported": False,
            "blockedSenseIds": remaining,
            "message": question.get("message") or "部分计划义项暂时无法生成检测题，尚未向 TaskMesh 汇报完成。",
        }

    with get_db() as conn:
        sense_id = conn.execute(
            "SELECT sense_id FROM mastery_questions WHERE question_id=? AND mode='read'",
            (question["question_id"],),
        ).fetchone()["sense_id"]
        conn.execute(
            "INSERT INTO taskmesh_read_session_questions(session_id,question_id,sense_id) VALUES(?,?,?)",
            (session_id, question["question_id"], sense_id),
        )
        conn.commit()
    question["taskmesh_session_id"] = session_id
    return question


def record_taskmesh_read_answer(session_id: str, question_id: str):
    initialize_taskmesh_read_sessions()
    with get_db() as conn:
        row = conn.execute(
            """SELECT sq.answered_at FROM taskmesh_read_session_questions sq
               WHERE sq.session_id=? AND sq.question_id=?""",
            (session_id, question_id),
        ).fetchone()
        if row is None:
            raise ValueError("Question does not belong to this TaskMesh read-review session.")
        if not row["answered_at"]:
            conn.execute(
                "UPDATE taskmesh_read_session_questions SET answered_at=? WHERE session_id=? AND question_id=?",
                (_now(), session_id, question_id),
            )
            conn.commit()
    return next_taskmesh_read_question(session_id)
