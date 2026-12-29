"""練英文：情境、開場白、糾正和複習。開場白是固定寫好的，不靠模型現編，才不會一開口就怪怪的。"""
from __future__ import annotations
import datetime as dt
import re

SCENES = {
    "coffee": ("餐廳點餐", "a friendly waiter at a small restaurant", "Good evening! Welcome in. Would you like to start with something to drink?",
               ["Could I see the menu, please?", "I'd like a glass of water.", "What do you recommend?"]),
    "airport": ("機場報到", "an airline check-in agent", "Hello! May I see your passport, please? Where are you flying to today?",
                ["I'm flying to Tokyo.", "I'd like a window seat, please.", "I have one bag to check in."]),
    "hotel": ("飯店入住", "a hotel front desk clerk", "Good afternoon, and welcome! Do you have a reservation with us?",
              ["Yes, it's under the name Kuo.", "What time is breakfast?", "Could I have a quiet room?"]),
    "shop": ("買東西", "a helpful shop assistant", "Hi there! Are you looking for anything special today?",
             ["I'm just looking, thanks.", "Do you have this in a larger size?", "How much is it?"]),
    "doctor": ("看醫生", "a kind doctor in a clinic", "Hello, please have a seat. What seems to be the problem today?",
               ["I have a sore throat.", "It started two days ago.", "How often should I take this?"]),
    "way": ("問路", "a friendly local on the street", "Hi! You look a little lost. Can I help you find something?",
            ["How do I get to the station?", "Is it far from here?", "Can I walk there?"]),
    "chat": ("隨便聊", "a friendly pen pal who is curious about daily life", "Hi! It's nice to talk with you. What did you do today?",
             ["I took a walk this morning.", "I like listening to music.", "How about you?"]),
}

GUIDE = ("(English practice. You are {role}. The user is a Taiwanese adult practicing spoken English. "
         "Reply in simple, natural spoken English: one or two short sentences, then one easy question. No lists, no Chinese. "
         "If the user's English has a clear mistake, still answer first, then add one last line that starts with \"Better:\" and gives the full corrected sentence. "
         "If it is already fine, do not add that line. If the user writes in Chinese or says they do not understand, "
         "explain briefly in Traditional Chinese, then give the English sentence to try.)")

_BETTER = re.compile(r"(?im)^\W*better\W{0,3}[:：]\s*(.+?)\s*$")
_plain = lambda s: re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def guide(key, db=None) -> str:
    if key == "review":
        rows = db.q("SELECT better FROM practice ORDER BY id DESC LIMIT 5") if db else []
        return GUIDE.format(role="a patient English tutor helping the user review these sentences one at a time: " + " / ".join(r["better"] for r in rows))
    return GUIDE.format(role=SCENES[key][1])


def opening(key, db) -> str:
    if key == "review":
        r = db.one("SELECT said FROM practice ORDER BY id DESC")
        return f"Let's review. Last time you said: {r['said']} How would you say it better now?" if r else "You have nothing to review yet. Let's just chat! How was your day?"
    return SCENES[key][2]


def title(key) -> str:
    return "練英文：" + ("複習" if key == "review" else SCENES[key][0])


def tidy(db, said, text) -> str:
    """整理糾正那一行：其實沒改什麼就拿掉；真的有改就記下來（只存本機），以後可以複習。"""
    m = _BETTER.search(text)
    if not m:
        return text
    better = m[1].strip().strip('"“”')
    a, b = set(_plain(said).split()), set(_plain(better).split())
    rest = (text[:m.start()].rstrip() + "\n" + text[m.end():].lstrip()).strip()
    # 一模一樣、或根本是另一句話（字幾乎都不同），都不是糾正
    if _plain(better) == _plain(said) or not a or len(a & b) < max(1, len(a) * 0.34) or not re.search(r"[A-Za-z]", said):
        return rest
    if not db.one("SELECT 1 FROM practice WHERE said=? AND better=?", (said, better)):
        db.run("INSERT INTO practice(said,better,created) VALUES(?,?,?)", (said[:300], better[:300], dt.datetime.now().isoformat(" ", "seconds")))
    return (rest + "\n" if rest else "") + "Better: " + better
