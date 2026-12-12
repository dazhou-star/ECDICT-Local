"""Read-only export of the ECDICT read vocabulary book to TaskMesh."""
from collections import defaultdict
from datetime import date, datetime, timezone
from math import ceil

from .db import get_db


def _concise_meaning(value: str) -> str:
    """Keep the first dictionary line and at most three concise glosses."""
    normalized = (value or "").replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\r", "\n")
    first_line = next((line.strip() for line in normalized.splitlines() if line.strip()), "")
    if not first_line:
        return ""

    # Keep the part-of-speech marker (e.g. "n.") while limiting long entries
    # that otherwise overwhelm a simple reading task.
    marker = ""
    glosses = first_line
    if ". " in first_line:
        marker, glosses = first_line.split(". ", 1)
        marker += ". "
    concise = [part.strip() for part in glosses.split(",") if part.strip()][:3]
    return marker + "，".join(concise) if concise else first_line


def build_taskmesh_read_output() -> dict:
    """Export read-book words as date-grouped reading tasks; never quiz or mutate mastery."""
    grouped = defaultdict(list)
    today = date.today()

    with get_db() as conn:
        rows = conn.execute(
            """SELECT b.word, b.study_date, w.translation
               FROM vocabulary_books b
               LEFT JOIN words w ON w.word=b.word COLLATE NOCASE
               WHERE b.mode='read'
               ORDER BY b.study_date, b.word COLLATE NOCASE"""
        ).fetchall()

    for row in rows:
        study_date = str(row["study_date"] or "").strip()
        try:
            parsed_date = date.fromisoformat(study_date)
        except ValueError:
            continue

        # Old imported/favorited words should not create tasks in the past.
        # Preserve their external key (original collection date) so TaskMesh
        # updates the existing task instead of creating a duplicate.
        scheduled_date = max(parsed_date, today).isoformat()
        grouped[(study_date, scheduled_date)].append({
            "word": str(row["word"] or "").strip(),
            "translation": _concise_meaning(str(row["translation"] or "")),
        })

    tasks = []
    for (study_date, scheduled_date), entries in sorted(grouped.items()):
        entries = [entry for entry in entries if entry["word"]]
        if not entries:
            continue

        meanings = [
            f'{entry["word"]}：{entry["translation"]}'
            for entry in entries
        ]
        description = (
            f"阅读 ECDICT 读单词本中的 {len(entries)} 个单词，熟悉拼写和核心词义。\n"
            "打开 ECDICT 读单词本查看单词；本任务只需阅读，不进行拼写检测。\n\n"
            + "\n".join(meanings)
        )
        tasks.append({
            "external_key": f"ecdict-read-vocabulary-{study_date}",
            "title": f"ECDICT 读单词（{len(entries)} 词）",
            "description": description,
            "priority": 4,
            "schedule_kind": "date_only",
            "scheduled_start_date": scheduled_date,
            "estimated_duration_minutes": max(1, ceil(len(entries) * 30 / 60)),
        })

    return {
        "protocol_version": 2,
        "provider": "ecdict-read-vocabulary",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "tasks": tasks,
    }
