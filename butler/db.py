"""檔案資料庫（SQLite，正式使用時整個加密，見 vault.py）。存檔案的「目錄卡」，和文件內容的文字（為了能搜內容，見 inside.py）；號碼一律先遮掉。"""
from __future__ import annotations
import sqlite3
import threading
from pathlib import Path
from . import vault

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
CREATE TABLE IF NOT EXISTS unread(root TEXT NOT NULL, path TEXT NOT NULL, why TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS roots(path TEXT PRIMARY KEY, can_move INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS plans(id INTEGER PRIMARY KEY, title TEXT, created TEXT, status TEXT);
CREATE TABLE IF NOT EXISTS moves(id INTEGER PRIMARY KEY, plan INTEGER NOT NULL, src TEXT NOT NULL,
  dst TEXT NOT NULL, size INTEGER NOT NULL, mtime REAL NOT NULL, reason TEXT, chosen INTEGER NOT NULL DEFAULT 1,
  status TEXT NOT NULL DEFAULT 'planned', note TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS i_mplan ON moves(plan);
CREATE TABLE IF NOT EXISTS made_dirs(plan INTEGER, path TEXT);
CREATE TABLE IF NOT EXISTS memory(id INTEGER PRIMARY KEY, text TEXT, created TEXT, key TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS signals(key TEXT PRIMARY KEY, n INTEGER NOT NULL, days TEXT NOT NULL, answer TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, day TEXT, time TEXT, title TEXT, note TEXT, done INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS convs(id INTEGER PRIMARY KEY, title TEXT, created TEXT, updated TEXT, practice TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS practice(id INTEGER PRIMARY KEY, said TEXT, better TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS chat(id INTEGER PRIMARY KEY, role TEXT, text TEXT, created TEXT, conv INTEGER, cards TEXT);
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
"""


class DB:
    def __init__(self, path, key=None):
        self.path, self.key = str(path), key
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        from . import bills, book, inside, post
        self.con.executescript(SCHEMA + inside.SCHEMA + post.SCHEMA + book.SCHEMA + bills.SCHEMA)
        self._upgrade()

    def _upgrade(self):
        """舊版的資料庫補上新欄位；以前的聊天收成一個對話。"""
        for table, col, kind in (("chat", "conv", "INTEGER"), ("chat", "cards", "TEXT"), ("memory", "key", "TEXT NOT NULL DEFAULT ''"), ("convs", "practice", "TEXT NOT NULL DEFAULT ''"), ("docs", "seen", "INTEGER NOT NULL DEFAULT 0"),
                                 *(("events", c, "TEXT NOT NULL DEFAULT ''") for c in ("remind", "every", "said", "later", "made", "until")),
                                 ("mails", "answered", "INTEGER NOT NULL DEFAULT 0"), ("boxes", "more", "INTEGER NOT NULL DEFAULT 0")):
            if col not in [r["name"] for r in self.q(f"PRAGMA table_info({table})")]:
                self.run(f"ALTER TABLE {table} ADD COLUMN {col} {kind}")
        self.run("CREATE INDEX IF NOT EXISTS i_conv ON chat(conv)")
        r = self.one("SELECT MIN(created) a, MAX(created) b FROM chat WHERE conv IS NULL")
        if r["a"]:
            c = self.run("INSERT INTO convs(title,created,updated) VALUES('以前的對話',?,?)", (r["a"], r["b"])).lastrowid
            self.run("UPDATE chat SET conv=? WHERE conv IS NULL", (c,))

    @property
    def con(self) -> sqlite3.Connection:
        c = getattr(self._local, "c", None)
        if c is None:
            c = vault.connect(self.path, self.key)
            if self.key is None:
                c.row_factory = sqlite3.Row
            else:
                import sqlcipher3.dbapi2 as sc
                c.row_factory = sc.Row
            c.execute("PRAGMA temp_store=MEMORY")       # 暫存也不寫到硬碟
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
