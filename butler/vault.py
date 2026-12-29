"""資料庫的鑰匙，和把舊的未加密資料庫轉成加密。
鑰匙是隨機產生的 32 個位元組，交給 Windows（DPAPI）保管：只有同一個 Windows 帳號登入後才解得開，
所以硬碟被拆走、資料夾被複製走，都看不到內容。"""
from __future__ import annotations
import datetime as dt
import os
import secrets
import sqlite3
from pathlib import Path

PLAIN = b"SQLite format 3\x00"
_SALT = b"LocalButler/1"


class CannotOpen(Exception):
    pass


def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("n", wintypes.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]

    def blob(b):
        buf = ctypes.create_string_buffer(b, len(b))
        return Blob(len(b), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf
    i, _a = blob(data)
    e, _b = blob(_SALT)
    o = Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(i), None, ctypes.byref(e), None, None, 1, ctypes.byref(o)):
        raise CannotOpen("Windows 解不開鑰匙。可能換了電腦、換了 Windows 帳號，或重設過密碼")
    try:
        return ctypes.string_at(o.p, o.n)
    finally:
        ctypes.windll.kernel32.LocalFree(o.p)


def _seal(k):
    return _dpapi(k, True) if os.name == "nt" else k


def _unseal(b):
    k = _dpapi(b, False) if os.name == "nt" else b
    if len(k) != 32:
        raise CannotOpen("鑰匙檔壞掉了")
    return k


def _write(path: Path, data: bytes):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def is_plain(p: Path) -> bool:
    try:
        with open(p, "rb") as f:
            return f.read(16) == PLAIN
    except OSError:
        return False


def _wipe(p: Path):
    """把舊的未加密內容整個塗掉，留下一個空檔。"""
    with open(p, "r+b") as f:
        n = f.seek(0, 2)
        f.seek(0)
        for _ in range(0, n, 1 << 20):
            f.write(b"\0" * min(1 << 20, n - f.tell()))
        f.flush()
        os.fsync(f.fileno())
        f.truncate(0)


def _count(con):
    names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY 1")]
    return {n: con.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in names}


def unlock(home) -> tuple[Path, bytes]:
    """回傳（資料庫位置, 鑰匙）。需要時建立鑰匙、把舊資料庫轉成加密。打不開就丟 CannotOpen，絕不自作主張蓋掉。"""
    home = Path(home)
    home.mkdir(parents=True, exist_ok=True)
    db, new, old, kf = home / "butler.db", home / "butler.new.db", home / "butler.plain.db", home / "butler.key"
    if not db.exists() and is_plain(old):
        os.rename(old, db)                       # 上次轉到一半：退回原狀重來
    if not kf.exists():
        if db.exists() and db.stat().st_size and not is_plain(db):
            raise CannotOpen("找不到這個資料庫的鑰匙")
        _write(kf, _seal(secrets.token_bytes(32)))
    key = _unseal(kf.read_bytes())
    if db.exists() and is_plain(db):
        import sqlcipher3.dbapi2 as sc
        if new.exists():
            _wipe(new)
        src = sqlite3.connect(db)                # 先把還沒寫進去的紀錄收回主檔
        src.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        src.execute("PRAGMA journal_mode=DELETE")
        before = _count(src)
        src.close()
        c = sc.connect(str(db))
        c.execute("ATTACH DATABASE ? AS enc KEY ?", (str(new), f"x'{key.hex()}'"))
        c.execute("SELECT sqlcipher_export('enc')")
        c.commit()
        c.execute("DETACH DATABASE enc")
        c.close()
        chk = connect(new, key)
        after = _count(chk)
        good = after == before and chk.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        chk.close()
        if not good:
            raise CannotOpen("舊資料轉換後核對不符，先保留原樣")
        os.rename(db, old)
        os.rename(new, db)
    if db.exists() and old.exists() and old.stat().st_size and not is_plain(db):
        connect(db, key).close()                 # 確定新的打得開，才塗掉舊的
        _wipe(old)
        if old.stat().st_size == 0:
            try:
                os.rename(old, home / "butler.empty")
            except OSError:
                pass
    return db, key


def connect(path, key=None):
    if key is None:
        return sqlite3.connect(str(path), timeout=30)
    import sqlcipher3.dbapi2 as sc
    c = sc.connect(str(path), timeout=30)
    c.execute(f"PRAGMA key = \"x'{key.hex()}'\"")
    try:
        c.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
    except sc.DatabaseError as e:
        c.close()
        raise CannotOpen("鑰匙不對，或資料庫壞掉了") from e
    return c


def set_aside(home) -> str:
    """打不開時，把舊的整組改名收好（不刪），重新開始。"""
    tag = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    for n in ("butler.db", "butler.key", "butler.db-wal", "butler.db-shm"):
        p = Path(home) / n
        if p.exists():
            os.rename(p, Path(home) / f"打不開-{tag}-{n}")
    return tag
