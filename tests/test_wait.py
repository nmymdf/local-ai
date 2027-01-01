"""少等一點：固定說明存起來、空檔先讀、聊久了不要每句重讀；模型放在別的硬碟，說一次就記住。"""
import http.server, json, os, sys, threading, time
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent.parent))
from butler import agent as A, hardware, models
from butler.agent import Agent
from butler.db import DB
from butler.llm import Engine


@pytest.fixture
def server(tmp_path):
    seen, slow = [], threading.Event()
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(s, *a): pass
        def do_POST(s):
            b = json.loads(s.rfile.read(int(s.headers["Content-Length"]))); seen.append((s.path, b)); d = {}
            if s.path == "/apply-template": d = {"prompt": "<系統>" + "".join(m["content"] for m in b["messages"] if m["role"] == "system") + "<尾>"}
            if s.path.endswith("save"): (tmp_path / b["filename"]).write_bytes(b"x" * 9)
            if b.get("messages", [{}])[-1].get("content") == "嗯": slow.wait(5)
            t = json.dumps(d).encode()
            if b.get("stream"): t = ("data: " + json.dumps({"choices": [{"delta": {"content": "好"}}]}) + "\n\ndata: [DONE]\n\n").encode()
            try: s.send_response(200); s.end_headers(); s.wfile.write(t)
            except OSError: pass
    h = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=h.serve_forever, daemon=True).start()
    for n in ("m", "x"): (tmp_path / n).write_bytes(b"1")
    e = Engine(str(tmp_path / "x"), str(tmp_path / "m"), port=h.server_address[1], keep=tmp_path); yield e, seen, slow, tmp_path; slow.set(); h.shutdown()


def paths(seen): return [p.split("=")[-1].strip("/") for p, _ in seen]


def test_fixed_part_is_read_once_and_again_only_when_something_changed(server):
    e, seen, _, d = server
    k = e.opening("固定", [], ""); assert k and paths(seen) == ["apply-template", "completion", "save"] and seen[1][1]["prompt"] == "<系統>固定"
    seen.clear(); assert e.opening("固定", [], k) == k and paths(seen) == ["apply-template", "restore"]
    seen.clear(); assert e.opening("改過", [], k) != k and paths(seen)[-1] == "save"
    k = e.opening("固定", [], ""); (d / "m").write_bytes(b"22"); seen.clear(); e.opening("固定", [], k); assert "restore" not in paths(seen), "換了模型，舊的不能用"
    (d / "opening.bin").write_bytes(b"bad"); k = e.opening("固定", [], ""); (d / "opening.bin").write_bytes(b"x"); seen.clear(); e.opening("固定", [], k); assert "restore" not in paths(seen)
    assert Engine("x", "m").opening("固定", []) == ""


def test_nothing_personal_is_stored(tmp_path):
    db = DB(tmp_path / "x.db"); db.set("name", "阿公"); a = Agent(db, None); fixed = A.SYSTEM.partition("{split}")[0]
    assert "{" not in fixed and a.system().startswith(fixed) and "阿公" not in fixed and "阿公" in a.system()[len(fixed):]


def test_reading_ahead_steps_aside(server):
    e, seen, slow, _ = server; m = [{"role": "user", "content": "嗯"}]
    t = threading.Thread(target=e.ahead, args=(m, [], e.turn)); t.start()
    while not seen: time.sleep(0.01)
    t0 = time.time(); assert e.chat([{"role": "user", "content": "嗨"}])["text"] == "好" and time.time() - t0 < 2; t.join(2); assert not t.is_alive()
    seen.clear(); e.ahead(m, [], e.turn - 1); assert not seen, "他已經又說話了，就不要再搶"


def test_long_talk_forgets_in_steps(tmp_path):
    a = Agent(DB(tmp_path / "x.db"), None); cuts, was = 0, 0
    for i in range(40):
        a.history += [{"role": "user", "content": f"第{i}句"}, {"role": "assistant", "content": "好"}]; first = a.history[0]; a._trim(); cuts += a.history[0] is not first
        assert a.history[0]["role"] == "user" and a.history[-2]["content"] == f"第{i}句" and (i < 8 or len(a.history) >= 16)
    assert cuts <= 7
    a.history = [{"role": r, "content": "長" * 1000} for r in ("user", "assistant") * 5]; a._trim(); assert sum(len(m["content"]) for m in a.history) <= 4000 and len(a.history) >= 4


def test_model_on_another_drive(tmp_path, monkeypatch):
    db = DB(tmp_path / "x.db"); cat = hardware.CATALOG; f = next(m for m in cat if "26B" in m.file)
    for q in ("AI 模型放在 E 槽", "26B 的模型我放在E槽", "AI 模型在 E: 那顆硬碟"): t = models.told(db, q, cat); assert "複製路徑" in t and "E 槽" in t, q
    for q in ("照片放在 E 槽", "模型飛機的照片放在 E 槽", "E 槽還有多少空間", "模型放在哪裡？", r"E:\影片\旅行.mp4"): assert models.told(db, q, cat) == "", q
    p = tmp_path / f.file
    with open(p, "wb") as g: g.truncate(f.mib << 20)
    assert "記住了" in models.told(db, f'"{p}"', cat) and db.get("model_at") == str(p), "從檔案總管複製路徑，直接貼上就好"


