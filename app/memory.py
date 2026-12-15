"""Persistent long-term player memory and session-scoped short-term context."""
import json, os, sqlite3, uuid
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(os.getenv("SEVEN_DAYS_DB") or os.getenv("ABYSSAL_MEMORY_DB") or Path(__file__).with_name("seven_days.db"))

from contextlib import contextmanager

@contextmanager
def _connect():
    """Open, commit and always close. (sqlite3's own `with` commits but never closes, which leaked handles.)"""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con=sqlite3.connect(DB_PATH)
    con.row_factory=sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()

def init_db():
    with _connect() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS player_memories (
            id TEXT PRIMARY KEY,
            player_id TEXT NOT NULL,
            category TEXT NOT NULL,
            content TEXT NOT NULL,
            importance INTEGER NOT NULL DEFAULT 3,
            npc_name TEXT,
            created_at TEXT NOT NULL,
            last_seen TEXT NOT NULL,
            UNIQUE(player_id, category, content, npc_name)
        )""")
        con.execute("CREATE INDEX IF NOT EXISTS idx_player_memories ON player_memories(player_id, importance DESC, last_seen DESC)")

def save_long_memory(player_id, category, content, importance=3, npc_name=None):
    if not player_id or not content: return
    category=str(category or "choice")[:32]
    content=str(content).strip()[:350]
    if not content: return
    importance=max(1,min(5,int(importance or 3)))
    now=datetime.now(timezone.utc).isoformat()
    with _connect() as con:
        row=con.execute("""SELECT id FROM player_memories
          WHERE player_id=? AND category=? AND content=? AND COALESCE(npc_name,'')=COALESCE(?,'')""",
          (player_id,category,content,npc_name)).fetchone()
        if row:
            con.execute("UPDATE player_memories SET last_seen=?, importance=MAX(importance,?) WHERE id=?",(now,importance,row["id"]))
        else:
            con.execute("""INSERT INTO player_memories
              (id,player_id,category,content,importance,npc_name,created_at,last_seen)
              VALUES(?,?,?,?,?,?,?,?)""",(uuid.uuid4().hex,player_id,category,content,importance,npc_name,now,now))

def get_long_memories(player_id, limit=30, npc_name=None):
    with _connect() as con:
        if npc_name:
            rows=con.execute("""SELECT category,content,importance,npc_name,created_at,last_seen
                FROM player_memories WHERE player_id=? AND (npc_name IS NULL OR npc_name=?)
                ORDER BY importance DESC,last_seen DESC LIMIT ?""",(player_id,npc_name,limit)).fetchall()
        else:
            rows=con.execute("""SELECT category,content,importance,npc_name,created_at,last_seen
                FROM player_memories WHERE player_id=?
                ORDER BY importance DESC,last_seen DESC LIMIT ?""",(player_id,limit)).fetchall()
    return [dict(r) for r in rows]

def delete_long_memory(player_id, memory_id):
    with _connect() as con:
        cur=con.execute("DELETE FROM player_memories WHERE player_id=? AND id=?",(player_id,memory_id))
        return cur.rowcount>0

def list_long_memories(player_id, limit=50):
    with _connect() as con:
        rows=con.execute("""SELECT id,category,content,importance,npc_name,created_at,last_seen
          FROM player_memories WHERE player_id=? ORDER BY last_seen DESC LIMIT ?""",(player_id,limit)).fetchall()
    return [dict(r) for r in rows]

init_db()

# Milestone 4: durable expedition snapshots and relationship state.
def _ensure_milestone4():
    with _connect() as con:
        con.execute('''CREATE TABLE IF NOT EXISTS player_saves (
            player_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, state_json TEXT NOT NULL,
            updated_at TEXT NOT NULL)''')
        con.execute('''CREATE TABLE IF NOT EXISTS npc_relationships (
            player_id TEXT NOT NULL, npc_name TEXT NOT NULL, affinity INTEGER NOT NULL DEFAULT 0,
            trust INTEGER NOT NULL DEFAULT 0, hostility INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'stranger', history_json TEXT NOT NULL DEFAULT '[]',
            updated_at TEXT NOT NULL, PRIMARY KEY(player_id,npc_name))''')

def save_expedition(player_id, session_id, state):
    import json
    _ensure_milestone4(); now=datetime.now(timezone.utc).isoformat()
    # Never serialize transient request objects; state is plain game data.
    payload=json.dumps(state,ensure_ascii=False)
    with _connect() as con:
        con.execute('''INSERT INTO player_saves(player_id,session_id,state_json,updated_at) VALUES(?,?,?,?)
          ON CONFLICT(player_id) DO UPDATE SET session_id=excluded.session_id,state_json=excluded.state_json,updated_at=excluded.updated_at''',
          (player_id,session_id,payload,now))

def load_expedition(player_id):
    import json
    _ensure_milestone4()
    with _connect() as con:
        row=con.execute('SELECT session_id,state_json FROM player_saves WHERE player_id=?',(player_id,)).fetchone()
    if not row:return None
    try:return row['session_id'],json.loads(row['state_json'])
    except Exception:return None

def adjust_relationship(player_id,npc_name,affinity=0,trust=0,hostility=0,note=None):
    import json
    _ensure_milestone4(); now=datetime.now(timezone.utc).isoformat()
    with _connect() as con:
        row=con.execute('SELECT * FROM npc_relationships WHERE player_id=? AND npc_name=?',(player_id,npc_name)).fetchone()
        hist=json.loads(row['history_json']) if row else []
        if note: hist=(hist+[str(note)[:220]])[-20:]
        a=max(-100,min(100,(row['affinity'] if row else 0)+affinity))
        t=max(-100,min(100,(row['trust'] if row else 0)+trust))
        h=max(0,min(100,(row['hostility'] if row else 0)+hostility))
        status='hostile' if h>=45 else 'trusted' if t>=45 else 'friend' if a>=45 else 'wary' if h>=15 or t<0 else 'stranger'
        con.execute('''INSERT INTO npc_relationships VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(player_id,npc_name)
          DO UPDATE SET affinity=excluded.affinity,trust=excluded.trust,hostility=excluded.hostility,status=excluded.status,history_json=excluded.history_json,updated_at=excluded.updated_at''',
          (player_id,npc_name,a,t,h,status,json.dumps(hist,ensure_ascii=False),now))
    return {'npc_name':npc_name,'affinity':a,'trust':t,'hostility':h,'status':status,'history':hist}

def get_relationship(player_id,npc_name):
    _ensure_milestone4()
    with _connect() as con:
        row=con.execute('SELECT * FROM npc_relationships WHERE player_id=? AND npc_name=?',(player_id,npc_name)).fetchone()
    if not row:return {'npc_name':npc_name,'affinity':0,'trust':0,'hostility':0,'status':'stranger','history':[]}
    import json
    d=dict(row);d['history']=json.loads(d.pop('history_json'));return d

def list_relationships(player_id):
    _ensure_milestone4()
    with _connect() as con: rows=con.execute('SELECT npc_name FROM npc_relationships WHERE player_id=?',(player_id,)).fetchall()
    return [get_relationship(player_id,r['npc_name']) for r in rows]

_ensure_milestone4()

def delete_expedition(player_id):
    _ensure_milestone4()
    with _connect() as con:
        con.execute('DELETE FROM player_saves WHERE player_id=?',(player_id,))


def clear_long_memories(player_id):
    with _connect() as con:
        con.execute("DELETE FROM player_memories WHERE player_id=?",(player_id,))

def load_save_by_session(session_id):
    """Find a saved game by its session id (used after a server restart)."""
    import json
    _ensure_milestone4()
    with _connect() as con:
        row=con.execute('SELECT player_id,state_json FROM player_saves WHERE session_id=?',(session_id,)).fetchone()
    if not row:return None
    try:return row['player_id'],json.loads(row['state_json'])
    except Exception:return None
