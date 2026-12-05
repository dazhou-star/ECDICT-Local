"""Personal vocabulary profile, frequency tiers and resumable self-assessment."""
from datetime import datetime, timezone
import re
from uuid import uuid4
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from .db import get_db
from .lemma import normalize_words

router = APIRouter()
WORD_RE = re.compile(r"^[A-Za-z][A-Za-z'-]*$")
LEVELS = ("L0", "L1", "L2", "L3", "L4")
LEVEL_LABELS = {"L0":"极高频","L1":"高频","L2":"常用进阶","L3":"低频拓展","L4":"低频/专业"}
BATCH_SIZE = 30

def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def init_vocabulary_profile():
    with get_db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS vocabulary_profile (
            id INTEGER PRIMARY KEY CHECK(id=1), word_count INTEGER NOT NULL DEFAULT 0,
            frq_count INTEGER NOT NULL DEFAULT 0, q1 INTEGER NOT NULL DEFAULT 0,
            q5 INTEGER NOT NULL DEFAULT 0, q20 INTEGER NOT NULL DEFAULT 0,
            q50 INTEGER NOT NULL DEFAULT 0, calculated_at TEXT NOT NULL DEFAULT ''
        );
        INSERT OR IGNORE INTO vocabulary_profile(id) VALUES(1);
        CREATE TABLE IF NOT EXISTS personal_word_status (
            word TEXT PRIMARY KEY COLLATE NOCASE,
            status TEXT NOT NULL CHECK(status IN ('mastered','unknown','unsure')),
            source TEXT NOT NULL DEFAULT 'manual', confidence REAL,
            note TEXT NOT NULL DEFAULT '', first_seen_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_personal_status_status ON personal_word_status(status,updated_at DESC);
        CREATE TABLE IF NOT EXISTS vocabulary_assessment_sessions (
            session_id TEXT PRIMARY KEY, level TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'active' CHECK(state IN ('active','completed','abandoned')),
            total INTEGER NOT NULL, answered INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_vocab_assessment_state ON vocabulary_assessment_sessions(state,updated_at DESC);
        CREATE TABLE IF NOT EXISTS vocabulary_assessment_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL REFERENCES vocabulary_assessment_sessions(session_id) ON DELETE CASCADE,
            word TEXT NOT NULL COLLATE NOCASE, position INTEGER NOT NULL,
            result TEXT CHECK(result IN ('mastered','unknown','unsure')), answered_at TEXT,
            UNIQUE(session_id,word), UNIQUE(session_id,position)
        );
        CREATE INDEX IF NOT EXISTS idx_vocab_assessment_items_session ON vocabulary_assessment_items(session_id,position);
        """)
        conn.commit()
    refresh_frequency_profile()

def refresh_frequency_profile():
    """Derive percentile cutoffs from this database; no assumed absolute frq thresholds."""
    with get_db() as conn:
        cols={r["name"] for r in conn.execute("PRAGMA table_info(words)")}
        if not {"word","frq"}.issubset(cols):
            raise RuntimeError("ECDICT words 表缺少 word/frq 字段，无法建立词频分层")
        where="word GLOB '[A-Za-z]*' AND word NOT GLOB '*[^A-Za-z-]*' AND CAST(frq AS INTEGER)>0"
        count=conn.execute("SELECT COUNT(*) FROM words WHERE "+where).fetchone()[0]
        total=conn.execute("SELECT COUNT(*) FROM words").fetchone()[0]
        if not count: raise RuntimeError("ECDICT 中没有可用的正数 frq 词频排名")
        cutoffs=[]
        for pct in (0.01,0.05,0.20,0.50):
            offset=min(count-1,max(0,int((count-1)*pct)))
            value=conn.execute("SELECT CAST(frq AS INTEGER) FROM words WHERE "+where+
                " ORDER BY CAST(frq AS INTEGER),word COLLATE NOCASE LIMIT 1 OFFSET ?",(offset,)).fetchone()[0]
            cutoffs.append(int(value))
        conn.execute("UPDATE vocabulary_profile SET word_count=?,frq_count=?,q1=?,q5=?,q20=?,q50=?,calculated_at=? WHERE id=1",
                     (total,count,*cutoffs,now_iso()))
        conn.commit()
        return {"word_count":total,"frq_count":count,"cutoffs":dict(zip(("q1","q5","q20","q50"),cutoffs))}

def _profile(conn):
    row=conn.execute("SELECT * FROM vocabulary_profile WHERE id=1").fetchone()
    total=conn.execute("SELECT COUNT(*) FROM words").fetchone()[0]
    if row is None or row["word_count"]!=total or not row["frq_count"]:
        refresh_frequency_profile()
        row=conn.execute("SELECT * FROM vocabulary_profile WHERE id=1").fetchone()
    return row

def _level(frq,p):
    try: rank=int(frq or 0)
    except (TypeError,ValueError): rank=0
    if rank<=0:return None
    if rank<=p["q1"]:return "L0"
    if rank<=p["q5"]:return "L1"
    if rank<=p["q20"]:return "L2"
    if rank<=p["q50"]:return "L3"
    return "L4"

def _bounds(level,p):
    return {"L0":(None,p["q1"]),"L1":(p["q1"],p["q5"]),
            "L2":(p["q5"],p["q20"]),"L3":(p["q20"],p["q50"]),"L4":(p["q50"],None)}[level]

def _tier_count(conn,level,p):
    low,high=_bounds(level,p)
    clauses=["word GLOB '[A-Za-z]*'","word NOT GLOB '*[^A-Za-z-]*'","CAST(frq AS INTEGER)>0"]
    args=[]
    if low is not None:clauses.append("CAST(frq AS INTEGER)>?");args.append(low)
    if high is not None:clauses.append("CAST(frq AS INTEGER)<=?");args.append(high)
    return conn.execute("SELECT COUNT(*) FROM words WHERE "+" AND ".join(clauses),args).fetchone()[0]

def overview():
    with get_db() as conn:
        p=_profile(conn)
        counts={r["status"]:r["n"] for r in conn.execute("SELECT status,COUNT(*) n FROM personal_word_status GROUP BY status")}
        active=conn.execute("SELECT session_id,level,total,answered,created_at,updated_at FROM vocabulary_assessment_sessions WHERE state='active' ORDER BY updated_at DESC LIMIT 1").fetchone()
        tiers=[{"level":lv,"label":LEVEL_LABELS[lv],"count":_tier_count(conn,lv,p)} for lv in LEVELS]
        return {"dictionary_words":p["word_count"],"frequency_words":p["frq_count"],
                "frequency_cutoffs":{"top_1_percent":p["q1"],"top_5_percent":p["q5"],"top_20_percent":p["q20"],"top_50_percent":p["q50"]},
                "calculated_at":p["calculated_at"],"tiers":tiers,
                "status_counts":{k:counts.get(k,0) for k in ("mastered","unknown","unsure")},
                "active_session":dict(active) if active else None}

def list_words(level=None,status=None,q="",limit=100,offset=0):
    if level and level not in LEVELS:raise ValueError("无效词频等级")
    if status and status not in ("mastered","unknown","unsure"):raise ValueError("无效掌握状态")
    limit=max(1,min(int(limit),200));offset=max(0,int(offset))
    with get_db() as conn:
        p=_profile(conn)
        clauses=["w.word GLOB '[A-Za-z]*'","w.word NOT GLOB '*[^A-Za-z-]*'",
                 "CAST(w.frq AS INTEGER)>0","w.translation<>''"]
        args=[]
        if q:
            clauses.append("lower(w.word) LIKE ?");args.append("%"+q.casefold()+"%")
        if status:
            clauses.append("s.status=?");args.append(status)
        if level:
            low,high=_bounds(level,p)
            if low is not None:
                clauses.append("CAST(w.frq AS INTEGER)>?");args.append(low)
            if high is not None:
                clauses.append("CAST(w.frq AS INTEGER)<=?");args.append(high)
        rows=conn.execute(
            "SELECT w.word,w.translation,w.frq,s.status,s.source,s.updated_at "
            "FROM words w LEFT JOIN personal_word_status s ON s.word=w.word COLLATE NOCASE "
            "WHERE "+" AND ".join(clauses)+
            " ORDER BY CAST(w.frq AS INTEGER),w.word COLLATE NOCASE LIMIT ? OFFSET ?",
            args+[limit,offset]).fetchall()
        items=[]
        for row in rows:
            item=dict(row);item["level"]=_level(row["frq"],p);items.append(item)
        return {"items":items,"limit":limit,"offset":offset}

def set_word_status(word,status,source="manual",note=""):
    word=(word or "").strip()
    if not WORD_RE.fullmatch(word):raise ValueError("请输入有效的英文词头")
    if status not in ("mastered","unknown","unsure"):raise ValueError("状态必须是 mastered、unknown 或 unsure")
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM words WHERE word=? COLLATE NOCASE",(word,)).fetchone():raise LookupError("该词不在 ECDICT 词库中")
        now=now_iso()
        conn.execute("""INSERT INTO personal_word_status(word,status,source,note,first_seen_at,updated_at)
          VALUES(?,?,?,?,?,?) ON CONFLICT(word) DO UPDATE SET status=excluded.status,source=excluded.source,
          note=excluded.note,updated_at=excluded.updated_at""",(word,status,source,note[:500],now,now))
        conn.commit()
    return {"word":word,"status":status,"source":source,"updated_at":now}

def get_session(session_id):
    with get_db() as conn:
        s=conn.execute("SELECT * FROM vocabulary_assessment_sessions WHERE session_id=?",(session_id,)).fetchone()
        if not s:return None
        item=conn.execute("SELECT word,position FROM vocabulary_assessment_items WHERE session_id=? AND result IS NULL ORDER BY position LIMIT 1",(session_id,)).fetchone()
        items=[dict(r) for r in conn.execute("""SELECT i.word,i.position,i.result,i.answered_at,w.translation,w.pos,w.frq FROM vocabulary_assessment_items i LEFT JOIN words w ON w.word=i.word COLLATE NOCASE WHERE i.session_id=? ORDER BY i.position""",(session_id,))]
        return {"session":dict(s),"current_item":dict(item) if item else None,"items":items}

def start_assessment(level,batch_size=30):
    if level not in LEVELS:raise ValueError("无效词频等级")
    batch_size=max(5,min(int(batch_size),BATCH_SIZE))
    with get_db() as conn:
        active=conn.execute("SELECT session_id FROM vocabulary_assessment_sessions WHERE state='active' ORDER BY updated_at DESC LIMIT 1").fetchone()
        if active:return get_session(active["session_id"])
        p=_profile(conn);low,high=_bounds(level,p)
        clauses=["w.word GLOB '[A-Za-z]*'","w.word NOT GLOB '*[^A-Za-z-]*'","CAST(w.frq AS INTEGER)>0","w.translation<>''","s.word IS NULL"]
        args=[]
        if low is not None:clauses.append("CAST(w.frq AS INTEGER)>?");args.append(low)
        if high is not None:clauses.append("CAST(w.frq AS INTEGER)<=?");args.append(high)
        candidates=conn.execute("SELECT w.word FROM words w LEFT JOIN personal_word_status s ON s.word=w.word COLLATE NOCASE WHERE "+" AND ".join(clauses)+" ORDER BY RANDOM() LIMIT ?",args+[batch_size]).fetchall()
        if not candidates:raise LookupError("该等级中没有尚未自测的词")
        sid=uuid4().hex;now=now_iso()
        conn.execute("INSERT INTO vocabulary_assessment_sessions(session_id,level,total,created_at,updated_at) VALUES(?,?,?,?,?)",(sid,level,len(candidates),now,now))
        conn.executemany("INSERT INTO vocabulary_assessment_items(session_id,word,position) VALUES(?,?,?)",[(sid,r["word"],i) for i,r in enumerate(candidates)])
        conn.commit()
    return get_session(sid)

def answer_assessment(session_id,word,result):
    if result not in ("mastered","unknown","unsure"):raise ValueError("无效自测结果")
    with get_db() as conn:
        s=conn.execute("SELECT * FROM vocabulary_assessment_sessions WHERE session_id=?",(session_id,)).fetchone()
        if not s or s["state"]!="active":raise LookupError("自测批次不存在或已结束")
        item=conn.execute("SELECT * FROM vocabulary_assessment_items WHERE session_id=? AND result IS NULL ORDER BY position LIMIT 1",(session_id,)).fetchone()
        if not item or item["word"].casefold()!=(word or "").strip().casefold():raise ValueError("当前题目已变化，请刷新后继续")
        now=now_iso()
        conn.execute("UPDATE vocabulary_assessment_items SET result=?,answered_at=? WHERE id=?",(result,now,item["id"]))
        conn.execute("""INSERT INTO personal_word_status(word,status,source,first_seen_at,updated_at)
          VALUES(?,?,'assessment',?,?) ON CONFLICT(word) DO UPDATE SET status=excluded.status,source='assessment',updated_at=excluded.updated_at""",
          (item["word"],result,now,now))
        answered=s["answered"]+1;state="completed" if answered>=s["total"] else "active"
        conn.execute("UPDATE vocabulary_assessment_sessions SET answered=?,state=?,updated_at=? WHERE session_id=?",(answered,state,now,session_id))
        conn.commit()
    return get_session(session_id)

def filter_text(text_value):
    tokens=list(dict.fromkeys(re.findall(r"[A-Za-z][A-Za-z'-]{1,}",text_value or "",re.I)))
    if not tokens:return {"tokens":0,"candidate_count":0,"candidates":[]}
    normalized=normalize_words(tokens)
    with get_db() as conn:
        p=_profile(conn);result=[]
        for raw,norm in zip(tokens,normalized):
            choices=norm.get("lemma_candidates") or [norm.get("word") or raw];matches=[]
            for choice in choices:
                row=conn.execute("""SELECT w.translation,w.frq,s.status FROM words w
                  LEFT JOIN personal_word_status s ON s.word=w.word COLLATE NOCASE
                  WHERE w.word=? COLLATE NOCASE LIMIT 1""",(choice,)).fetchone()
                if row:
                    tier=_level(row["frq"],p)
                    if row["status"]!="mastered" and tier not in (None,"L0","L1"):
                        matches.append({"word":choice,"translation":row["translation"],"level":tier,"status":row["status"]})
            if matches:result.append({"source":raw,"lemma_uncertain":bool(norm.get("lemma_uncertain")),"matches":matches})
        return {"tokens":len(tokens),"candidate_count":len(result),"candidates":result}


def start_grid_assessment(level,batch_size=30):
    session=start_assessment(level,batch_size);sid=session["session"]["session_id"]
    with get_db() as conn:
        rows=conn.execute("SELECT word FROM vocabulary_assessment_items WHERE session_id=?",(sid,)).fetchall();now=now_iso()
        conn.execute("UPDATE vocabulary_assessment_items SET result='mastered',answered_at=? WHERE session_id=? AND result IS NULL",(now,sid))
        conn.executemany("""INSERT INTO personal_word_status(word,status,source,first_seen_at,updated_at) VALUES(?,'mastered','assessment',?,?) ON CONFLICT(word) DO UPDATE SET status='mastered',source='assessment',updated_at=excluded.updated_at""",[(r["word"],now,now) for r in rows]);conn.commit()
    return get_session(sid)

def mark_grid_assessment_word(session_id,word,status):
    if status not in ("mastered","unknown","unsure"):raise ValueError("无效掌握状态")
    with get_db() as conn:
        s=conn.execute("SELECT * FROM vocabulary_assessment_sessions WHERE session_id=?",(session_id,)).fetchone()
        if not s or s["state"]!="active":raise LookupError("自测批次不存在或已结束")
        item=conn.execute("SELECT word FROM vocabulary_assessment_items WHERE session_id=? AND word=? COLLATE NOCASE",(session_id,word)).fetchone()
        if not item:raise LookupError("该词不属于当前自测批次")
        now=now_iso()
        conn.execute("UPDATE vocabulary_assessment_items SET result=?,answered_at=? WHERE session_id=? AND word=? COLLATE NOCASE",(status,now,session_id,item["word"]))
        conn.execute("""INSERT INTO personal_word_status(word,status,source,first_seen_at,updated_at) VALUES(?,?,'assessment',?,?) ON CONFLICT(word) DO UPDATE SET status=excluded.status,source='assessment',updated_at=excluded.updated_at""",(item["word"],status,now,now))
        marked=conn.execute("SELECT COUNT(*) FROM vocabulary_assessment_items WHERE session_id=? AND result IN ('unknown','unsure')",(session_id,)).fetchone()[0]
        conn.execute("UPDATE vocabulary_assessment_sessions SET answered=?,updated_at=? WHERE session_id=?",(marked,now,session_id));conn.commit()
    return get_session(session_id)

def finish_grid_assessment(session_id):
    with get_db() as conn:
        s=conn.execute("SELECT * FROM vocabulary_assessment_sessions WHERE session_id=?",(session_id,)).fetchone()
        if not s:raise LookupError("自测批次不存在")
        if s["state"]=="active":
            now=now_iso();conn.execute("UPDATE vocabulary_assessment_sessions SET state='completed',answered=total,updated_at=? WHERE session_id=?",(now,session_id));conn.commit()
    return get_session(session_id)

class StatusPayload(BaseModel):
    status:str
    note:str=""
class AssessmentStartPayload(BaseModel):
    level:str
    batch_size:int=Field(default=30,ge=5,le=30)
class AssessmentAnswerPayload(BaseModel):
    word:str
    result:str
class FilterPayload(BaseModel):
    text:str=Field(max_length=50000)

@router.get("/api/vocabulary-profile/overview")
def api_overview():return overview()
@router.get("/api/vocabulary-profile/words")
def api_words(level:str="",status:str="",q:str="",limit:int=Query(100,ge=1,le=200),offset:int=Query(0,ge=0)):
    try:return list_words(level or None,status or None,q,limit,offset)
    except ValueError as exc:raise HTTPException(422,str(exc))
@router.post("/api/vocabulary-profile/words/{word}")
def api_set_word(word:str,payload:StatusPayload):
    try:return set_word_status(word,payload.status,"manual",payload.note)
    except ValueError as exc:raise HTTPException(422,str(exc))
    except LookupError as exc:raise HTTPException(404,str(exc))
@router.delete("/api/vocabulary-profile/words/{word}")
def api_delete_word(word:str):
    with get_db() as conn:
        cur=conn.execute("DELETE FROM personal_word_status WHERE word=? COLLATE NOCASE",(word,));conn.commit()
    return {"deleted":cur.rowcount>0}
@router.post("/api/vocabulary-profile/initialize")
def api_initialize():
    try:return refresh_frequency_profile()
    except RuntimeError as exc:raise HTTPException(503,str(exc))
@router.get("/api/vocabulary-profile/assessment/active")
def api_active():
    with get_db() as conn:
        row=conn.execute("SELECT session_id FROM vocabulary_assessment_sessions WHERE state='active' ORDER BY updated_at DESC LIMIT 1").fetchone()
    return get_session(row["session_id"]) if row else {"session":None,"current_item":None,"items":[]}
@router.post("/api/vocabulary-profile/assessment/start")
def api_start(payload:AssessmentStartPayload):
    try:return start_assessment(payload.level,payload.batch_size)
    except ValueError as exc:raise HTTPException(422,str(exc))
    except LookupError as exc:raise HTTPException(409,str(exc))
@router.post("/api/vocabulary-profile/assessment/{session_id}/answer")
def api_answer(session_id:str,payload:AssessmentAnswerPayload):
    try:return answer_assessment(session_id,payload.word,payload.result)
    except ValueError as exc:raise HTTPException(409,str(exc))
    except LookupError as exc:raise HTTPException(404,str(exc))
@router.post("/api/vocabulary-profile/filter-preview")
def api_filter_preview(payload:FilterPayload):return filter_text(payload.text)


@router.post("/api/vocabulary-profile/assessment/grid/start")
def api_grid_start(payload:AssessmentStartPayload):
    try:return start_grid_assessment(payload.level,payload.batch_size)
    except ValueError as exc:raise HTTPException(422,str(exc))
    except LookupError as exc:raise HTTPException(409,str(exc))
@router.post("/api/vocabulary-profile/assessment/{session_id}/mark")
def api_grid_mark(session_id:str,payload:AssessmentAnswerPayload):
    try:return mark_grid_assessment_word(session_id,payload.word,payload.result)
    except ValueError as exc:raise HTTPException(422,str(exc))
    except LookupError as exc:raise HTTPException(404,str(exc))
@router.post("/api/vocabulary-profile/assessment/{session_id}/finish")
def api_grid_finish(session_id:str):
    try:return finish_grid_assessment(session_id)
    except LookupError as exc:raise HTTPException(404,str(exc))
