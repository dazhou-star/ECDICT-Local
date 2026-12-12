from datetime import date, timedelta

from backend import taskmesh_read_integration as integration


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class _Connection:
    def __init__(self, rows):
        self.rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, _query):
        return _Rows(self.rows)


def test_read_export_uses_persisted_due_dates_and_groups_senses(monkeypatch):
    today = date.today()
    rows = [
        {"sense_id": 1, "word": "abandon", "next_review_date": (today - timedelta(days=2)).isoformat()},
        {"sense_id": 2, "word": "abandon", "next_review_date": today.isoformat()},
        {"sense_id": 3, "word": "ability", "next_review_date": (today + timedelta(days=1)).isoformat()},
    ]
    monkeypatch.setattr(integration, "initialize_books_mastery", lambda: None)
    monkeypatch.setattr(integration, "get_db", lambda: _Connection(rows))

    payload = integration.build_taskmesh_read_output()

    assert payload["protocol_version"] == 2
    assert payload["provider"] == "ecdict-read-vocabulary"
    assert len(payload["tasks"]) == 2

    today_task, future_task = payload["tasks"]
    assert today_task["external_key"] == f"ecdict-read-vocabulary-{today.isoformat()}"
    assert today_task["scheduled_start_date"] == today.isoformat()
    assert "2 个义项复习" in today_task["description"]
    assert "英文→中文四选一检测" in today_task["description"]
    assert "abandon" in today_task["description"]

    tomorrow = (today + timedelta(days=1)).isoformat()
    assert future_task["external_key"] == f"ecdict-read-vocabulary-{tomorrow}"
    assert future_task["scheduled_start_date"] == tomorrow
    assert "ability" in future_task["description"]


def test_read_export_returns_no_task_when_no_active_senses_are_due(monkeypatch):
    monkeypatch.setattr(integration, "initialize_books_mastery", lambda: None)
    monkeypatch.setattr(integration, "get_db", lambda: _Connection([]))

    payload = integration.build_taskmesh_read_output()

    assert payload["provider"] == "ecdict-read-vocabulary"
    assert payload["tasks"] == []
