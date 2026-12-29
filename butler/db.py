"""檔案資料庫（SQLite）。只存檔案的「目錄卡」，不存檔案內容裡的號碼。"""
from __future__ import annotations
import sqlite3
import threading
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS files(
  id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE, root TEXT NOT NULL, folder TEXT NOT NULL,
  name TEXT NOT NULL, ext TEXT NOT NULL, size INTEGER NOT NULL, mtime REAL NOT NULL,
  kind TEXT NOT NULL, important TEXT NOT NULL DEFAULT '', locked TEXT NOT NULL DEFAULT '',
  taken TEXT, date_source TEXT, lat REAL, lon REAL,
  quick TEXT, full TEXT, hardlink TEXT, scan INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS i_size ON files(size);
CREATE INDEX IF NOT EXISTS i_kind ON files(kind);
CREATE INDEX IF NOT EXISTS i_taken ON files(taken);
CREATE INDEX IF NOT EXISTS i_folder ON files(folder);
CREATE INDEX IF NOT EXISTS i_full ON files(full);
CREATE TABLE IF NOT EXISTS scans(id INTEGER PRIMARY KEY, root TEXT, started TEXT, finished TEXT,
  files INTEGER, bytes INTEGER, errors INTEGER, locked_dirs INTEGER);
CREATE TABLE IF NOT EXISTS roots(path TEXT PRIMARY KEY, can_move INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS plans(id INTEGER PRIMARY KEY, title TEXT, created TEXT, status TEXT);
CREATE TABLE IF NOT EXISTS moves(id INTEGER PRIMARY KEY, plan INTEGER NOT NULL, src TEXT NOT NULL,
  dst TEXT NOT NULL, size INTEGER NOT NULL, mtime REAL NOT NULL, reason TEXT, chosen INTEGER NOT NULL DEFAULT 1,
  status TEXT NOT NULL DEFAULT 'planned', note TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS i_mplan ON moves(plan);
CREATE TABLE IF NOT EXISTS made_dirs(plan INTEGER, path TEXT);
CREATE TABLE IF NOT EXISTS memory(id INTEGER PRIMARY KEY, text TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, day TEXT, time TEXT, title TEXT, note TEXT, done INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS chat(id INTEGER PRIMARY KEY, role TEXT, text TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
"""


class DB:
    def __init__(self, path):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self.con.executescript(SCHEMA)

    @property
    def con(self) -> sqlite3.Connection:
        c = getattr(self._local, "c", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=30)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            # 搬移紀錄一定要真的寫進硬碟，停電才救得回來
            c.execute("PRAGMA synchronous=FULL")
            c.execute("PRAGMA secure_delete=ON")
            self._local.c = c
        return c

    def q(self, sql, a=()):
        return self.con.execute(sql, a).fetchall()

    def one(self, sql, a=()):
        return self.con.execute(sql, a).fetchone()

    def run(self, sql, a=()):
        cur = self.con.execute(sql, a)
        self.con.commit()
        return cur

    def get(self, k, default=""):
        r = self.one("SELECT v FROM settings WHERE k=?", (k,))
        return r["v"] if r else default

    def set(self, k, v):
        self.run("INSERT INTO settings VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))

    def close(self):
        c = getattr(self._local, "c", None)
        if c:
            c.close()
            self._local.c = None


def like(s: str) -> str:
    return "%" + s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
