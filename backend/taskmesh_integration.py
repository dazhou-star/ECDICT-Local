"""Read-only export of ECDICT's write-book weekly review plan to TaskMesh."""
from datetime import datetime, timezone


def build_taskmesh_output(plan: dict) -> dict:
    """Convert the existing six-day write-book plan into Provider protocol v2.

    This does not alter study dates, mastery, next-review dates, or test history.
    Reading vocabulary is never exported.
    """
    if not isinstance(plan, dict) or plan.get("mode") != "write":
        raise ValueError("TaskMesh integration only exports the write vocabulary book.")

    tasks = []
    for day in plan.get("days") or []:
        exercises = day.get("exercises") or []
        if not exercises:
            continue
        review_date = str(day.get("date") or "")
        if len(review_date) != 10:
            raise ValueError("Every review day must contain an ISO calendar date.")
        label = str(day.get("label") or "").strip()
        count = len(exercises)
        title_day = f"{label} · " if label else ""
        description = (
            f"根据 ECDICT 写单词本的复习计划，完成本日 {count} 个单词的拼写复习。\n\n"
            "请打开 ECDICT 的“写词检测”完成检测。检测结果、义项掌握度和下次复习日期仍由 ECDICT 保存；"
            "完成后再回到 TaskMesh 确认本任务。"
        )
        tasks.append({
            "external_key": f"ecdict-write-review-{review_date}",
            "title": f"ECDICT 写单词复习 · {title_day}{review_date}",
            "description": description,
            "priority": 5,
            "schedule_kind": "date_only",
            "scheduled_start_date": review_date,
        })

    return {
        "protocol_version": 2,
        "provider": "ecdict-write-review",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "tasks": tasks,
    }