def test_i_already_have_it_button(tmp_path, monkeypatch):
    import dataclasses, hashlib
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QPushButton
    from butler.ui import app as U
    qt = QApplication.instance() or QApplication([]); db = DB(tmp_path / "x.db"); w = U.Main(db, tmp_path, None); started = []; w.start_engine = lambda: started.append(1)
    far = tmp_path / "E槽「影片」 2026"; far.mkdir(); data = b"q" * (2 << 20); m = dataclasses.replace(hardware.CATALOG[-1], mib=2, sha256=hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(hardware, "CATALOG", (hardware.CATALOG[0], m)); f = far / m.file; bad = tmp_path / m.file; bad.write_bytes(b"z" * (2 << 20)); other = far / "別的.gguf"; other.write_bytes(b"1"); f.write_bytes(data)
    c = w.install_card(m); b = {x.text(): x for x in c.findChildren(QPushButton)}; says = lambda: " ".join(x.text() for x in c.findChildren(U.QLabel))
    def press(p):
        monkeypatch.setattr(U.QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(p) if p else "", ""))); b["我已經有了"].click(); t = time.time()
        while time.time() - t < 20 and (w.jobs or time.time() - t < .1): qt.processEvents(); time.sleep(.01)
    before = sorted(x.name for x in tmp_path.rglob("*.gguf"))
    press(None); started.clear(); press(None); assert not db.get("model_at") and not started
    press(other); assert "檔名要是" in says() and not db.get("model_at") and b["我已經有了"].isEnabled()
    press(bad); assert "和官方的不一樣" in says() and not db.get("model_at") and not started and b["我已經有了"].isEnabled()
    press(f); assert db.get("model_at") == str(f) and started == [1] and "以後就用這一個" in says() and b["我已經有了"].isHidden()
    assert models.shared(db, (m,)) == [f] and sorted(x.name for x in tmp_path.rglob("*.gguf")) == before, "不可以複製或搬動"
    w.quitting = True; w.close()


def test_a_sentence_never_starts_in_the_middle(tmp_path):
    class E:
        def chat(s, m, *a, **k): return {"text": s.t, "calls": [], "cut": False}
    for t, want in (("我重新查看了租約和保險單的內容。兩份都沒有房東的電話。", "我查看了租約"), ("我再看一次，兩份都沒有房東的電話。", "兩份都沒有"), ("我再仔細看了一下：兩份都沒有房東的電話。", "兩份都沒有")):
        e = E(); e.t = t; a = Agent(DB(tmp_path / f"{len(t)}.db"), e); assert a.ask("房東的事").startswith(want), t


def test_engine_finds_the_model_after_changing_folder(tmp_path, monkeypatch):
    """引擎在別的資料夾裡工作，給它的程式和模型位置就不能是「從這裡算起」的寫法。"""
    from butler import llm
    (tmp_path / "engine").mkdir(); (tmp_path / "models").mkdir(); (tmp_path / "data").mkdir()
    exe, model = os.path.join("engine", "s"), os.path.join("models", "m.gguf")
    for p in (exe, model): (tmp_path / p).write_bytes(b"x")
    got = {}
    def popen(cmd, **k): got.update(cmd=cmd, cwd=k["cwd"]); raise OSError("只看指令")
    monkeypatch.chdir(tmp_path); monkeypatch.setattr(llm.subprocess, "Popen", popen)
    try: Engine(exe, model, keep="data").start()
    except OSError: pass
    monkeypatch.chdir(got["cwd"])
    assert os.path.isfile(got["cmd"][0]) and os.path.isfile(got["cmd"][2])


def test_guide_is_read_while_idle(tmp_path):
    """第一次交代事情不用多等：打開後先讀好拆步驟的說明，而且要和真的用的那一份一字不差。"""
    from butler import work
    from butler.agent import Agent
    from butler.db import DB
    got = []
    class E:
        turn = 0
        def ahead(self, m, tools, turn): got.append((m, tools))
    a = Agent(DB(tmp_path / "a.db"), E()); got.clear(); a.read_guide()
    for _ in range(50):
        if got: break
        time.sleep(0.02)
    assert got[0][0][0] == {"role": "system", "content": work.guide()} and not got[0][1]


def test_what_changes_comes_after_what_does_not(tmp_path):
    """Gemma 把工具說明接在第一段後面：會變的要放第二段，不然行事曆一變，兩千多個字全部重讀（2027-01-01 量到 100 秒）。"""
    a = Agent(DB(tmp_path / "x.db"), None); one = a._start(); a.db.set("name", "阿公"); two = a._start("多一段")
    assert one[0] == two[0] and one[1] != two[1] and [m["role"] for m in two] == ["system"] * 2 and one[0]["content"] + one[1]["content"] != a.system() == two[0]["content"] + two[1]["content"][:-3]


def test_silence_is_asked_again(tmp_path):
    class E:
        n = 0
        def chat(s, m, *a, **k): s.n += 1; return {"text": "" if s.n == 1 else "多喝水。", "calls": [], "cut": False}
    e = E(); assert Agent(DB(tmp_path / "x.db"), e).ask("喉嚨乾乾的") == "多喝水。" and e.n == 2
    e.n = -99; e.chat = lambda *a, **k: {"text": "", "calls": [], "cut": False}; assert "沒聽懂" in Agent(DB(tmp_path / "y.db"), e).ask("喉嚨乾乾的")
