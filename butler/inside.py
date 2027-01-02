"""搜文件的內容。把看得懂的文件讀一遍、遮好號碼、切成小段，存在加密的資料庫裡，之後用關鍵字馬上找得到。
中文沒有空格，所以用「兩個字一組」來找，兩個字的詞（保險、合約）也找得到。只讀檔案，不改檔案。"""
from __future__ import annotations
import json
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
import queue
from pathlib import Path
from . import words as wordbook
from .scan import Stopped

KINDS = (".txt", ".md", ".csv", ".pdf", ".docx", ".xlsx", ".xlsm", ".doc", ".xls", ".ppt", ".pps", ".pptx", ".eml", ".mbox")
BIG = 60 << 20
HUGE = 20 << 30              # 整個信箱匯出的檔案常常好幾 GB，一封一封讀
# 一般的照片不看（太多、太慢），只看名字或資料夾像是「紙張」的
PAPER = "收據 發票 掃描 證件 證書 證明 名片 帳單 保單 保固 契約 合約 租約 診斷 處方 藥袋 病歷 報告 成績 執照 駕照 護照 存摺 權狀 公文 通知 說明書 菜單 scan receipt invoice".split()
LOOK_PAGES, LOOK_TIME = 10, 15 * 60       # 每份最多看幾頁；一次最多花多久，剩下的下次掃描接著看
MOST = 60000                 # 每份最多看前面這麼多字
PIECE = 420

SCHEMA = """
CREATE TABLE IF NOT EXISTS docs(file INTEGER PRIMARY KEY, size INTEGER, mtime REAL, why TEXT NOT NULL DEFAULT '', cut INTEGER NOT NULL DEFAULT 0, seen INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS pieces(id INTEGER PRIMARY KEY, file INTEGER NOT NULL, seq INTEGER NOT NULL, text TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS i_piece ON pieces(file);
CREATE VIRTUAL TABLE IF NOT EXISTS grams USING fts5(g, content='', contentless_delete=1);
CREATE TRIGGER IF NOT EXISTS piece_gone AFTER DELETE ON pieces BEGIN DELETE FROM grams WHERE rowid=old.id; END;
CREATE TRIGGER IF NOT EXISTS doc_gone AFTER DELETE ON docs BEGIN DELETE FROM pieces WHERE file=old.file; END;
CREATE TRIGGER IF NOT EXISTS file_gone AFTER DELETE ON files BEGIN DELETE FROM docs WHERE file=old.id; END;
"""


def norm(t) -> str:
    return unicodedata.normalize("NFKC", t or "").lower()


def grams(t) -> list[str]:
    out = []
    for m in re.finditer(r"[a-z0-9]+|[\u3400-\u9fff\u3040-\u30ff]+", norm(t)):
        w = m[0]
        out += [w] if w[0] < "\u3000" or len(w) == 1 else [w[i:i + 2] for i in range(len(w) - 1)]
    return out


def cut(t) -> list[str]:
    """盡量在換行或句號的地方切。"""
    out, buf = [], ""
    for s in re.findall(r"[^\n。！？]*[\n。！？]?", re.sub(r"[ \t\u3000]+", " ", t)):
        while len(s) > PIECE:
            out, buf, s = [*out, buf + s[:PIECE - len(buf)]], "", s[PIECE - len(buf):]
        if len(buf) + len(s) > PIECE:
            out.append(buf)
            buf = ""
        buf += s
    return [x.strip() for x in [*out, buf] if len(x.strip()) > 1]


# ---------------------------------------------------------------- 讀檔的小行程
def worker(inp, out):
    """只做一件事：收到路徑，回傳文字。跑在另一個行程，檔案有問題時壞的是它。"""
    from . import netguard, reader, stay
    netguard.install()
    stay.quiet()
    for line in inp:
        d = json.loads(line)
        try:
            r = reader.read(d["path"], d["limit"])
        except BaseException as e:
            r = {"ok": False, "why": f"讀不了（{type(e).__name__}）"}
        out.write(json.dumps(r).encode() + b"\n")
        out.flush()


