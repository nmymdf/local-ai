"""眼睛：讀照片、掃描件上的字。完全在自己的電腦上做（RapidOCR＋內建模型，Apache-2.0），不上網、不下載。
在獨立的小行程裡跑：它要用的零件比較大，也避免壞圖把小管家弄當掉。"""
from __future__ import annotations
import json
import logging
import os
import re
import sys
from .inside import Reader
from .sensitive import scrub

IMG = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff", ".heic", ".heif"}
PAGES = 30                                  # 一次最多看幾頁
CLEAR = 0.86                                # 平均把握低於這個，就要跟他說「拍得不清楚，可能有錯」


def lines(items) -> str:
    """把一塊一塊的字，照人看的順序排好：同一行的左到右放一起；直排的由右到左。items：[(四個角, 字)]"""
    b = []
    for box, t in items:
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        if t.strip():
            b.append((min(xs), min(ys), max(xs), max(ys), t.strip()))
    if not b:
        return ""
    tall = [x for x in b if len(x[4]) > 1 and x[3] - x[1] > (x[2] - x[0]) * 1.6]
    if len(tall) > len(b) / 2:
        return "\n".join(x[4] for x in sorted(b, key=lambda x: (-x[0], x[1])))
    rows = []
    for x in sorted(b, key=lambda x: (x[1] + x[3]) / 2):
        mid, h = (x[1] + x[3]) / 2, x[3] - x[1]
        if rows and abs(mid - rows[-1][0]) < 0.5 * min(h, rows[-1][1]):
            rows[-1][2].append(x)
        else:
            rows.append([mid, h, [x]])
    return "\n".join("　".join(x[4] for x in sorted(r[2])) for r in rows)


def _good(r):
    return sum(s * len(t) for t, s in zip(r.txts or (), r.scores or ()) if s > 0.6)


def _look(engine, im):
    """照片可能轉了 90 度或倒過來：把握不夠就四個方向都試，選認得最清楚的。"""
    import numpy as np
    im = im.convert("RGB")
    im.thumbnail((3200, 3200))
    best = engine(np.asarray(im)[:, :, ::-1])
    n = sum(map(len, best.txts or ()))
    sure = sum(s * len(t) for t, s in zip(best.txts or (), best.scores or ())) / n if n else 0
    if sure < 0.9 or n < 8:
        for a in (180, 90, 270):
            r = engine(np.asarray(im.rotate(a, expand=True))[:, :, ::-1])
            if _good(r) > _good(best) * 1.15:
                best = r
    t = [(b, x) for b, x, s in zip(best.boxes if best.boxes is not None else (), best.txts or (), best.scores or ()) if s > 0.45]
    n = sum(len(x) for x in best.txts or ())
    return lines([([[float(v) for v in p] for p in b], x) for b, x in t]), round(sum(s * len(x) for x, s in zip(best.txts or (), best.scores or ())) / n, 3) if n else 0


def worker(inp, out):
    """小行程這一頭：一行一個 {"path","page"}，回一行 {"ok","text","sure","n"}。"""
    from . import netguard, stay
    netguard.install()
    stay.quiet()
    logging.disable(logging.CRITICAL)
    sys.stdout = sys.stderr                      # 套件若印東西，不可以混進回答裡
    engine = None
    for line in inp:
        d = json.loads(line)
        try:
            if engine is None:
                import onnxruntime
                onnxruntime.disable_telemetry_events()         # 這個元件是微軟做的，內建使用統計，先關掉
                from rapidocr import RapidOCR
                engine = RapidOCR(params={"Global.log_level": "critical", "EngineConfig.onnxruntime.intra_op_num_threads": max(1, (os.cpu_count() or 2) // 2)})
            if d["path"].lower().endswith(".pdf"):
                import pypdfium2
                p = pypdfium2.PdfDocument(d["path"])
                n, pg = len(p), p[d["page"]]
                im = pg.render(scale=min(200 / 72, 3200 / max(pg.get_size()))).to_pil()
                p.close()
            else:
                from .desk import _pic
                n, im = 1, _pic(d["path"])
            t, sure = _look(engine, im)
            r = {"ok": True, "text": t, "sure": sure, "n": n}
        except BaseException as e:
            r = {"ok": False, "why": f"看不了（{type(e).__name__}）"}
        out.write(json.dumps(r).encode() + b"\n")
        out.flush()


class Eyes(Reader):
    what = "--look"

    def __init__(self, wait=120):
        super().__init__(wait)

    def look(self, path, page=0) -> dict:
        return self.send({"path": path, "page": page})


def read(path, stop=lambda: False, tell=lambda i, n: None, eyes=None, most=PAGES) -> dict:
    """讀一張照片或一份掃描 PDF。{"ok","text","sure","pages","cut"}；號碼先遮再往外給。"""
    e = eyes or Eyes()
    text, sure, i, n = [], [], 0, 1
    try:
        while i < min(n, most) and not stop():
            r = e.look(path, i)
            if not r["ok"]:
                if i == 0:
                    return {"ok": False, "why": r["why"]}
                text.append(f"（第 {i + 1} 頁{r['why']}）")
            else:
                n = r["n"]
                if r["text"]:
                    text.append((f"【第 {i + 1} 頁】\n" if n > 1 else "") + r["text"])
                    sure += [r["sure"]] * max(1, len(r["text"]) // 50)
            i += 1
            tell(i, min(n, most))
    finally:
        if not eyes:
            e.close()
    t, kinds = scrub("\n".join(text))
    if not re.search(r"\w", t):
        return {"ok": False, "why": "上面看不到字"}
    return {"ok": True, "text": t, "sure": sum(sure) / len(sure) if sure else 0, "pages": n, "cut": i < n, "hidden": kinds}
