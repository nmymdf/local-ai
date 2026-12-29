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

GUIDE = ("You are {role}. The user is a Taiwanese adult practicing spoken English with you. Stay in this role. "
         "Reply in simple, natural spoken English: one or two short sentences, then one easy question that fits the scene. "
         "No lists, no Chinese, no emoji. If the user's English has mistakes, just understand what they mean and answer it; do not mention the mistake, someone else will. "
         "Never invent facts about the user. Do not ask again for something the user already told you.")

HELP = "\n\n（對方現在用中文問你。先不要演角色：用台灣繁體中文一兩句說明，再給一句完整、自然的英文讓他試著說。不要多說別的。）"

FIX = ("You check spoken English from a Taiwanese learner. The text comes from speech recognition, so ignore punctuation, capital letters and spelling of names. "
       "If the sentence is natural and correct, or it is a normal short reply, answer exactly: OK\n"
       "Otherwise answer with only the corrected sentence. Keep the same meaning and stay as close to the user's words as you can. Never answer the sentence and never explain.")
SHOTS = [("I very like this place.", "I really like this place."), ("No sugar, please.", "OK"), ("Yesterday I go to the market.", "I went to the market yesterday."),
         ("Where is the bathroom?", "OK"), ("How many money is this?", "How much is this?"), ("Tomorrow afternoon.", "OK"), ("She have three dog.", "She has three dogs.")]


_BETTER = re.compile(r"(?im)^\W*better\W{0,3}[:：]\s*(.+?)\s*$")
_plain = lambda s: re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def correct(engine, said, stop=lambda: False) -> str:
    """另外問一次「這句對不對」，不跟角色對話混在一起，才不會把自己的回答當成糾正。沒錯就回空字串。"""
    if not re.search(r"[A-Za-z]", said) or re.search(r"[\u4e00-\u9fff]", said):
        return ""
    msgs = [{"role": "system", "content": FIX}]
    for a, b in SHOTS:
        msgs += [{"role": "user", "content": a}, {"role": "assistant", "content": b}]
    t = engine.chat([*msgs, {"role": "user", "content": said}], None, lambda t: None, stop, max_tokens=80)["text"].strip()
    t = t.splitlines()[0].strip().strip('"“”') if t and not stop() else ""
    if re.match(r"OK\b", t, re.I) or re.search(r"[\u4e00-\u9fff]", t) or len(t.split()) > len(said.split()) * 2 + 4:
        return ""
    return t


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


def no_better(text) -> str:
    return re.sub(r"\n{2,}", "\n", _BETTER.sub("", text)).strip()


def tidy(db, said, text) -> str:
    """整理糾正那一行：其實沒改什麼就拿掉；真的有改就記下來（只存本機），以後可以複習。"""
    m = _BETTER.search(text)
    if not m:
        return text
    better = m[1].strip().strip('"“”')
    a, b = set(_plain(said).split()), set(_plain(better).split())
    rest = (text[:m.start()].rstrip() + "\n" + text[m.end():].lstrip()).strip()
    # 一模一樣、或根本是另一句話（字幾乎都不同），都不是糾正
    if _plain(better) == _plain(said) or not a or len(a & b) < max(1, len(a) * 0.25) or not re.search(r"[A-Za-z]", said):
        return rest
    if not db.one("SELECT 1 FROM practice WHERE said=? AND better=?", (said, better)):
        db.run("INSERT INTO practice(said,better,created) VALUES(?,?,?)", (said[:300], better[:300], dt.datetime.now().isoformat(" ", "seconds")))
    return (rest + "\n" if rest else "") + "Better: " + better
