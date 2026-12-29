"""找出並遮住卡號、身分證號、護照號碼、帳號、密碼。號碼本身永遠不寫進資料庫、對話或記憶。"""
from __future__ import annotations
import re

_CARD = re.compile(r"(?<![\d.])(?:\d[ \-]?){12,18}\d(?![\d.])")
_TWID = re.compile(r"(?<![A-Za-z0-9])([A-Za-z])([1289A-Da-d])(\d{8})(?!\d)")
_CTX = r"[^\d\n]{0,12}?"
_PASSPORT = re.compile(r"(護照|passport)(" + _CTX + r")([A-Z]?\d{8,9})(?!\d)", re.I)
_ACCOUNT = re.compile(r"(帳號|帳戶|account)(" + _CTX + r")(\d[\d\-]{7,18}\d)", re.I)
_PASSWORD = re.compile(r"((?:密碼|password|passwd|pwd|pin\s*碼?)\s*(?:是|為|[:：=])\s*)(\S+)", re.I)
_CVV = re.compile(r"((?:cvv|cvc|安全碼|末三碼)\s*(?:是|為|[:：=])?\s*)(\d{3,4})(?!\d)", re.I)

_LETTER = dict(zip("ABCDEFGHJKLMNPQRSTUVXYWZIO", range(10, 36)))


def luhn(d: str) -> bool:
    t = 0
    for i, c in enumerate(reversed(d)):
        n = int(c)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        t += n
    return t % 10 == 0


def tw_id_ok(s: str) -> bool:
    s = s.upper()
    n = _LETTER.get(s[0])
    if n is None:
        return False
    second = s[1] if s[1].isdigit() else str(_LETTER[s[1]] % 10)
    digits = [n // 10, n % 10, int(second)] + [int(c) for c in s[2:]]
    return sum(a * b for a, b in zip(digits, (1, 9, 8, 7, 6, 5, 4, 3, 2, 1, 1))) % 10 == 0


def _is_card(raw: str) -> bool:
    d = re.sub(r"\D", "", raw)
    return 13 <= len(d) <= 19 and d[0] in "3456" and len(set(d)) > 1 and luhn(d)


def scrub(text: str) -> tuple[str, list[str]]:
    """回傳（遮住後的文字, 找到的種類）。"""
    if not text:
        return text or "", []
    kinds: list[str] = []

    def mark(kind):
        if kind not in kinds:
            kinds.append(kind)
        return f"〔{kind}已遮住〕"

    text = _CARD.sub(lambda m: mark("卡號") if _is_card(m.group()) else m.group(), text)
    text = _TWID.sub(lambda m: mark("身分證號") if tw_id_ok(m.group()) else m.group(), text)
    text = _PASSPORT.sub(lambda m: m.group(1) + m.group(2) + mark("護照號碼"), text)
    text = _ACCOUNT.sub(lambda m: m.group(1) + m.group(2) + mark("帳號"), text)
    text = _PASSWORD.sub(lambda m: m.group(1) + mark("密碼"), text)
    text = _CVV.sub(lambda m: m.group(1) + mark("安全碼"), text)
    return text, kinds


def scrub_deep(obj):
    """整包資料（字典、清單）一起遮。"""
    if isinstance(obj, str):
        return scrub(obj)[0]
    if isinstance(obj, dict):
        return {k: scrub_deep(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [scrub_deep(v) for v in obj]
    return obj