class Reader:
    what = "--read"

    def __init__(self, wait=40):
        self.wait, self.p = wait, None

    def _start(self):
        cmd = [sys.executable, self.what] if getattr(sys, "frozen", False) else [sys.executable, str(Path(__file__).parent.parent / "main.py"), self.what]
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=0x08004000 if os.name == "nt" else 0)
        self.q = queue.Queue()

        def pump(f, q):
            for line in f:
                q.put(line)
            q.put(None)
        threading.Thread(target=pump, args=(self.p.stdout, self.q), daemon=True).start()

    def read(self, path, limit=MOST) -> dict:
        from . import reader
        if path.lower().endswith(".mbox"):
            return self.send({"path": path, "limit": reader.BOX_TEXT}, reader.BOX_TIME + 60)
        return self.send({"path": path, "limit": limit})

    def send(self, d, wait=None) -> dict:
        if self.p is None:
            self._start()
        try:
            self.p.stdin.write(json.dumps(d).encode() + b"\n")
            self.p.stdin.flush()
            line = self.q.get(timeout=wait or self.wait)
        except queue.Empty:
            self.close()
            return {"ok": False, "why": "讀太久，先跳過"}
        except OSError:
            line = None
        if line is None:
            self.close()
            return {"ok": False, "why": "這個檔案有問題，先跳過"}
        return json.loads(line)

    def close(self):
        if self.p:
            self.p.kill()
            self.p.wait()
            self.p.stdin.close()
            self.p = None


# ---------------------------------------------------------------- 建立
def _mails(text):
    """信箱檔：每一封分開切，每一段都帶著是誰寄的、哪一天，不會把兩封信混在一起。"""
    for one in text.split("\f"):
        head, _, body = one.partition("\n")
        yield from (f"{head[:160]}\n{t}" for t in cut(body) or [""])


def _keep(con, fid, text):
    for k, t in enumerate(_mails(text) if "\f" in text or text.startswith("寄件人：") and "　主旨：" in text[:300] else cut(text)):
        x = con.execute("INSERT INTO pieces(file,seq,text) VALUES(?,?,?)", (fid, k, t)).lastrowid
        con.execute("INSERT INTO grams(rowid,g) VALUES(?,?)", (x, " ".join(grams(t))))


def _paper() -> str:
    from .eyes import IMG
    return "(f.ext IN (" + ",".join(f"'{x}'" for x in sorted(IMG)) + ") AND f.size>4000 AND (" + " OR ".join(f"substr(f.path,length(f.root)+1) LIKE '%{w}%'" for w in PAPER) + "))"


def look(db, progress=lambda i, n: None, stop=lambda: False, eyes=None, limit=LOOK_TIME) -> dict:
    """掃描的 PDF、收據和證件的照片：看上面的字，之後也搜得到。比較慢，所以有時間上限，沒看完的下次接著看。"""
    from . import eyes as E
    con, t0 = db.con, time.monotonic()
    todo = con.execute(f"SELECT f.id,f.path,f.size,f.mtime FROM files f LEFT JOIN docs d ON d.file=f.id WHERE f.locked='' AND f.size BETWEEN 1 AND {BIG} AND ((d.seen=0 AND d.why LIKE '%掃描圖片%') OR (d.file IS NULL AND {_paper()})) ORDER BY f.important='', f.mtime DESC").fetchall()
    own, done = eyes or E.Eyes(), 0
    try:
        for i, f in enumerate(todo):
            if stop():
                raise Stopped()
            if time.monotonic() - t0 > limit:
                return {"read": done, "left": len(todo) - i}
            progress(i, len(todo))
            if not os.path.isfile(f["path"]):
                continue
            got = E.read(f["path"], stop, eyes=own, most=LOOK_PAGES)
            if stop():
                raise Stopped()                       # 看到一半停下來的不算，下次重看
            con.execute("DELETE FROM docs WHERE file=?", (f["id"],))
            con.execute("INSERT INTO docs(file,size,mtime,why,cut,seen) VALUES(?,?,?,?,?,1)", (f["id"], f["size"], f["mtime"], "" if got["ok"] else got["why"], int(got.get("cut", False))))
            if got["ok"]:
                _keep(con, f["id"], got["text"][:MOST])
                done += 1
            con.commit()
    finally:
        con.commit()
        if eyes is None:
            own.close()
    progress(len(todo), len(todo))
    return {"read": done, "left": 0}


