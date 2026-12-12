import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from backend import db
from backend import vocabulary_profile as vp

class VocabularyProfileTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.patch=patch.object(db,"DATABASE_PATH",Path(self.tmp.name)/"test.sqlite")
        self.patch.start()
        with db.get_db() as conn:
            conn.execute("CREATE TABLE words(word TEXT PRIMARY KEY,translation TEXT,pos TEXT,frq TEXT)")
            conn.executemany("INSERT INTO words(word,translation,pos,frq) VALUES(?,?,?,?)",[
                ("the","冠词","a","1"),("and","连词","c","2"),("abandon","放弃","v","100"),
                ("zephyr","和风","n","900"),("quasar","类星体","n","1200"),("not-ranked","无排名","n","0")])
            conn.commit()
        vp.init_vocabulary_profile()
    def tearDown(self):
        self.patch.stop();self.tmp.cleanup()
    def test_quantiles_come_from_current_dictionary(self):
        with db.get_db() as conn:
            p=conn.execute("SELECT q1,q5,q20,q50,frq_count FROM vocabulary_profile").fetchone()
        self.assertEqual(p["frq_count"],5)
        self.assertLessEqual(p["q1"],p["q5"])
        self.assertLessEqual(p["q5"],p["q20"])
        self.assertLessEqual(p["q20"],p["q50"])
    def test_personal_status_persists(self):
        vp.set_word_status("abandon","mastered")
        self.assertEqual(vp.overview()["status_counts"]["mastered"],1)
    def test_assessment_records_result_and_resumes(self):
        session=vp.start_assessment("L4",30)
        self.assertLessEqual(session["session"]["total"],30)
        item=session["current_item"]
        updated=vp.answer_assessment(session["session"]["session_id"],item["word"],"unsure")
        self.assertEqual(updated["session"]["answered"],1)
        self.assertEqual(updated["items"][0]["result"],"unsure")
    def test_cannot_answer_out_of_order(self):
        session=vp.start_assessment("L4",30)
        with self.assertRaises(ValueError):
            vp.answer_assessment(session["session"]["session_id"],"wrong-word","mastered")
    def test_invalid_status_rejected(self):
        with self.assertRaises(ValueError):
            vp.set_word_status("abandon","maybe")

if __name__=="__main__":unittest.main()
