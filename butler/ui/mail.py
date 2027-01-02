"""信件頁。信由收信員（另一支程式）拿來；這裡只看本機的資料庫。丟信一定要勾選、按按鈕、再確認。"""
from __future__ import annotations
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget
from .. import letters, post, scan
from . import theme

TABS = {"要處理": ("要處理",), "帳單和期限": ("帳單和期限",), "可疑": ("可疑",), "廣告": ("廣告",), "其他": ("通知", "看不準")}
STEP = 60
LOST = "找不到收信員（LocalMailman.exe）。請把整個資料夾一起解壓縮，兩支程式要放在一起。"


def mailman_cmd(what, home) -> list[str]:
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).with_name("LocalMailman.exe")), what, str(home)]
    return [sys.executable, str(Path(__file__).parents[2] / "mailman_main.py"), what, str(home)]


class Row(QFrame):
    """一封信。點一下打開來看，再點一下收起來。"""
    opened = Signal(object)

    def __init__(self, r, picked, on_pick, many):
        super().__init__()
        from .app import lab
        self.r, self.body = r, None
        self.setObjectName("mail")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(14, 12, 14, 12)
        self.v.setSpacing(8)
        h = QHBoxLayout()
        h.setSpacing(14)
        self.box = QCheckBox()
        self.box.setFixedWidth(28)
        self.box.setChecked(picked)
        self.box.setAccessibleName("勾選這封信")
        self.box.toggled.connect(lambda on: on_pick(r["id"], on))
        h.addWidget(self.box, 0, Qt.AlignTop)
        t = QVBoxLayout()
        t.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(12)
        who = lab(f"{r['name'] or r['addr'] or '沒有寄件人'}　{r['subject'] or '（沒有主旨）'}", "strong", True)
        top.addWidget(who, 1)
        top.addWidget(lab((r["user"].split("@")[1].split(".")[0].capitalize() + "　" if many else "") + r["day"][5:10].replace("-", "/"), "sub"), 0, Qt.AlignTop)
        t.addLayout(top)
        t.addWidget(lab("；".join(post.why(r)), "bad" if post.group(r) == "可疑" else "sub", True))
        h.addLayout(t, 1)
        self.v.addLayout(h)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()) and not (self.body and self.body.geometry().contains(e.position().toPoint())):
            self.opened.emit(self)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.opened.emit(self)
        elif e.key() == Qt.Key_Space:
            self.box.toggle()
        else:
            super().keyPressEvent(e)


