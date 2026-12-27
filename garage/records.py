"""Private, per-workspace pulse recordings. No credentials or configuration in the index."""
import hashlib
import json
import sqlite3
import uuid
import zlib
from datetime import datetime, timezone
from pathlib import Path

folder = Path(__file__).resolve().parents[1]/'data'/'garage'
folder.mkdir(parents=True,exist_ok=True, mode=0o700)
db = folder/'runs.sqlite'
if not db.exists():
    db.touch(mode=0o600)


def connect():
    return sqlite3.connect(db)


with connect() as con:
    con.executescript("""
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS runs (
        id TEXT PRIMARY KEY, workspace TEXT, started TEXT, prompt TEXT,
        fingerprint TEXT, status TEXT, detailed INTEGER, snapshot BLOB, code INTEGER
    );
    CREATE TABLE IF NOT EXISTS events (
        run TEXT, seq INTEGER, kind TEXT, value BLOB, PRIMARY KEY(run,seq)
    );
    CREATE TABLE IF NOT EXISTS components (
        id TEXT PRIMARY KEY, design BLOB NOT NULL
    );
    CREATE TABLE IF NOT EXISTS clones (
        root TEXT PRIMARY KEY, origin TEXT, interpreter TEXT, params TEXT
    );
    """)


def fingerprint(root, files):
    digest = hashlib.sha256()
    for path in sorted(files):
        if path.endswith('.py') or Path(path).name.lower() in ('skill.md','skills.md'):
            digest.update(path.encode()+b'\0'+hashlib.sha256((root/path).read_bytes()).digest())
    return digest.hexdigest()


def pack(value):
    return zlib.compress(json.dumps(value).encode(),1)


def unpack(blob):
    return json.loads(zlib.decompress(blob))


def components(request):
    """Explicitly saved design snapshots, shared by the local garage."""
    with connect() as con:
        if 'save' in request:
            item = request['save']
            if not (isinstance(item.get('part'), dict) and item['part'].get('name')
                    and isinstance(item.get('parts'), dict) and isinstance(item.get('links'), list)
                    and isinstance(item.get('tables'), list)):
                raise ValueError('Expected a component design.')
            con.execute('INSERT INTO components VALUES (?,?)', (uuid.uuid4().hex, pack(item)))
        elif 'remove' in request:
            con.execute('DELETE FROM components WHERE id=?', (request['remove'],))
        return {'items': [dict(id=key, design=unpack(data)) for key, data in
                          con.execute('SELECT id,design FROM components ORDER BY rowid DESC')]}


def begin(graph, data):
    run = uuid.uuid4().hex
    snapshot = {k:v for k,v in graph.items() if k!='dependencies'}
    snapshot['nodes'] = {k:n for k,n in graph['nodes'].items() if not n.get('library')}
    snapshot['edges'] = [e for e in graph['edges'] if e['a'] in snapshot['nodes']]
    snapshot['files'] = [p for p in graph['files'] if not p.startswith('@habitus/')]
    with connect() as con:
        con.execute("INSERT INTO runs VALUES(?,?,?,?,?,'running',?,?,NULL)",
                    (run, graph['root'],datetime.now(timezone.utc).isoformat(),data['message'],
                     graph['fingerprint'],bool(data.get('values')),pack(snapshot)))
    return run


def runs(root):
    with connect() as con:
        con.row_factory = sqlite3.Row
        return [dict(row) for row in con.execute(
            'SELECT id,started,prompt,fingerprint,status,detailed,code FROM runs WHERE workspace=? ORDER BY started DESC',
            (str(root),))]


def read(root, run, after=-1):
    with connect() as con:
        row = con.execute('SELECT snapshot,status,prompt FROM runs WHERE workspace=? AND id=?',(str(root),run)).fetchone()
        if not row:
            raise ValueError('Recording unavailable for this workspace.')
        events = [[kind,unpack(blob)] for kind,blob in con.execute(
            'SELECT kind,value FROM events WHERE run=? AND seq>? ORDER BY seq',(run,after))]
        return dict(events=events,graph=unpack(row[0]) if after<0 else None,status=row[1],prompt=row[2])


def discard(root, run):
    with connect() as con:
        if con.execute('DELETE FROM runs WHERE workspace=? AND id=?',(str(root),run)).rowcount:
            con.execute('DELETE FROM events WHERE run=?',(run,))


def status(run, value, code=None):
    with connect() as con:
        con.execute("UPDATE runs SET status=?,code=? WHERE id=? AND status IN ('paused','running')",(value,code,run))


def record(run, stream):
    with connect() as con:
        con.execute('PRAGMA synchronous=NORMAL')
        for seq,event in enumerate(stream):
            kind,value=event
            con.execute('INSERT INTO events VALUES (?,?,?,?)',(run,seq,kind,pack(value)))
            if kind=='exit':
                state='completed' if value==0 else 'stopped' if value<0 else 'failed'
                con.execute('UPDATE runs SET status=?,code=? WHERE id=?',(state,value,run))
            con.commit()
            yield event
