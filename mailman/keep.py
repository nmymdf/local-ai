"""信箱帳號和應用程式密碼。密碼交給 Windows（DPAPI）加密，只有同一個 Windows 帳號解得開；只有收信員會讀這個檔案。"""
from __future__ import annotations
import base64
import json
import os
import re
from pathlib import Path
from .box import HOSTS

_SALT = b"LocalButlerMail/1"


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
        raise OSError("Windows 解不開信箱密碼，請重新連接信箱")
    try:
        return ctypes.string_at(o.p, o.n)
    finally:
        ctypes.windll.kernel32.LocalFree(o.p)


def _seal(s: str) -> str:
    b = s.encode()
    return base64.b64encode(_dpapi(b, True) if os.name == "nt" else b[::-1]).decode()      # 別的系統只用來跑測試


def _open(s: str) -> str:
    b = base64.b64decode(s)
    return (_dpapi(b, False) if os.name == "nt" else b[::-1]).decode()


class Broken(ValueError):
    pass


class Keep:
    def __init__(self, home):
        self.f = Path(home) / "mailman.json"

    def _load(self) -> dict:
        try:
            return json.loads(self.f.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except ValueError as e:                         # 讀不到不等於沒有，不可以當成「都中斷了」，不然存好的信會被拿掉
            raise Broken("收信員的設定檔壞了，請到「信箱設定」重新連接信箱") from e
        except OSError as e:
            raise ValueError("收信員的設定檔暫時讀不到，請等一下再試") from e

    def _save(self, d):
        self.f.parent.mkdir(parents=True, exist_ok=True)
        t = self.f.with_suffix(".new")
        t.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(t, self.f)

    def names(self) -> list[dict]:
        """給小管家看的：只有哪一家和信箱地址，沒有密碼。"""
        return [{"kind": v["kind"], "user": k} for k, v in self._load().items()]

    @staticmethod
    def check(kind, user, password):
        """格式不對就不收。回傳（主機, 整理過的密碼）。"""
        user, password = user.strip().lower(), re.sub(r"\s", "", password)      # Google 顯示時中間有空格，要拿掉
        if kind not in HOSTS:
            raise ValueError("還不支援這個信箱")
        if not re.fullmatch(r"[^@\s\"\\]+@[^@\s\"\\]+\.[^@\s\"\\]+", user):
            raise ValueError("信箱地址的格式不對")
        if not re.fullmatch(r"[A-Za-z]{16}", password):
            raise ValueError("應用程式密碼是 16 個英文字母。這看起來不是，請不要輸入平常登入的密碼")
        return HOSTS[kind], password

    def put(self, kind, user, password):
        user, password = user.strip().lower(), self.check(kind, user, password)[1]
        try:
            d = self._load()
        except Broken:                                  # 壞掉的留著備查，從頭存一份新的
            os.replace(self.f, self.f.with_suffix(".bad"))
            d = {}
        self._save({**d, user: {"kind": kind, "seal": _seal(password)}})

    def drop(self, user):
        self._save({k: v for k, v in self._load().items() if k != user})

    def get(self, user):
        v = self._load().get(user)
        if not v:
            raise ValueError("還沒有連接這個信箱")
        try:
            return HOSTS[v["kind"]], _open(v["seal"])
        except (OSError, ValueError) as e:
            raise ValueError("Windows 解不開這個信箱的密碼（換過電腦或重灌會這樣），請到「信箱設定」重新連接") from e
