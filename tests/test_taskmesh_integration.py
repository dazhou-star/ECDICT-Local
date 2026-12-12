import unittest

from backend.taskmesh_integration import build_taskmesh_output


class TaskMeshIntegrationTests(unittest.TestCase):
    def test_exports_only_write_review_days_as_date_only_tasks(self):
        plan = {
            "mode": "write",
            "days": [
                {"date": "2026-12-13", "label": "周日",
                 "exercises": [{"word": "abandon", "prompt": "放弃", "pos": "v"}]},
                {"date": "2026-12-14", "label": "周一", "exercises": []},
            ],
        }
        result = build_taskmesh_output(plan)
        self.assertEqual(result["protocol_version"], 2)
        self.assertEqual(result["provider"], "ecdict-write-review")
        self.assertEqual(len(result["tasks"]), 1)
        task = result["tasks"][0]
        self.assertEqual(task["external_key"], "ecdict-write-review-2026-12-13")
        self.assertEqual(task["schedule_kind"], "date_only")
        self.assertEqual(task["scheduled_start_date"], "2026-12-13")
        self.assertEqual(task["title"], "ECDICT 写单词复习")
        self.assertEqual(task["estimated_duration_minutes"], 1)
        self.assertIn("30 秒（每词 30 秒）", task["description"])
        self.assertNotIn("2026-12-13", task["title"])
        self.assertNotIn("周日", task["title"])

    def test_refuses_to_export_read_book(self):
        with self.assertRaises(ValueError):
            build_taskmesh_output({"mode": "read", "days": []})


if __name__ == "__main__":
    unittest.main()
