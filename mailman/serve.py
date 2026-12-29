"""小管家叫得動的只有這四件事，其他一律不理。回答裡永遠不會有密碼。"""
from __future__ import annotations
import base64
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
                v, it = b.new(int(d.get("last", 0)), int(d.get("validity", 0)))
                say(validity=v)
                for m in it:
                    say(mail={"uid": m.uid, "raw": base64.b64encode(m.raw).decode(), "size": m.size, "cut": m.cut, "seen": m.seen, "flagged": m.flagged})
                say(end=True)
            elif do == "trash":
                b = box(d["user"])
                say(end=True, done=b.to_trash([(int(u), str(m)) for u, m in d["items"]][:500], int(d["validity"])))
            elif do == "back":
                b = box(d["user"])
                say(end=True, done=b.back([str(m) for m in d["mids"]][:500]))
            else:
                say(end=True, error="收信員不會做這件事")
        except (BoxError, ValueError) as e:
            say(end=True, error=str(e))
        except Exception as e:
            say(end=True, error=f"收信時出了問題（{type(e).__name__}）")
        finally:
            if b:
                b.close()
