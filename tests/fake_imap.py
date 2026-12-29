"""測試用的假信箱（IMAP）。只在本機，照真的信箱的規矩回答。"""
import re, socket, threading


class FakeBox:
    def __init__(self, user="a@gmail.com", password="app pass word", move=True, trash=True):
        self.user, self.password, self.move, self.trash = user, password, move, trash
        self.box = {"INBOX": {}, '"[Gmail]/&V4NXPmh2-"': {}, "Work": {}}; self.next, self.validity, self.log, self.seen = 1, 77, [], set(); self.answered, self.refuse, self.cut_after = set(), set(), None
        self.s = socket.create_server(("127.0.0.1", 0)); self.port = self.s.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def add(self, raw, box="INBOX"):
        self.box[box][self.next] = raw; self.next += 1; return self.next - 1

    def _serve(self):
        while True:
            try: c, _ = self.s.accept()
            except OSError: return
            threading.Thread(target=self._talk, args=(c,), daemon=True).start()

    def close(self):
        try: self.s.shutdown(socket.SHUT_RDWR)          # 光關掉，正在等的那個執行緒還會再接一次
        except OSError: pass
        self.s.close()

    def _talk(self, c):
        f = c.makefile("rwb"); cur, ro, login = None, True, False
        def say(b): f.write(b + b"\r\n"); f.flush()
        say(b"* OK ready")
        for line in f:
            t = line.decode("latin-1").rstrip("\r\n"); self.log.append(re.sub(r"(LOGIN \S+) .*", r"\1 ***", t)); tag, _, rest = t.partition(" "); up = rest.upper()
            if self.cut_after == 0 and up.startswith("UID MOVE"): break
            if up.startswith("CAPABILITY"): say(b"* CAPABILITY IMAP4REV1 UIDPLUS" + (b" MOVE" if self.move else b"")); say(f"{tag} OK done".encode())
            elif up.startswith("LOGIN"):
                login = rest.split(" ", 2)[1].strip('"') == self.user and rest.split(" ", 2)[2].strip('"') == self.password
                say(f"{tag} {'OK in' if login else 'NO [AUTHENTICATIONFAILED] Invalid credentials'}".encode())
            elif up.startswith("LOGOUT"): say(b"* BYE"); say(f"{tag} OK bye".encode()); break
            elif not login: say(f"{tag} NO login first".encode())
            elif up.startswith("LIST"):
                say(b'* LIST (\\HasNoChildren) "/" "INBOX"'); say(b'* LIST (\\HasNoChildren) "/" "Work"')
                if self.trash: say(b'* LIST (\\HasNoChildren \\Trash) "/" "[Gmail]/&V4NXPmh2-"')
                say(f"{tag} OK done".encode())
            elif up.startswith(("SELECT", "EXAMINE")):
                cur, ro = rest.split(" ", 1)[1], up.startswith("EXAMINE")
                if cur not in self.box: say(f"{tag} NO no such".encode()); continue
                say(f"* {len(self.box[cur])} EXISTS".encode()); say(f"* OK [UIDVALIDITY {self.validity}] ok".encode()); say(f"{tag} OK [READ-{'ONLY' if ro else 'WRITE'}] done".encode())
            elif up.startswith("UID SEARCH"):
                ids = sorted(self.box[cur]); m = re.search(r"UID (\d+):\*", rest)
                if m: ids = [i for i in ids if i >= int(m[1])] or ids[-1:]           # 真的信箱就是這樣：沒有新信會回最後一封
                if 'ANSWERED' in rest: ids = [i for i in ids if i in self.answered]
                m = re.search(r'Message-ID "(.+)"', rest)
                if m: ids = [i for i in ids if m[1].encode() in self.box[cur][i]]
                say(("* SEARCH " + " ".join(map(str, ids))).encode()); say(f"{tag} OK done".encode())
            elif up.startswith("UID FETCH"):
                u = int(rest.split()[2]); raw = self.box[cur].get(u)
                if u in self.refuse: say(f"{tag} NO [SERVERBUG] internal error".encode()); continue
                if raw is None: say(f"{tag} OK done".encode()); continue
                head, _, body = raw.partition(b"\r\n\r\n")
                if "RFC822.SIZE" in up: say(f"* 1 FETCH (UID {u} RFC822.SIZE {len(raw)} FLAGS ({'\\Seen' if u in self.seen else ''}))".encode())
                else:
                    if "PEEK" not in up: self.seen.add(u)
                    d = raw if "BODY.PEEK[]" in up else head + b"\r\n\r\n" if "[HEADER]" in up else body[:300000] if "[TEXT]" in up else b"Message-ID: " + (re.search(rb"(?im)^message-id:\s*(\S+)", head) or [0, b""])[1] + b"\r\n\r\n"
                    f.write(f"* 1 FETCH (UID {u} BODY[] {{{len(d)}}}\r\n".encode() + d + b")\r\n")
                say(f"{tag} OK done".encode())
            elif up.startswith("UID MOVE"):
                p = rest.split(" ", 3); u, dst = int(p[2]), p[3]
                if ro or dst not in self.box or u not in self.box[cur]: say(f"{tag} NO refused".encode()); continue
                self.box[dst][self.next] = self.box[cur].pop(u); self.next += 1; self.cut_after = self.cut_after and self.cut_after - 1; say(f"{tag} OK moved".encode())
            else: say(f"{tag} BAD what".encode())
        c.close()
