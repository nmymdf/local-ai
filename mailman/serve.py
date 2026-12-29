"""小管家叫得動的只有這四件事，其他一律不理。回答裡永遠不會有密碼。"""
from __future__ import annotations
import base64
import imaplib
import json
from . import onlyhost
from .box import Box, BoxError
from .keep import Keep


def serve(inp, out, home, open_box=Box):
    keep = Keep(home)

    def say(**d):
        out.write(json.dumps(d, ensure_ascii=True).encode() + b"\n")
        out.flush()

    def box(user):
        host, pw = keep.get(user)
        onlyhost.allow(host)
        return open_box(host, user, pw)
    for line in inp:
        b = None
        try:
            d = json.loads(line)
            do = d.get("do")
            if do == "names":
                say(end=True, names=keep.names())
            elif do == "new":
                b = box(d["user"])
                v, it, more = b.new(int(d.get("last", 0)), int(d.get("validity", 0)))
                say(validity=v)
                for m in it:
                    say(mail={"uid": m.uid, "raw": base64.b64encode(m.raw).decode(), "size": m.size, "cut": m.cut, "seen": m.seen, "flagged": m.flagged})
                f = int(d.get("first", 0))
                here, answered = b.now(f) if f and v == int(d.get("validity", 0)) else (None, [])
                say(end=True, more=more, here=here, answered=answered)
            elif do == "trash":
                b = box(d["user"])
                for u, _ in b.to_trash([(int(u), str(m)) for u, m in d["items"]][:500], int(d["validity"])):
                    say(done=u)
                say(end=True)
            elif do == "back":
                b = box(d["user"])
                for _, mid in b.back([str(m) for m in d["mids"]][:500]):
                    say(done=mid)
                say(end=True)
            else:
                say(end=True, error="收信員不會做這件事")
        except (BoxError, ValueError) as e:
            say(end=True, error=str(e))
        except (OSError, imaplib.IMAP4.error):
            say(end=True, error="信箱中途斷線了，已經做好的都有留著，請再按一次")
        except Exception as e:
            say(end=True, error=f"收信時出了問題（{type(e).__name__}）")
        finally:
            if b:
                b.close()
