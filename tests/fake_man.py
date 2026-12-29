"""把真的收信員程式碼接上假信箱，用管線連起來。"""
import imaplib, os, threading
from butler import post
from mailman import box as B, serve


def plain(s): return lambda host: imaplib.IMAP4("127.0.0.1", s.port, timeout=10)


def man(srv, home):
    class Proc:
        def __init__(self, *a, **kw):
            r1, w1 = os.pipe(); r2, w2 = os.pipe(); self.stdin, self.stdout = os.fdopen(w1, "wb"), os.fdopen(r2, "rb"); i, o = os.fdopen(r1, "rb"), os.fdopen(w2, "wb")
            def run():
                try: serve.serve(i, o, home, lambda h, u, p: B.Box(h, u, p, plain(srv)))
                except OSError: pass
                finally:
                    try: o.close()
                    except OSError: pass
            self.t = threading.Thread(target=run, daemon=True); self.t.start()
        def wait(self, n=None): self.t.join(n)
        def kill(self): self.stdout.close()
        def poll(self): return None
    return post.Mailman([], Proc)
