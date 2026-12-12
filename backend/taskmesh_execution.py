"""TaskMesh execution sessions for ECDICT's date-specific write-review tasks."""
from datetime import date, datetime, timezone
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, ProxyHandler, build_opener
from uuid import uuid4

from .db import get_db
from .book_mastery import export_book_print, next_write_question

PROVIDER_KEY = "ecdict-write-review"


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def initialize_taskmesh_sessions():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS taskmesh_write_sessions (
                session_id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                execution_id TEXT NOT NULL,
                external_key TEXT NOT NULL,
                review_date TEXT NOT NULL,
                expected_words_json TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                reported_at TEXT,
                report_error TEXT,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS taskmesh_write_session_questions (
                session_id TEXT NOT NULL,
                question_id TEXT NOT NULL,
                word TEXT NOT NULL COLLATE NOCASE,
                answered_at TEXT,
                is_correct INTEGER,
                was_unknown INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(session_id, question_id),
                FOREIGN KEY(session_id) REFERENCES taskmesh_write_sessions(session_id) ON DELETE CASCADE
            )
        """)
        conn.commit()


def create_taskmesh_write_session(task_id: str, execution_id: str, external_key: str):
    match = re.fullmatch(r"ecdict-write-review-(\\d{4}-\\d{2}-\\d{2})", external_key or "")
    if not match:
        raise ValueError("TaskMesh task external key is not a dated ECDICT write-review task.")
    review_date = date.fromisoformat(match.group(1)).isoformat()
    plan = export_book_print("write")
    day = next((item for item in plan["days"] if item["date"] == review_date), None)
    if day is None:
        raise ValueError(f"No ECDICT write-review plan exists for {review_date}.")
    words = list(dict.fromkeys(
        str(item.get("word") or "").strip()
        for item in day.get("exercises", [])
        if str(item.get("word") or "").strip()
    ))
    if not words:
        raise ValueError(f"The ECDICT write-review plan for {review_date} is empty.")

    initialize_taskmesh_sessions()
    with get_db() as conn:
        existing = conn.execute(
            "SELECT session_id,review_date,expected_words_json FROM taskmesh_write_sessions WHERE task_id=? AND execution_id=?",
            (task_id, execution_id),
        ).fetchone()
        if existing:
            return {
                "sessionId": existing["session_id"],
                "reviewDate": existing["review_date"],
                "expectedWordCount": len(json.loads(existing["expected_words_json"])),
            }
    session_id = str(uuid4())
    with get_db() as conn:
        conn.execute(
            """INSERT INTO taskmesh_write_sessions
               (session_id,task_id,execution_id,external_key,review_date,expected_words_json,status,created_at)
               VALUES(?,?,?,?,?,?,'active',?)""",
            (session_id, task_id, execution_id, external_key, review_date,
             json.dumps(words, ensure_ascii=False), _now()),
        )
        conn.commit()
    return {"sessionId": session_id, "reviewDate": review_date, "expectedWordCount": len(words)}


def _get_session(session_id):
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM taskmesh_write_sessions WHERE session_id=?", (session_id,)
        ).fetchone()
    if row is None:
        raise KeyError("TaskMesh write-review session not found.")
    data = dict(row)
    data["expected_words"] = json.loads(data.pop("expected_words_json"))
    return data


def record_taskmesh_answer(session_id: str, question_id: str, correct=None, unknown=False):
    initialize_taskmesh_sessions()
    with get_db() as conn:
        question = conn.execute(
            """SELECT question_id,word,answered_at FROM taskmesh_write_session_questions
               WHERE session_id=? AND question_id=?""",
            (session_id, question_id),
        ).fetchone()
        if question is None:
            raise ValueError("Question does not belong to this TaskMesh session.")
        if question["answered_at"]:
            return {"recorded": False, "alreadyRecorded": True}
        conn.execute(
            """UPDATE taskmesh_write_session_questions
               SET answered_at=?,is_correct=?,was_unknown=? WHERE session_id=? AND question_id=?""",
            (_now(), None if correct is None else int(bool(correct)), int(bool(unknown)), session_id, question_id),
        )
        conn.commit()
    return {"recorded": True, "word": question["word"]}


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
    request = Request(url, data=body, headers={"Content-Type": "application/json", "Accept": "application/json"}, method="POST")
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(request, timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
        raise RuntimeError(f"TaskMesh execution report failed: {exc}") from exc


def next_taskmesh_write_question(session_id: str):
    session = _get_session(session_id)
    if session["status"] == "reported":
        return {"done": True, "reported": True, "review_date": session["review_date"]}

    with get_db() as conn:
        pending = conn.execute(
            """SELECT q.question_id,q.prompt,s.word,s.pos,m.next_review_date
               FROM taskmesh_write_session_questions sq
               JOIN mastery_questions q ON q.question_id=sq.question_id
               JOIN word_senses s ON s.id=q.sense_id AND s.mode='write'
               JOIN sense_mastery m ON m.sense_id=s.id AND m.mode='write'
               WHERE sq.session_id=? AND sq.answered_at IS NULL
               LIMIT 1""",
            (session_id,),
        ).fetchone()
        completed_rows = conn.execute(
            """SELECT DISTINCT word FROM taskmesh_write_session_questions
               WHERE session_id=? AND answered_at IS NOT NULL""",
            (session_id,),
        ).fetchall()
        stats = conn.execute(
            """SELECT SUM(CASE WHEN is_correct=1 THEN 1 ELSE 0 END) AS correct_count,
                      SUM(CASE WHEN is_correct=0 THEN 1 ELSE 0 END) AS incorrect_count,
                      SUM(was_unknown) AS unknown_count
               FROM taskmesh_write_session_questions WHERE session_id=? AND answered_at IS NOT NULL""",
            (session_id,),
        ).fetchone()

    if pending:
        return {
            "done": False, "question_id": pending["question_id"], "prompt": pending["prompt"],
            "word": pending["word"], "pos": pending["pos"], "due_date": pending["next_review_date"],
            "taskmesh_session_id": session_id,
        }

    completed = {row["word"].casefold() for row in completed_rows}
    remaining = [word for word in session["expected_words"] if word.casefold() not in completed]
    if not remaining:
        result = {
            "protocol": "ecdict-taskmesh-write-review-v1",
            "reviewDate": session["review_date"],
            "expectedWordCount": len(session["expected_words"]),
            "completedWordCount": len(completed),
            "completedWords": sorted(completed),
            "correctCount": int(stats["correct_count"] or 0),
            "incorrectCount": int(stats["incorrect_count"] or 0),
            "unknownCount": int(stats["unknown_count"] or 0),
        }
        try:
            _report_to_taskmesh(session, result)
            with get_db() as conn:
                conn.execute(
                    "UPDATE taskmesh_write_sessions SET status='reported',reported_at=?,report_error=NULL WHERE session_id=?",
                    (_now(), session_id),
                )
                conn.commit()
            return {"done": True, "reported": True, "result": result}
        except RuntimeError as exc:
            with get_db() as conn:
                conn.execute(
                    "UPDATE taskmesh_write_sessions SET report_error=? WHERE session_id=?",
                    (str(exc)[:2000], session_id),
                )
                conn.commit()
            return {"done": True, "reported": False, "report_error": str(exc), "result": result}

    question = next_write_question(
        include_future=True,
        allowed_words=remaining,
    )
    if question.get("done"):
        return {
            "done": True,
            "reported": False,
            "blockedWords": remaining,
            "message": "部分计划单词当前没有可生成的检测题，尚未向 TaskMesh 汇报完成。",
        }

    with get_db() as conn:
        conn.execute(
            """INSERT INTO taskmesh_write_session_questions(session_id,question_id,word)
               VALUES(?,?,?)""",
            (session_id, question["question_id"], question["word"]),
        )
        conn.commit()
    question["taskmesh_session_id"] = session_id
    return question