def build(db, progress=lambda i, n: None, stop=lambda: False, read=None) -> dict:
    """只看新的和改過的。中途停下來也沒關係，下次接著做。"""
    con = db.con
    marks = ",".join("?" * len(KINDS))
    size = f"f.size BETWEEN 1 AND CASE f.ext WHEN '.mbox' THEN {HUGE} ELSE {BIG} END"
    ok = f"f.locked='' AND {size} AND f.ext IN ({marks})"
    keep = f"f.locked='' AND {size} AND (f.ext IN ({marks}) OR {_paper()})"
    # 改過的、鎖起來的、不該看的，舊內容先拿掉
    con.execute(f"DELETE FROM docs WHERE file NOT IN (SELECT f.id FROM files f JOIN docs d ON d.file=f.id WHERE {keep} AND d.size=f.size AND ABS(d.mtime-f.mtime)<0.001)", KINDS)
    con.commit()
    todo = con.execute(f"SELECT f.id,f.path,f.size,f.mtime FROM files f WHERE {ok} AND f.id NOT IN (SELECT file FROM docs) ORDER BY f.important='', f.mtime DESC", KINDS).fetchall()
    r = read or Reader()
    done = bad = 0
    try:
        for i, f in enumerate(todo):
            if stop():
                raise Stopped()
            progress(i, len(todo))
            try:
                st = os.stat(f["path"])
                if st.st_size != f["size"]:
                    continue                      # 掃描後又改過，下次掃描再看
            except OSError:
                continue
            got = r.read(f["path"])
            con.execute("INSERT INTO docs(file,size,mtime,why,cut) VALUES(?,?,?,?,?)", (f["id"], f["size"], f["mtime"], "" if got["ok"] else got["why"], int(got.get("cut", False))))
            if got["ok"]:
                _keep(con, f["id"], got["text"])
                done += 1
            else:
                bad += 1
            con.commit()
    finally:
        con.commit()
        if read is None:
            r.close()
    progress(len(todo), len(todo))
    return {"read": done, "skipped": bad}


# ---------------------------------------------------------------- 找
def _phrase(w):
    g = grams(w)
    if not g:
        return ""
    if len(g) == 1 and len(g[0]) == 1 and g[0] > "\u3000":
        return f'"{g[0]}" * OR "{g[0]}"'
    return '"' + " ".join(g) + '"' + (" *" if len(g) == 1 and g[0] < "\u3000" and len(g[0]) > 2 else "")


def _around(text, ws, size=240):
    low = norm(text)
    if len(low) != len(text):              # 正規化後長度變了就不對位置，直接給整段
        return text[:size * 2]
    at = [low.find(norm(w)) for w in ws]
    at = [a for a in at if a >= 0]
    s = max(0, min(at, default=0) - 60)
    return ("…" if s else "") + text[s:s + size].strip() + ("…" if s + size < len(text) else "")


def _part(f, p) -> str:
    if f["ext"] != ".mbox":
        return _around(p["text"], p["say"])
    head, _, body = p["text"].partition("\n")                 # 信一定要連同是誰寄的、哪一天一起給
    return f"{head}\n{_around(body, p['say'])}"


def find(db, ws, top=6) -> list[dict]:
    """回傳最相關的幾份文件：{file, hit（符合的字）, parts:[片段]}。符合的字越多越前面。"""
    ws = [w for w in dict.fromkeys(str(w).strip() for w in ws) if grams(w)][:6]
    score: dict[int, dict] = {}
    for w in ws:
        for k, s in enumerate([w, *wordbook.related(w)[:12]]):
            q = _phrase(s)
            if not q:
                continue
            for r in db.q("SELECT p.id,p.file,p.text,bm25(grams) b FROM grams JOIN pieces p ON p.id=grams.rowid WHERE grams MATCH ? ORDER BY b LIMIT 400", (q,)):
                d = score.setdefault(r["file"], {"file": r["file"], "hit": {}, "parts": {}})
                v = (1.0 if k == 0 else 0.5) + min(0.4, -r["b"] / 50)
                d["hit"][w] = max(d["hit"].get(w, 0), v)
                p = d["parts"].setdefault(r["id"], {"text": r["text"], "ws": {}, "say": []})
                p["ws"][w] = max(p["ws"].get(w, 0), v)
                p["say"].append(s)
    # 同一段裡同時出現好幾個字，比分散在各處更可能是要找的
    for d in score.values():
        d["best"] = sorted(d["parts"].values(), key=lambda p: -sum(p["ws"].values()))
        d["score"] = sum(d["hit"].values()) + sum(d["best"][0]["ws"].values())
    out, seen = [], {}
    for d in sorted(score.values(), key=lambda d: (-d["score"], -d["file"])):
        f = db.one("SELECT * FROM files WHERE id=? AND locked=''", (d["file"],))
        if not f:
            continue
        key = d["best"][0]["text"]
        if key in seen:
            seen[key]["same"] += 1
            continue
        if len(out) >= top:
            break
        seen[key] = x = {"row": f, "same": 0, "hit": [w for w in ws if w in d["hit"]], "seen": bool((db.one("SELECT seen FROM docs WHERE file=?", (d["file"],)) or {"seen": 0})["seen"]), "parts": [_part(f, p) for p in d["best"][:4 if f["ext"] == ".mbox" else 2]]}
        out.append(x)
    return out


