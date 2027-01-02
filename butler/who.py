"""怎麼叫他、信上怎麼署名，是兩件事：平常叫「大哥」（他 2027-01-02 說的），但幫他寫給別人的信，署名不可以寫「大哥」。"""
from __future__ import annotations
import re

CALL = "大哥"
BLANK = "〔你的名字〕"
_TITLE = re.compile(r"(?:老|小)?(?:大哥|大姊|大姐|哥|姊|姐|老闆|老大|老爺|主人|先生|小姐|太太|女士|朋友|阿公|阿嬤|爺爺|奶奶|爸爸?|媽媽?|叔叔|伯伯|阿伯|阿姨)")


def settle(db):
    """沒有稱呼就叫大哥。以前存的 Archie 聲音會念錯，改叫大哥，原本的名字留著寫信用。"""
    old = db.get("name")
    if old.strip().lower() == "archie":
        if not db.get("sign"):
            db.set("sign", old.strip())
        old = ""
    if not old:
        db.set("name", CALL)


def sign(db) -> str:
    """信尾署名用的名字；只知道稱呼、不知道名字就是空的。"""
    n = db.get("name")
    return db.get("sign") or ("" if not n or _TITLE.fullmatch(n) else n)


def asked_sign(t) -> str:
    """「以後寫信署名用陳大明」→ 陳大明。"""
    m = re.fullmatch(r"(?:小管家)?[，, ]*(?:以後|之後|請)*(?:我)?(?:寫信|信尾|信上|信)?(?:裡|的)?(?:時候)?[，, ]*(?:署名|落款|簽名)(?:都|就|要|請)*(?:用|寫|是|改成|改為)(?P<n>[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z ]{0,18}?)(?:就好|吧)?[。！! ]*", t.strip())
    return m["n"].strip() if m and not re.search(r"什麼|誰|哪|怎麼|嗎", m["n"]) else ""


def tail(t, name, real) -> str:
    """AI 把「大哥」簽在信尾：換成他的名字，不知道就留空給他填。"""
    if not name or name == real or not _TITLE.fullmatch(name):
        return t
    ls = t.rstrip().split("\n")
    for i in range(len(ls) - 1, max(0, len(ls) - 5), -1):
        if m := re.fullmatch(rf"([ 　]*){re.escape(name)}([ 　]*(?:敬上|上|筆|敬賀|祝賀|謹啟)?[ 　]*[。]?)", ls[i]):
            ls[i] = m[1] + (real or BLANK) + m[2]
            return "\n".join(ls)
    return t
