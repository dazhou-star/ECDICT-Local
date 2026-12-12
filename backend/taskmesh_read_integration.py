"""Project ECDICT's existing read-book review schedule into TaskMesh.

ECDICT remains the source of truth for read-book mastery, question generation,
answer history, and spaced-repetition intervals. This module only projects
active senses' persisted next_review_date values into TaskMesh tasks.
"""
from collections import defaultdict
from datetime import date, datetime, timezone
from math import ceil

from .db import get_db
from .book_mastery import initialize_books_mastery


def build_taskmesh_read_output() -> dict:
    """Export due read-book review groups, not passive collection-date lists."""
    initialize_books_mastery()
    today = date.today()
    grouped = defaultdict(lambda: {"sense_ids": [], "words": set()})

    with get_db() as conn:
        rows = conn.execute(
            """SELECT s.id AS sense_id, s.word, m.next_review_date
               FROM word_senses s
               JOIN vocabulary_books b
                 ON b.word=s.word COLLATE NOCASE AND b.mode=s.mode
               JOIN sense_mastery m
                 ON m.sense_id=s.id AND m.mode=s.mode
               WHERE s.mode='read'
                 AND s.review_state='active'
                 AND m.mode='read'
                 AND m.next_review_date IS NOT NULL
               ORDER BY m.next_review_date, s.word COLLATE NOCASE, s.source_order"""
        ).fetchall()

    for row in rows:
        try:
            due_date = date.fromisoformat(str(row["next_review_date"]))
        except (TypeError, ValueError):
            continue
        # Overdue senses belong to today's work; future intervals retain their date.
        scheduled_date = max(due_date, today).isoformat()
        group = grouped[scheduled_date]
        group["sense_ids"].append(int(row["sense_id"]))
        word = str(row["word"] or "").strip()
        if word:
            group["words"].add(word)

    tasks = []
    for scheduled_date, group in sorted(grouped.items()):
        sense_count = len(group["sense_ids"])
        words = sorted(group["words"], key=str.casefold)
        if not sense_count:
            continue
        word_preview = ", ".join(words[:40])
        if len(words) > 40:
            word_preview += f" 等另外 {len(words) - 40} 词"
        description = (
            f"完成 ECDICT 读单词本中本日到期的 {sense_count} 个义项复习"
            f"（涉及 {len(words)} 个单词）。\n"
            "请打开 ECDICT 的“读词检测”，完成英文→中文四选一检测。"
            "答题记录、义项掌握度和下次复习日期均由 ECDICT 原有算法保存与更新；"
            "完成检测后再回到 TaskMesh 确认任务。\n\n"
            f"本日单词：{word_preview}"
        )
        tasks.append({
            "external_key": f"ecdict-read-review-{scheduled_date}",
            "title": f"ECDICT 读词检测与复习（{len(words)} 词）",
            "description": description,
            "priority": 5,
            "schedule_kind": "date_only",
            "scheduled_start_date": scheduled_date,
            "estimated_duration_minutes": max(1, ceil(sense_count * 45 / 60)),
        })

    return {
        "protocol_version": 2,
        "provider": "ecdict-read-review",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "tasks": tasks,
    }