_COMMON = set("什麼 怎麼 多少 哪裡 哪個 哪一 哪份 幾點 幾號 幾天 時候 為什 請問 可以 應該 我的 你的 他的 我們 你們 他們 一下 一個 現在 今天 明天 昨天 後天 最近 明年 今年 去年 上次 下次 這個 那個 還有 沒有 是不 不是 "
              "有沒 要不 知道 告訴 幫我 我找 找找 看看 覺得 喜歡 需要 如果 因為 所以 但是 然後 已經 或是 還是 就是 不要 不會 不能 電腦 檔案 文件 資料 裡面 寫到 提到 記得 問題 意思 建議 出現 花了 名字 事情 東西 感覺 時間 地方 一些 有點 很多".split())


_WHOLE = re.compile(r"會議|會員|會計|會館|會長|聚會|開會|年會|協會|社會|工會|委員會|管委會|同學會|音樂會|要保人?|摘要|有效|所有權|有線|是非|在職|在學")


def _junk(x) -> bool:
    """「我會」「有沒有」這種拿去搜尋沒有意義；但「會議」「要保人」是真的詞。"""
    return any(c in _WHOLE.sub("", x) for c in "的了嗎呢吧啊是我你他她在有要會也都就")


def mentioned(db, question, count=None, total=None) -> list[str]:
    """問題裡有哪些詞，文件裡真的寫過？只回傳使用者自己說的詞，不帶出文件內容。用來提醒 AI 先去翻文件。"""
    if total is None:
        total = (db.one("SELECT COUNT(*) n FROM docs") or {"n": 0})["n"]
    if not total:
        return []
    def in_docs(w):
        q = _phrase(w)
        return db.one("SELECT COUNT(*) n FROM (SELECT DISTINCT p.file FROM grams JOIN pieces p ON p.id=grams.rowid WHERE grams MATCH ? LIMIT 2000)", (q,))["n"] if q else 0
    stems = []
    def in_names(w):                                  # 「有人邀我去演講」：檔名叫「演講邀請」，裡面寫的卻是「講座」
        if not stems:
            stems.extend(norm(os.path.splitext(r["name"])[0]) for r in db.q("SELECT f.name FROM files f JOIN docs d ON d.file=f.id WHERE d.why='' AND f.locked='' ORDER BY f.mtime DESC LIMIT 50000"))
            stems.append("")
        return sum(w in s for s in stems) if len(w) > 1 else 0
    if count is None:
        count = lambda w: in_docs(w) or in_names(w)
    out = []
    for m in re.finditer(r"[a-z0-9][a-z0-9\-]+|[\u3400-\u9fff]{2,}", norm(question)):
        w, i = m[0], 0
        if w[0] < "\u3000":
            if re.search(r"\d", w) or len(w) > 3:
                n = count(w)
                if 0 < n <= max(5, total // 20):
                    out.append(w)
            continue
        while i < len(w) - 1:
            for k in range(min(6, len(w) - i), 1, -1):          # 從長的詞開始試
                x = w[i:i + k]
                if _junk(x) or any(x[j:j + 2] in _COMMON for j in range(len(x) - 1)):
                    continue
                n = count(x)
                if k == 2 and not n:
                    n = sum(count(r) for r in wordbook.related(x))
                if 0 < n <= (max(20, total // 5) if k > 2 else max(3, total // 50)):
                    out.append(x)
                    i += k - 1
                    break
            i += 1
    if re.search(r"我(的|家|們家)?的?車(?!票|禍|站|位|費)|車(子)?(幾年|多老|哪年|的?年份)", question) and "行照" not in out and count("行照"):       # 「我的車幾年了」：單一個「車」字不會拿去找
        out.insert(0, "行照")
    return list(dict.fromkeys(out))[:4]


def ready(db) -> bool:
    return db.one("SELECT 1 FROM docs LIMIT 1") is not None
