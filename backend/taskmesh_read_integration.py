"""Read-only export of the ECDICT read vocabulary book to TaskMesh."""
from collections import defaultdict
from datetime import datetime, timezone
from math import ceil

from .db import get_db


def build_taskmesh_read_output() -> dict:
    """Create one date-only reading task per study date; never quiz or mutate mastery."""
    grouped = defaultdict(list)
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
        if len(study_date) != 10:
            continue
        grouped[study_date].append({
            "word": str(row["word"] or "").strip(),
            "translation": str(row["translation"] or "").strip(),
        })

    tasks = []
    for study_date, entries in sorted(grouped.items()):
        entries = [entry for entry in entries if entry["word"]]
        if not entries:
            continue
        words = [entry["word"] for entry in entries]
        meanings = [
            f'{entry["word"]}：{entry["translation"]}'
            for entry in entries if entry["translation"]
        ]
        description = (
            f"阅读 ECDICT 读单词本中本日收录的 {len(words)} 个单词，结合词典释义熟悉拼写与词义。\n"
            "本任务仅用于阅读，不进行拼写检测，不改变单词掌握度或复习状态。\n\n"
            "单词列表：\n" + "\n".join(meanings or words)
        )
        tasks.append({
            "external_key": f"ecdict-read-vocabulary-{study_date}",
            "title": "ECDICT 读单词",
            "description": description,
            "priority": 4,
            "schedule_kind": "date_only",
            "scheduled_start_date": study_date,
            "estimated_duration_minutes": max(1, ceil(len(words) * 30 / 60)),
        })

    return {
        "protocol_version": 2,
        "provider": "ecdict-read-vocabulary",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "tasks": tasks,
    }
