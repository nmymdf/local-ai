"""和信箱說話。只有四件事：登入、看新信（不會變成已讀）、搬到垃圾桶、從垃圾桶搬回來。"""
from __future__ import annotations
import datetime as dt
import imaplib
import re
import ssl
from dataclasses import dataclass

HOSTS = {"Gmail": "imap.gmail.com", "Yahoo": "imap.mail.yahoo.com"}
BIG = 4 << 20            # 超過這個大小只拿信頭和前面一段，附件留在信箱
_MON = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


class BoxError(Exception):
    pass


@dataclass
class Mail:
    uid: int
    raw: bytes
    size: int
    cut: bool
    seen: bool
    flagged: bool


def _ssl(host):
    c = ssl.create_default_context()
    c.minimum_version = ssl.TLSVersion.TLSv1_2
    return imaplib.IMAP4_SSL(host, 993, ssl_context=c, timeout=60)


class Box:
    def __init__(self, host, user, password, open_=_ssl):
        try:
            self.m = open_(host)
        except (OSError, imaplib.IMAP4.error) as e:
            raise BoxError("連不上信箱。請看看網路有沒有通，或等一下再試") from e
        try:
            self.m.login(user, password)
        except imaplib.IMAP4.abort as e:
            self.close()
            raise BoxError("連不上信箱。請看看網路有沒有通，或等一下再試") from e
        except imaplib.IMAP4.error as e:
            self.close()
            raise BoxError("登入沒有成功。請確認信箱地址，而且用的是「應用程式密碼」，不是平常登入的密碼") from e
        except OSError as e:
            self.close()
            raise BoxError("連不上信箱。請看看網路有沒有通，或等一下再試") from e
        self.caps = set(self._ok(self.m.capability())[0].decode().upper().split())

    @staticmethod
    def _ok(r):
        if r[0] != "OK":
            raise BoxError("信箱沒有接受這個動作")
        return r[1]

    def close(self):
        try:
            self.m.logout()
        except Exception:
            pass

    def _open(self, folder, write=False) -> int:
        self._ok(self.m.select(folder, readonly=not write))
        return int((self.m.response("UIDVALIDITY")[1] or [b"0"])[0] or 0)

    # ---------- 收
    def new(self, last=0, validity=0, days=30, most=300, stop=lambda: False):
        """回傳（信箱編號版本, 一封一封的信, 這次沒拿完還剩幾封）。第一次只拿最近 days 天、最多 most 封最新的。"""
        v = self._open("INBOX")
        first = not last or v != validity
        if first:
            last, d = 0, dt.date.today() - dt.timedelta(days=days)
            q = f"SINCE {d.day:02d}-{_MON[d.month - 1]}-{d.year}"
        else:
            q = f"UID {last + 1}:*"
        ids = sorted(x for x in map(int, (self._ok(self.m.uid("SEARCH", None, q))[0] or b"").split()) if x > last)
        return v, self._each(ids[-most:] if first else ids[:most], stop), 0 if first else max(0, len(ids) - most)       # 之後每次從舊的開始，剩下的下次再拿，不會漏

    def now(self, first) -> tuple[list, list]:
        """收件匣裡從 first 號開始，現在還在的信、已經回覆過的信。你在手機或網頁上刪掉、回過的，這裡才會跟著變。"""
        def ids(q):
            return [x for x in map(int, (self._ok(self.m.uid("SEARCH", None, q))[0] or b"").split()) if x >= first]
        return ids(f"UID {first}:*"), ids(f"UID {first}:* ANSWERED")

    def _each(self, ids, stop):
        for u in ids:
            if stop():
                return
            try:
                m = self._one(u)
            except BoxError:                       # 信箱交不出這一封：記下來往下走，不可以每次都卡在這裡
                m = Mail(u, b"", 0, False, False, False)
            if m:
                yield m

    def _one(self, u):
        head = self._ok(self.m.uid("FETCH", str(u), "(RFC822.SIZE FLAGS)"))
        line = b" ".join(x if isinstance(x, bytes) else x[0] for x in head if x)
        m = re.search(rb"RFC822\.SIZE (\d+)", line)
        if not m:
            return None                        # 剛好被他在別的地方刪掉了
        n = int(m[1])
        # 一律用 PEEK，看過也不會變成已讀
        if n > BIG:
            raw = self._body(u, "BODY.PEEK[HEADER]") + self._body(u, "BODY.PEEK[TEXT]<0.300000>")
        else:
            raw = self._body(u, "BODY.PEEK[]")
        return Mail(u, raw, n, n > BIG, b"\\Seen" in line, b"\\Flagged" in line)

    def _body(self, u, what) -> bytes:
        return next((x[1] for x in self._ok(self.m.uid("FETCH", str(u), f"({what})")) if isinstance(x, tuple)), b"")

    # ---------- 垃圾桶
    def trash_name(self) -> str:
        for x in self._ok(self.m.list()):
            m = re.match(rb'\((.*?)\) (?:"[^"]*"|NIL) (.+)$', x if isinstance(x, bytes) else b" ".join(x or ()))
            if m and rb"\trash" in m[1].lower():
                return m[2].decode("ascii")
        raise BoxError("找不到這個信箱的垃圾桶，所以不動任何信。如果是 Gmail，請到網頁版的「設定 → 標籤」，把「垃圾桶」的「在 IMAP 中顯示」打勾")

    def _message_id(self, u) -> str:
        h = self._body(u, "BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)]").decode("utf-8", "replace")
        return re.sub(r"\s+", "", h.partition(":")[2])

    def _move(self, src, dst, items, validity=None):
        """items：[(uid, message_id)]。每一封都先核對身分，對不上就不動。成功一封就交出那一封的 (uid, message_id)。"""
        if "MOVE" not in self.caps:
            raise BoxError("這個信箱不支援安全的搬移，所以不動任何信")
        v = self._open(src, write=True)
        if validity is not None and v != validity:
            raise BoxError("信箱的編號換過了，請先重新收信")
        for u, mid in items:
            if mid and self._message_id(u) == mid and self.m.uid("MOVE", str(u), dst)[0] == "OK":
                yield u, mid

    def to_trash(self, items, validity):
        return self._move("INBOX", self.trash_name(), items, validity)

    def back(self, mids):
        t = self.trash_name()
        self._open(t)
        found = []
        for mid in mids:
            if re.fullmatch(r"<[^<>\s\"\\]+>", mid):
                ids = (self._ok(self.m.uid("SEARCH", None, "HEADER", "Message-ID", f'"{mid}"'))[0] or b"").split()
                if ids:
                    found.append((int(ids[-1]), mid))
        return self._move(t, "INBOX", found)