class MailPage(QWidget):
    def __init__(self, main):
        super().__init__()
        from .app import btn, lab, quiet_bar, scroller
        self.m, self.db, self.tab, self.limit, self.picked, self.going, self.setup = main, main.db, "要處理", STEP, set(), None, None
        self.man, self.stop, self.moving = None, False, False
        self.setObjectName("page")
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 22, 14, 22)        # 右邊 14 留給捲軸
        v.setSpacing(14)
        h = QHBoxLayout()
        h.setContentsMargins(0, 0, 14, 0)
        h.setSpacing(12)
        h.addWidget(lab("信件", "title"))
        self.when = lab("", "sub")
        h.addWidget(self.when, 1)
        self.b_link = btn("連接信箱", self.link)
        self.b_get = btn("收信", self.get, True)
        h.addWidget(self.b_link)
        h.addWidget(self.b_get)
        v.addLayout(h)
        self.tabs = QHBoxLayout()
        self.tabs.setSpacing(8)
        v.addLayout(self.tabs)
        a, self.list = scroller()
        self.list.setContentsMargins(0, 2, 0, 2)
        self.list.setSpacing(8)
        quiet_bar(a)
        self.area = a
        v.addWidget(a, 1)
        g = QHBoxLayout()
        g.setContentsMargins(0, 0, 14, 0)
        g.setSpacing(12)
        self.b_all, self.b_del, self.b_back = btn("全部勾選", self.all), btn("丟到垃圾桶", self.trash, True), btn("搬回信箱", self.back, True)
        self.msg = lab("", "sub", True)
        for b in (self.b_all, self.b_del, self.b_back):
            g.addWidget(b)
        g.addWidget(self.msg, 1)
        v.addLayout(g)

    # ---------- 顯示
    def rows(self, tab):
        if tab == "垃圾桶":
            return post.thrown(self.db)
        return [r for r in self.all_in if post.group(r) in TABS[tab]]

    def load(self, keep=False):
        from .app import Card, btn, empty, lab
        boxes = self.db.q("SELECT * FROM boxes ORDER BY user")
        self.all_in = post.listing(self.db)
        n = {t: len(self.rows(t)) for t in (*TABS, "垃圾桶")}
        if not n["垃圾桶"] and self.tab == "垃圾桶":
            self.tab = "要處理"
        last = max((b["checked"] for b in boxes), default="")
        today = dt.date.today().isoformat()
        self.when.setText("" if not last else f"{'今天' if last[:10] == today else last[5:10].replace('-', '/')} {last[11:16]} 收過信")
        self.b_link.setText("信箱設定" if boxes else "連接信箱")
        self.b_get.setVisible(bool(boxes))
        empty(self.tabs)
        for t, k in n.items():
            if t == "垃圾桶" and not k:
                continue
            b = QPushButton(f"{t} {k:,}")
            b.setObjectName("tab")
            b.setCheckable(True)
            b.setChecked(t == self.tab)
            b.clicked.connect(lambda _=0, t=t: self.show_tab(t))
            self.tabs.addWidget(b)
        self.tabs.addStretch(1)
        at = self.area.verticalScrollBar().value()
        empty(self.list)
        rows = self.rows(self.tab)
        self.picked &= {r["id"] for r in rows}
        many = len(boxes) > 1
        for r in rows[:self.limit]:
            w = Row(r, r["id"] in self.picked, self.pick, many)
            w.opened.connect(self.toggle)
            self.list.addWidget(w)
        if len(rows) > self.limit:
            self.list.addWidget(btn(f"再看 {min(STEP, len(rows) - self.limit)} 封（還有 {len(rows) - self.limit:,} 封）", self.more), 0, Qt.AlignLeft)
        if not boxes:
            c = Card("還沒有連接信箱")
            c.v.addWidget(lab("目前可以接 Gmail 和 Yahoo。信由另一支小程式「收信員」去拿，它只連你的信箱；小管家自己不上網，也看不到信箱密碼。\n拿來的信會加密存在這台電腦，AI 只在這裡看，不會傳出去。", wrap=True))
            c.buttons(btn("連接信箱", self.link, True))
            self.list.addWidget(c)
        elif not rows:
            self.list.addWidget(lab("這一類目前沒有信。", "sub"))
        self.list.addStretch(1)
        for b in (self.b_all, self.b_del):
            b.setVisible(bool(rows) and self.tab != "垃圾桶")
        self.b_all.setVisible(bool(rows))
        self.b_back.setVisible(self.tab == "垃圾桶")
        if keep:
            QTimer.singleShot(0, lambda: self.area.verticalScrollBar().setValue(at))       # 等排好版再回到原來的位置

    def show_tab(self, t):
        self.tab, self.limit = t, STEP
        self.picked.clear()
        self.msg.setText("")
        self.load()

    def more(self):
        self.limit += STEP
        self.load(True)

    def pick(self, i, on):
        (self.picked.add if on else self.picked.discard)(i)
        self.msg.setText(f"勾了 {len(self.picked)} 封" if self.picked else "")

    def shown(self):
        return [w for i in range(self.list.count()) if isinstance(w := self.list.itemAt(i).widget(), Row)]

    def all(self):
        ws = self.shown()
        on = not all(w.box.isChecked() for w in ws)
        for w in ws:
            w.box.setChecked(on)

    # ---------- 打開一封
    def toggle(self, w):
        from .app import btn, lab
        if w.body:
            w.body.hide()
            w.body.setParent(None)
            w.body.deleteLater()
            w.body = None
            return
        r, bad = post.one(self.db, w.r["id"]), post.group(w.r) == "可疑"
        w.body = b = QWidget()
        b.setCursor(Qt.ArrowCursor)
        v = QVBoxLayout(b)
        v.setContentsMargins(42, 4, 0, 4)           # 和主旨對齊
        v.setSpacing(10)
        if bad:
            v.addWidget(lab("這封信很可疑：不要點連結、不要打開附件、不要回信，也不要提供任何號碼。", "bad", True))
        v.addWidget(lab(f"{r['addr']}　寄到 {r['user']}　{r['day'][:16]}", "sub", True))
        t = lab((r["text"] or "（這封信沒有文字）")[:8000] + ("\n……（後面還有，請到信箱看全文）" if len(r["text"] or "") > 8000 or r["cut"] else ""), wrap=True)
        t.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(t)
        if files := json.loads(r["files"] or "[]"):
            v.addWidget(lab("附件：" + "、".join(files[:12]) + "（附件留在信箱裡，沒有下載）", "sub", True))
        out = lab("", wrap=True)
        out.setObjectName("draft")
        out.setTextInteractionFlags(Qt.TextSelectableByMouse)
        out.hide()
        h = QHBoxLayout()
        h.setSpacing(10)
        if r["state"] == "in":
            if r["due"]:
                h.addWidget(btn(f"把 {r['due']} 記到行事曆", lambda: self.note(r, out)))
            if self.m.engine:
                h.addWidget(btn("幫我看重點", lambda: self.think(r, "sum", out)))
                if not bad:
                    h.addWidget(btn("草擬回信", lambda: self.think(r, "reply", out)))
        h.addStretch(1)
        v.addLayout(h)
        v.addWidget(out)
        if r["state"] == "in":
            g = QHBoxLayout()
            g.setSpacing(8)
            g.addWidget(lab("分錯了？改成", "sub"))
            for k in letters.GROUPS[:-1]:
                if k != post.group(r):
                    x = btn(k, lambda k=k: self.regroup(r, k))
                    x.setObjectName("quiet")
                    g.addWidget(x)
            g.addStretch(1)
            v.addLayout(g)
        w.v.addWidget(b)

    def regroup(self, r, k):
        post.regroup(self.db, [r["id"]], k)
        self.load(True)
        self.msg.setText(f"改到「{k}」了。" + ("" if not r["addr"] or k == "可疑" else f"以後 {r['addr']} 寄來的都當成認識的人。" if k == "要處理" else f"以後 {r['addr']} 寄來的也會分在這裡" + ("，帳單除外。" if k == "廣告" else "。")))

    def note(self, r, out):
        t = f"{(r['name'] or r['addr'])[:20]}：{r['subject'][:40]}"
        if self.db.one("SELECT 1 FROM events WHERE day=? AND title=?", (r["due"], t)):
            out.setText("這個期限之前已經記過了。")
        else:
            self.db.run("INSERT INTO events(day,time,title,note) VALUES(?,'',?,'從信件記的')", (r["due"], t))
            out.setText(f"記好了：{r['due']}　{t}")
        out.show()

    def think(self, r, what, out):
        from ..letters_ai import work
        if self.m.busy or self.going:
            out.setText("我還在忙上一件事，等一下再按一次。")
            out.show()
            return
        out.setText("我看一下這封信…")
        out.show()
        engine, name, sign = self.m.engine, self.m.agent.name, self.m.agent.sign
        self.going = "think"
        def end(t):
            self.going = None
            try:
                out.setText(t)
            except RuntimeError:              # 他已經把這封信收起來了
                pass
        self.m.job(lambda j: work(engine, r, what, name, lambda: j.halt, sign=sign), end, fail=lambda m: end("沒有成功：" + m))

    # ---------- 收信、丟信
    def halt(self):
        """停止收信。就算信箱沒有回應，也會馬上停。"""
        self.stop = True
        if self.man:
            self.man.halt()

    def _man(self):
        try:
            return post.Mailman(mailman_cmd("--serve", self.m.data_dir), flags=0x08000000 if os.name == "nt" else 0)
        except OSError as e:
            raise post.MailError(LOST) from e

    def _busy(self, on, text=""):
        self.going = "mail" if on else None
        self.b_get.setText("停止" if on else "收信")
        for b in (self.b_link, self.b_del, self.b_back):
            b.setEnabled(not on)
        self.msg.setText(text)

    def link(self):
        """打開收信員自己的視窗。密碼是輸入給它的，不經過小管家。"""
        if self.setup and self.setup.poll() is None:
            self.msg.setText("「連接信箱」的視窗已經打開了。")
            return
        if self.going:
            self.msg.setText("我還在忙上一件事，等一下再按一次。")
            return
        try:
            self.setup = subprocess.Popen(mailman_cmd("--setup", self.m.data_dir))
        except OSError:
            self.msg.setText(LOST)
            return
        self.msg.setText("連接信箱的視窗打開了，設定好就關掉它，我會自動收信。")
        self.going = "setup"
        def wait(j):
            while self.setup.poll() is None and not j.halt:
                j.msleep(200)
            return not j.halt
        def done(ok):
            self.going = None
            if ok:                                        # 小管家要關了就不要再去收信
                self.get()
        self.m.job(wait, done)

    def get(self):
        if self.going == "mail":
            self.halt()
            return
        if self.going:
            return
        self.stop = False
        self._busy(True, "收信員正在連你的信箱…")

        def work(j):
            man = self.man = self._man()
            try:
                names = man.ask(do="names")["names"]
                post.sync(self.db, names)
                got, bad = 0, []
                for b in names:
                    u, base = b["user"], got
                    try:
                        while True:                       # 積了很多封就一批一批拿，拿完為止
                            n = post.fetch(self.db, man, u, lambda n: j.progress.emit((u, got - base + n)), stop=lambda: self.stop or j.halt)
                            got += n
                            if not n or not self.db.one("SELECT more FROM boxes WHERE user=?", (u,))["more"]:
                                break
                    except post.MailError as e:
                        if man.halted:
                            bad.append(str(e))
                            break
                        bad.append(f"{u}：{e}")
                return len(names), got, bad
            finally:
                self.man = None
                man.close()

        def ok(x):
            self._busy(False, "還沒有連接信箱。" if not x[0] else "　".join([*([f"收到 {x[1]:,} 封新信。"] if x[1] else [] if x[2] else ["沒有新的信。"]), *x[2]]))
            self.load()
        self.m.job(work, ok, lambda x: self.msg.setText(f"{x[0]}：收到 {x[1]:,} 封…"), lambda t: (self._busy(False, t), self.load()))

    def trash(self):
        ids = sorted(self.picked)
        if not ids:
            self.msg.setText("請先勾選要丟的信。")
            return
        if self.going:
            return
        names = "\n".join("・" + (r["name"] or r["addr"])[:16] + "　" + (r["subject"] or "")[:24] for r in self.rows(self.tab) if r["id"] in self.picked)
        lines = names.split("\n")
        care = sum(post.group(r) in ("要處理", "帳單和期限") for r in self.rows(self.tab) if r["id"] in self.picked)
        q = f"要把這 {len(ids)} 封丟到信箱的垃圾桶嗎？\n\n" + "\n".join(lines[:8]) + (f"\n……還有 {len(lines) - 8} 封" if len(lines) > 8 else "") + (f"\n\n注意：裡面有 {care} 封是要處理的信或帳單。" if care else "") + "\n\n丟了還可以從「垃圾桶」搬回來。"
        if QMessageBox.question(self, "丟到垃圾桶", theme.plain(q), QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self._move(ids, lambda man: post.to_trash(self.db, man, ids, post.approve(ids)), "丟了 {done} 封。", "正在丟到垃圾桶…")

    def back(self):
        ids = sorted(self.picked)
        if not ids:
            self.msg.setText("請先勾選要搬回來的信。")
            return
        if not self.going:
            self._move(ids, lambda man: post.back(self.db, man, ids), "搬回 {done} 封，按「收信」就會再出現。", "正在搬回信箱…")

    def _move(self, ids, fn, good, doing):
        self._busy(True, doing)
        self.b_get.setEnabled(False)
        self.moving = True

        def work(j):
            man = self._man()
            try:
                return fn(man)
            finally:
                man.close()

        def end(t):
            self.moving = False
            self.b_get.setEnabled(True)
            self._busy(False, t)
            self.picked.clear()
            self.load()
            self.msg.setText(t)
        self.m.job(work, lambda r: end(good.format(**r) + (f"有 {r['left']} 封核對不到，為了安全沒有動，請到信箱網站處理。" if r["left"] else "")), fail=lambda t: end(t))
