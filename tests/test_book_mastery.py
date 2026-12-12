import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from backend import db
from backend.book_mastery import initialize_books_mastery, get_overview, list_book_senses, next_write_question, answer_write_question, guess_write_question
from backend.mastery import set_word_unknown


class IndependentBookMasteryTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "mastery.sqlite3"
        self.path_patch = patch.object(db, "DATABASE_PATH", self.database_path)
        self.path_patch.start()
        db.init_favorites_table()
        db.init_vocabulary_books()
        with db.get_db() as conn:
            conn.execute("CREATE TABLE words (word TEXT PRIMARY KEY COLLATE NOCASE, translation TEXT)")
            conn.execute("INSERT INTO words(word,translation) VALUES ('light','n. 光；灯\nv. 点燃')")
            study_date = (date.today() - timedelta(days=1)).isoformat()
            for mode in ("read", "write"):
                conn.execute(
                    "INSERT INTO vocabulary_books(word,mode,added_at,study_date) VALUES ('light',?,?,?)",
                    (mode, "2026-11-28T00:00:00+00:00", study_date),
                )
            conn.commit()
        initialize_books_mastery()

    def tearDown(self):
        self.path_patch.stop()
        self.temp_dir.cleanup()

    def test_only_write_book_receives_new_mastery_rows(self):
        write = list_book_senses("write")
        self.assertEqual({x["word"] for x in write}, {"light"})
        with db.get_db() as conn:
            modes = conn.execute(
                "SELECT DISTINCT mode FROM sense_mastery ORDER BY mode"
            ).fetchall()
        self.assertEqual([x["mode"] for x in modes], ["write"])
        with self.assertRaises(ValueError):
            list_book_senses("read")

    def test_reinitialization_preserves_legacy_read_history_without_creating_new_read_review(self):
        with db.get_db() as conn:
            cursor = conn.execute(
                """INSERT INTO word_senses(word,mode,pos,sense_text,source_translation,source_order,review_state,created_at)
                   VALUES('legacy','read','n','旧记录','旧释义',0,'active','2026-11-28T00:00:00+00:00')"""
            )
            sense_id = cursor.lastrowid
            fragment = conn.execute(
                "INSERT INTO sense_fragments(sense_id,fragment,source_order) VALUES(?,?,0)",
                (sense_id, "旧释义"),
            ).lastrowid
            conn.execute(
                """INSERT INTO sense_mastery(sense_id,mode,next_review_date,streak,interval_days,total_correct)
                   VALUES(?,'read','2030-01-01',4,15,7)""", (sense_id,)
            )
            conn.execute(
                """INSERT INTO sense_test_history(sense_id,fragment_id,mode,fragment_snapshot,selected_answer,
                   correct_answer,options_json,is_correct,tested_at)
                   VALUES(?,?,'read','旧释义','旧释义','旧释义','[]',1,'2026-11-28T00:00:00+00:00')""",
                (sense_id, fragment),
            )
            conn.commit()
        initialize_books_mastery()
        with db.get_db() as conn:
            mastery = conn.execute(
                "SELECT total_correct,streak,next_review_date FROM sense_mastery WHERE sense_id=? AND mode='read'",
                (sense_id,),
            ).fetchone()
            history = conn.execute(
                "SELECT COUNT(*) FROM sense_test_history WHERE sense_id=? AND mode='read'",
                (sense_id,),
            ).fetchone()[0]
        self.assertEqual(tuple(mastery), (7, 4, "2030-01-01"))
        self.assertEqual(history, 1)

    def test_dictionary_supported_synonym_is_not_marked_wrong_and_unlocks_hints(self):
        with db.get_db() as conn:
            conn.execute("INSERT INTO words(word,translation) VALUES ('dispute','n. 争论；辩论')")
            sense = conn.execute(
                "SELECT id FROM word_senses WHERE word='light' AND mode='write' ORDER BY id LIMIT 1"
            ).fetchone()
            fragment = conn.execute(
                "SELECT id FROM sense_fragments WHERE sense_id=? ORDER BY id LIMIT 1",
                (sense["id"],),
            ).fetchone()
            conn.execute(
                """INSERT INTO mastery_questions
                   (question_id,sense_id,fragment_id,mode,prompt,correct_answer,options_json,created_at)
                   VALUES ('synonym-test',?,?, 'write','争论','argument','[]','2026-11-28T00:00:00+00:00')""",
                (sense["id"], fragment["id"]),
            )
            conn.execute("INSERT INTO write_question_progress(question_id,attempts) VALUES('synonym-test',0)")
            conn.commit()

        first = guess_write_question("synonym-test", "dispute")
        second = guess_write_question("synonym-test", "dispute")
        self.assertTrue(first["accepted_synonym"])
        self.assertFalse(first["finished"])
        self.assertIn("首字母", first["hint"])
        self.assertIn("字母", second["hint"])
        self.assertEqual(get_overview("write")["tests"], 0)

    def test_write_question_uses_chinese_prompt_and_spelling_answer(self):
        question = next_write_question()
        self.assertFalse(question["done"])
        self.assertTrue(question["prompt"])
        result = answer_write_question(question["question_id"], "not-the-answer")
        self.assertFalse(result["correct"])
        self.assertEqual(result["interval_days"], 1)
        with self.assertRaises(ValueError):
            get_overview("read")
        self.assertEqual(get_overview("write")["tests"], 1)

    def test_word_can_be_marked_unknown_and_unmarked(self):
        marked = set_word_unknown("light", True)
        self.assertTrue(marked["is_unknown"])
        with db.get_db() as conn:
            row = conn.execute("SELECT is_unknown FROM word_recognition WHERE word='light'").fetchone()
        self.assertEqual(row["is_unknown"], 1)
        cleared = set_word_unknown("light", False)
        self.assertFalse(cleared["is_unknown"])
        with db.get_db() as conn:
            row = conn.execute("SELECT 1 FROM word_recognition WHERE word='light'").fetchone()
        self.assertIsNone(row)

    def test_write_question_can_include_not_yet_due_words(self):
        with db.get_db() as conn:
            conn.execute("UPDATE sense_mastery SET next_review_date='2999-01-01' WHERE mode='write'")
            conn.commit()
        self.assertTrue(next_write_question()["done"])
        question = next_write_question(include_future=True)
        self.assertFalse(question["done"])


if __name__ == "__main__":
    unittest.main()
