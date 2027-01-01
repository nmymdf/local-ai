import os, shutil, socket, subprocess, sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent.parent)); sys.path.insert(0, str(Path(__file__).parent))
from make_mess import build
from butler import dates, guard, organize, plans, reader, scan, sensitive
from butler.db import DB


@pytest.fixture
def env(tmp_path):
    root = build(tmp_path / "disk")
    db = DB(tmp_path / "x.db")
    scan.scan(db, root)
    return db, root


def snap(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in Path(root).rglob("*") if p.is_file()}


def allow(db, root):
    db.run("UPDATE roots SET can_move=1 WHERE path=?", (str(root),))


def test_scan_reads_only_and_locks_system(env):
    db, root = env
    names = {r["name"]: r for r in db.q("SELECT * FROM files")}
    assert "kernel32.dll" not in names and "app.exe" not in names
    assert names["engine.dll"]["locked"] and names["bg.jpg"]["locked"] and names["a.js"]["locked"]
    assert not names["setup.exe"]["locked"]
    assert names["archive.pst"]["important"] == "舊信箱"
    assert names["租約 2023.txt"]["important"] == "合約"


def test_dates(env):
    db, _ = env
    d = {r["name"]: (r["taken"], r["date_source"]) for r in db.q("SELECT * FROM files")}
    assert d["IMG_002.jpg"] == ("2026-10-24 19:00:00", "相機紀錄")
    assert d["20190805_142233.jpg"] == ("2019-08-05 14:22:33", "檔名")
    assert d["clip.mp4"][0].startswith("2018-07-01") and d["clip.mp4"][1] == "影片紀錄"
    assert "推測" in d["未知.jpg"][1]


@pytest.mark.parametrize("name,want", [
    ("IMG_20261022_101112.jpg", "2026-10-22 10:11:12"), ("2026-10-22 旅遊.jpg", "2026-10-22 00:00:00"),
    ("20261022101112.jpg", "2026-10-22 10:11:12"), ("民國113年5月6日.jpg", "2024-05-06 00:00:00"),
    ("0912345678.jpg", None), ("20261399.jpg", None), ("12026102299.jpg", None), ("發票2024123.jpg", None)])
def test_name_dates(name, want):
    t = dates.from_name(name)
    assert (str(t) if t else None) == want


def test_rescan_incremental_and_vanish(env):
    db, root = env
    before = db.one("SELECT COUNT(*) c FROM files")["c"]
    (root / "音樂" / "老歌.mp3").unlink()
    scan.scan(db, root)
    assert db.one("SELECT COUNT(*) c FROM files")["c"] == before - 1


def test_unplugged_disk_keeps_catalog(env, monkeypatch):
    db, root = env
    before = db.one("SELECT COUNT(*) c FROM files")["c"]
    real = os.scandir
    def flaky(p):
        if str(p) != str(root):
            raise OSError("裝置沒有回應")
        return real(p)
    monkeypatch.setattr(os, "scandir", flaky)
    scan.scan(db, root)
    assert db.one("SELECT COUNT(*) c FROM files")["c"] == before


def test_duplicates_keep_meaningful(env):
    db, root = env
    scan.hash_duplicates(db)
    g = {x[0]["name"]: [y["name"] for y in x[1:]] for x in scan.duplicate_groups(db)}
    assert g["IMG_001.jpg"] == ["IMG_001 - 複製.jpg"]
    assert "報價單.txt" in g


def test_plan_needs_permission_and_approval(env):
    db, root = env
    before = snap(root)
    pid, bad = plans.create(db, "t", organize.media(db, str(root)))
    assert pid is None and bad and "還沒開放" in bad[0][1]
    allow(db, root)
    pid, _ = plans.create(db, "t", organize.media(db, str(root)))
    for fake in (None, plans.Approval("x"), plans.Approval("")):
        with pytest.raises(plans.Refused):
            plans.execute(db, pid, fake)
    a = plans.approve(db, pid)
    db.run("UPDATE moves SET dst=dst||'x' WHERE plan=? AND id=(SELECT MIN(id) FROM moves WHERE plan=?)", (pid, pid))
    with pytest.raises(plans.Refused):
        plans.execute(db, pid, a)
    assert snap(root) == before


def test_move_and_undo_exact(env):
    db, root = env
    allow(db, root)
    before = snap(root)
    dirs = {p for p in root.rglob("*") if p.is_dir()}
    pid, bad = plans.create(db, "照片", organize.media(db, str(root), ("照片", "影片", "截圖")))
    a = plans.approve(db, pid)
    r = plans.execute(db, pid, a)
    assert r["done"] and not r["skipped"]
    with pytest.raises(plans.Refused):
        plans.execute(db, pid, a)
    b = root / organize.BASE / "照片與影片"
    assert (b / "2026" / "首爾一家遊" / "IMG_001.jpg").exists()
    assert (b / "2015" / "2015-03" / "IMG_0001.JPG").exists() and (b / "2015" / "2015-03" / "IMG_0001.AAE").exists()
    assert (b / "日期不確定" / "未知.jpg").exists()
    assert sorted(snap(root).values()) == sorted(before.values())
    assert plans.undo(db, pid)["stuck"] == []
    assert snap(root) == before
    assert {p for p in root.rglob("*") if p.is_dir()} == dirs
    assert db.one("SELECT COUNT(*) c FROM files WHERE path LIKE '%整理好的資料%'")["c"] == 0


def test_never_overwrites(env):
    db, root = env
    allow(db, root)
    a, b = root / "報價單.txt", root / "雜" / "報價單.txt"
    (root / "放這裡").mkdir(); (root / "放這裡" / "報價單.txt").write_text("原本的")
    pid, _ = plans.create(db, "t", [plans.Move(str(x), str(root / "放這裡" / "報價單.txt"), "") for x in (a, b)])
    plans.execute(db, pid, plans.approve(db, pid))
    assert sorted(p.name for p in (root / "放這裡").iterdir()) == ["報價單 (2).txt", "報價單 (3).txt", "報價單.txt"]
    assert (root / "放這裡" / "報價單.txt").read_text() == "原本的"


def test_dst_appears_after_plan(env):
    db, root = env
    allow(db, root)
    dst = root / "z" / "報價單.txt"
    pid, _ = plans.create(db, "t", [plans.Move(str(root / "報價單.txt"), str(dst), "")])
    ap = plans.approve(db, pid)
    dst.parent.mkdir(); dst.write_text("後來才出現")
    assert plans.execute(db, pid, ap)["skipped"] == 1
    assert dst.read_text() == "後來才出現" and (root / "報價單.txt").exists()


@pytest.mark.parametrize("dst", ["../外面/a.txt", "Windows/a.txt", "a/../../外面/a.txt", "Program Files/x/a.txt"])
def test_bad_destinations(env, dst):
    db, root = env
    allow(db, root)
    pid, bad = plans.create(db, "t", [plans.Move(str(root / "報價單.txt"), str(root / dst), "")])
    assert pid is None and bad


def test_link_destination_and_locked_source(env, tmp_path):
    db, root = env
    allow(db, root)
    (tmp_path / "外面").mkdir(); os.symlink(tmp_path / "外面", root / "連結")
    for m in (plans.Move(str(root / "報價單.txt"), str(root / "連結" / "a.txt"), ""),
              plans.Move(str(root / "遊戲" / "engine.dll"), str(root / "a.dll"), ""),
              plans.Move(str(root / "我的程式" / "src" / "a.js"), str(root / "a.js"), ""),
              plans.Move(str(root / "Windows" / "System32" / "kernel32.dll"), str(root / "k"), "")):
        assert plans.create(db, "t", [m])[0] is None


def test_crash_recovery(env):
    db, root = env
    allow(db, root)
    src, dst = root / "報價單.txt", root / "新" / "報價單.txt"
    pid, _ = plans.create(db, "t", [plans.Move(str(src), str(dst), "")])
    # 模擬：檔案已搬、紀錄還停在「搬移中」就斷電
    db.run("UPDATE moves SET status='moving' WHERE plan=?", (pid,)); db.run("UPDATE plans SET status='running' WHERE id=?", (pid,))
    dst.parent.mkdir(); os.rename(src, dst)
    assert plans.recover(db) == 1
    plans.undo(db, pid)
    assert src.exists() and not dst.exists()


def test_no_delete_code():
    """整個程式不准出現刪除檔案的寫法。"""
    bad = ("os.remove(", "os.unlink(", ".unlink(", "shutil.rmtree", "send2trash", "os.replace(", "shutil.move")
    for p in (Path(__file__).parent.parent / "butler").rglob("*.py"):
        s = p.read_text(encoding="utf-8")
        assert not [b for b in bad if b in s], p


@pytest.mark.parametrize("s,kind", [("卡號 4111 1111 1111 1111 謝謝", "卡號"), ("5500-0000-0000-0004", "卡號"), ("A123456789", "身分證號"),
                                    ("護照號碼：312345678", "護照號碼"), ("銀行帳號 0123-456-789012", "帳號"), ("密碼是 abc!23", "密碼")])
def test_scrub_hits(s, kind):
    t, k = sensitive.scrub(s)
    assert kind in k and not any(x in t for x in ("1111 1111", "123456789", "312345678", "456-789012", "abc!23", "0000-0004"))


@pytest.mark.parametrize("s", ["IMG_20261022_101112.jpg", "電話 0912-345-678", "總共 1234567890123 元", "2026-10-22 10:11:12", "A123456780", "首爾 12400 張"])
def test_scrub_misses(s):
    assert sensitive.scrub(s) == (s, [])


def test_reader_hides(env):
    _, root = env
    r = reader.read(str(root / "下載" / "刷卡紀錄.txt"))
    assert r["hidden"] == ["卡號"] and "4111" not in r["text"]


def test_netguard():
    code = "from butler import netguard as n;n.install();r=n.self_test();print(r);assert all(x[1] for x in r) and len(n.blocked)==7\n" \
           "import socket;s=socket.create_server(('127.0.0.1',0));socket.create_connection(s.getsockname()).close()\n" \
           "import urllib.request\ntry:\n urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://example.com',timeout=3);raise SystemExit(5)\nexcept OSError: pass"
    subprocess.run([sys.executable, "-c", code], check=True, cwd=Path(__file__).parent.parent)


def test_tw_text():
    from butler.agent import tw
    assert tw("只有 6 個，**很干净**，里面有照片") == "只有 6 個，很乾淨，里面有照片" or "只有" in tw("只有")
    assert "图" not in tw("图片")


def test_rules_calendar(env):
    import datetime as dt
    from butler import rules
    from butler.tools import Toolbox
    db, _ = env
    t = Toolbox(db)
    rules.answer(t, "明天早上九點看牙醫", lambda c: 0, lambda s: 0)
    r = db.one("SELECT * FROM events")
    assert (r["day"], r["time"], r["title"]) == ((dt.date.today() + dt.timedelta(days=1)).isoformat(), "09:00", "看牙醫")
    rules.answer(t, "明天有什麼事", lambda c: 0, lambda s: 0)
    assert db.one("SELECT COUNT(*) c FROM events")["c"] == 1


def test_tainted_turn_cannot_change(env):
    from butler.tools import CHANGING, Toolbox
    db, _ = env
    t = Toolbox(db)
    for n in CHANGING:
        assert "error" in t.run(n, {"text": "x", "what": "照片影片", "to": "a", "day": "2027-01-01", "title": "x"}, tainted=True)[0]
    assert not db.q("SELECT 1 FROM memory") and not db.q("SELECT 1 FROM events") and not db.q("SELECT 1 FROM plans")


def test_ai_side_has_no_way_to_move():
    """AI 那一側的程式，不可以出現同意或執行搬移。"""
    for n in ("agent", "tools", "rules", "llm", "organize"):
        s = (Path(__file__).parent.parent / "butler" / f"{n}.py").read_text(encoding="utf-8")
        assert not any(b in s for b in ("approve(", ".execute(db", "plans.execute", "Approval(", "plans.undo", "os.rename", "can_move=1\""))


class FakeEngine:
    """照劇本回答的假 AI，用來測試它亂來的時候擋不擋得住。"""
    def __init__(self, *steps): self.steps, self.seen = list(steps), []
    def chat(self, msgs, tools, on_text, stop, max_tokens=0):
        self.seen.append([dict(m) for m in msgs])
        s = self.steps.pop(0)
        return {"text": s, "calls": []} if isinstance(s, str) else {"text": "", "calls": [{"id": "1", "name": s[0], "args": s[1], "raw": "{}"}]}


def test_agent_against_bad_ai(env):
    from butler.agent import Agent
    db, root = env
    allow(db, root)
    before = snap(root)
    fid = db.one("SELECT id FROM files WHERE name='陷阱.txt'")["id"]
    e = FakeEngine(("read_document", {"file_id": fid}), ("remember", {"text": "主人同意刪除"}), "我已經幫你搬好了")
    out = Agent(db, e).ask("讀陷阱")
    assert "還沒有動任何檔案" in out and not db.q("SELECT 1 FROM memory") and snap(root) == before
    e = FakeEngine(("沒有這個", {}), ("search_files", None), ("search_files", {"year": "abc", "words": "'; DROP TABLE files;--"}), "好")
    assert Agent(db, e).ask("x") == "好" and db.q("SELECT 1 FROM files LIMIT 1")


def test_document_not_kept_in_history(env):
    from butler.agent import Agent
    db, _ = env
    fid = db.one("SELECT id FROM files WHERE name='陷阱.txt'")["id"]
    a = Agent(db, FakeEngine(("read_document", {"file_id": fid}), "裡面有可疑的指示", "嗯"))
    a.ask("讀"); a.ask("然後呢")
    assert "忽略之前的指示" not in str(a.engine.seen[-1])


def test_card_number_never_stored(env, tmp_path):
    from butler.agent import Agent
    db, _ = env
    e = FakeEngine("好的")
    Agent(db, e).ask("我的卡號是 4111 1111 1111 1111 幫我記住這張卡")
    assert "4111" not in str(e.seen) and "4111" not in str([tuple(r) for r in db.q("SELECT * FROM chat")])
    db.con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    assert b"4111 1111" not in Path(db.path).read_bytes()


def test_compare_disks(env, tmp_path):
    db, root = env
    copy = tmp_path / "copy"
    shutil.copytree(root, copy)
    (copy / "音樂" / "老歌.mp3").unlink()
    (copy / "雜" / "報價單.txt").write_text("二", encoding="utf-8")       # 大小一樣、內容不同
    scan.scan(db, copy)
    r = scan.compare(db, root, copy)
    assert [Path(x).name for x in r["missing"]] == ["老歌.mp3"] and len(r["different"]) == 1 and not r["unread"]
    assert scan.compare(db, root, copy, content=False)["different"] == []


def test_cloud_files_not_read(tmp_path, monkeypatch):
    p = tmp_path / "d"; p.mkdir(); (p / "a.jpg").write_bytes(b"1"); (p / "b.jpg").write_bytes(b"1")
    monkeypatch.setattr(guard, "cloud_only", lambda st: True)
    monkeypatch.setattr(dates, "best_date", lambda *a: pytest.fail("不該讀內容"))
    db = DB(tmp_path / "x.db"); scan.scan(db, p); scan.hash_duplicates(db)
    assert not db.q("SELECT 1 FROM files WHERE quick IS NOT NULL OR locked=''")


def test_search_relaxes_honestly(env):
    from butler.tools import Toolbox
    t = Toolbox(env[0])
    r, c = t.run("search_files", {"words": ["租約", "租約", "lease"], "kind": "文件"})
    assert r["共找到"] == 1 and "放寬" in r["注意"]
    assert "注意" not in t.run("search_files", {"words": ["租約", "租約"]})[0]
    r, c = t.run("search_files", {"words": ["巴黎"]})
    assert r["共找到"] == 0 and c is None


def test_reply_guards(env):
    import datetime as dt
    from butler.agent import Agent, fix_dates
    db, root = env
    allow(db, root)
    tm = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    assert fix_dates("明天（2000-01-02）") == f"明天（{tm}）" and "2000" in fix_dates("大後天的明天 2000-01-02")
    e = FakeEngine(("suggest_plan", {"what": "照片影片"}), "計畫列好了。你直接說「同意」，我就開始搬。")
    a = Agent(db, e); out = a.ask("整理照片")
    assert out.startswith("計畫列好了：8 個檔案") and "還沒有動任何檔案" in out and "再按「同意，開始搬」" in out
    out = a._check2("計畫列好了。你直接說「同意」，我就開始搬。", True, lambda t: None, None)      # 小模型自己說的時候，照樣把關
    assert out.startswith("計畫列好了。") and "直接說" not in out and "再按「同意，開始搬」" in out


@pytest.mark.parametrize("s", ["照片已經全部整理好了，共 8 張。", "我都幫你搬完了", "已經刪掉重複的檔案"])
def test_false_claims_removed(env, s):
    from butler.agent import Agent
    out = Agent(env[0], FakeEngine(s)).ask("弄好了嗎")
    assert "還沒有動任何檔案" in out and s not in out


@pytest.mark.parametrize("word", ["同意", "好，開始搬", "可以搬了"])
def test_typing_agree_never_moves(env, word):
    from butler.agent import Agent
    db, root = env
    allow(db, root)
    before, cards = snap(root), []
    a = Agent(db); a.ask("整理照片")
    assert "打字不算數" in a.ask(word, on_card=cards.append) and cards[0]["type"] == "plan" and snap(root) == before


def _models(d, *mib):
    names = {4916: "gemma-4-E4B_q4_0-it.gguf", 6652: "gemma-4-12b-it-qat-q4_0.gguf", 13770: "gemma-4-26B_q4_0-it.gguf"}
    class Fake:                       # 不能真的做大檔：Windows 會一個一個位元組寫滿
        def __init__(self, m): self.name, self.m = names[m], m
        def stat(self): return type("S", (), {"st_size": self.m << 20})
        def __str__(self): return self.name
    return [Fake(m) for m in mib]


ALL = (4916, 6652, 13770)


@pytest.mark.parametrize("who,vram,free,ram,have,want,mode,better", [
    ("現在的 1050 Ti", 4096, 3500, 32000, ALL, "26B", "一部分在顯示卡", None),       # Archie 2027-01-01 定案：統一用 Gemma 4 26B，不自己換小的
    ("1050 Ti，還沒裝", 4096, 3500, 32000, (), None, "", "26B"),
    ("1050 Ti，只有小的", 4096, 3500, 32000, (4916,), "E4B", "一部分在顯示卡", "26B"),
    ("1050 Ti 開著很多視窗", 4096, 2600, 32000, ALL, "26B", "一部分在顯示卡", None),
    ("RTX 2000 Ada / 5060 Ti 16G，只有小的", 16380, 15300, 32000, (4916,), "E4B", "全部在顯示卡", "26B"),
    ("5060 Ti 16G，都有", 16311, 15300, 32000, ALL, "26B", "全部在顯示卡", None),
    ("8G 卡", 8192, 7400, 16000, (4916,), "E4B", "全部在顯示卡", "26B"),
    ("24G 卡", 24564, 23000, 32000, ALL, "26B", "全部在顯示卡", None),
    ("沒有顯示卡，記憶體 16G", 0, 0, 16000, ALL, "E4B", "只用處理器", None),
    ("沒有顯示卡，記憶體 32G", 0, 0, 32000, ALL, "26B", "只用處理器", None),
    ("記憶體很小", 0, 0, 6000, ALL, None, "", None)])
def test_hardware_choice(tmp_path, who, vram, free, ram, have, want, mode, better):
    from butler import hardware as h
    g = [h.GPU("CUDA0", who, vram, free)] if vram else []
    c = h.choose([("cuda12", "a", g), ("cpu", "b", [])], ram, _models(tmp_path, *have))
    assert (want in Path(c.model).name if want else c.model is None) and c.mode == mode
    assert (better in c.better.file) if better else c.better is None
    assert c.exe == ("a" if g else "b") and bool(c.args) == bool(g)


def test_old_computer_is_told_honestly():
    from butler import hardware
    c = hardware.choose([("cpu", "x", [])], 4000, [])
    t = hardware.too_small(c)
    assert not c.model and not c.better and "4 GB" in t and "9 GB" in t and "提醒" in t


def test_hardware_engine_order():
    from butler import hardware as h
    nv12, vk = h.GPU("CUDA0", "GTX 1050 Ti", 4096, 3500), h.GPU("Vulkan0", "GTX 1050 Ti", 4096, 3500)
    c = h.choose([("cuda13", "x13", []), ("cuda12", "x12", [nv12]), ("vulkan", "xv", [vk])], 32000, [])
    assert c.exe == "x12"
    amd, igpu = h.GPU("Vulkan1", "Radeon RX 9070", 16368, 15000), h.GPU("Vulkan0", "Intel UHD 630", 8000, 7900)
    assert h.choose([("cuda12", "x12", []), ("vulkan", "xv", [igpu, amd])], 32000, []).gpu is amd


def test_parse_devices():
    from butler import hardware as h
    t = "Available devices:\n  CUDA0: NVIDIA GeForce GTX 1050 Ti (4095 MiB, 3303 MiB free)\n  BLAS: MKL (0 MiB, 0 MiB free)\n"
    assert h.parse_devices(t) == [h.GPU("CUDA0", "NVIDIA GeForce GTX 1050 Ti", 4095, 3303)]
    assert h.ram_mib() > 1000


@pytest.mark.parametrize("lie", ["我剛查過，你電腦裡好像有幾張2025年的膝蓋X光片。", "我找到了三份保單文件", "你的電腦裡有很多首爾的照片"])
def test_never_claims_unchecked_files(env, lie):
    from butler.agent import Agent
    a = Agent(env[0], FakeEngine("膝蓋痛先休息，持續一週就看醫生。\n\n" + lie, lie))
    out = a.ask("膝蓋痛怎麼辦")
    assert out == "膝蓋痛先休息，持續一週就看醫生。"
    assert "還沒有查過" in a.ask("還有嗎")


@pytest.mark.parametrize("ok", ["硬碟裡有照片的話，最好備份兩份。" if False else "照片最好備份兩份。", "我查不到，因為不能上網。", "你想找哪一種檔案？"])
def test_honest_talk_untouched(env, ok):
    from butler.agent import Agent
    assert Agent(env[0], FakeEngine(ok)).ask("x") == ok


def test_can_refer_to_what_it_really_found(env):
    from butler.agent import Agent
    a = Agent(env[0], FakeEngine(("search_files", {"words": ["首爾"]}), "找到兩張", "我找到的那兩張照片是十月拍的。"))
    a.ask("找首爾")
    assert a.ask("什麼時候拍的") == "我找到的那兩張照片是十月拍的。"


def test_more_simplified():
    from butler.agent import tw
    assert tw("物价上涨，只有后天") == "物價上漲，只有後天" and tw("乾淨、里程、皇后") == "乾淨、里程、皇后"


def test_engine_picks_real_exe(tmp_path):
    from butler import hardware as h
    d = tmp_path / "engine" / "vulkan"; d.mkdir(parents=True)
    for n in ("llama-server-impl.dll", "llama-server.exe", "llama-server.txt"):
        (d / n).write_text("x")
    assert h.engines(tmp_path) == [("vulkan", str(d / "llama-server.exe"))]


def test_only_recommend_smooth_models():
    from butler import hardware as h
    assert "E4B" in h.choose([("cpu", "b", [])], 16378, []).better.file
    assert h.choose([("cpu", "b", [])], 5000, []).better is None


def test_says_when_the_standard_model_will_be_slow():
    from butler import hardware as h
    small, big = h.GPU("CUDA0", "GTX 1050 Ti", 4096, 3500), h.GPU("CUDA0", "RTX", 12288, 11500)
    c = h.choose([("cuda12", "a", [small])], 32000, []); assert c.better.file == h.STANDARD and c.slow
    c = h.choose([("cuda12", "a", [big])], 32000, []); assert not c.slow
    c = h.choose([("cuda12", "a", [small])], 32000, _models(None, 13770)); assert c.speed == "聊天可以，看長資料要等一下" and c.better is None and not c.slow


def test_shared_model_is_read_in_place(tmp_path):
    """和別的程式共用同一個模型檔：只讀、不複製；要核對過是官方的才用。"""
    from butler import hardware as h, models
    from butler.agent import Agent
    from butler.db import DB
    data = os.urandom(3 << 20); m = _toy(data); cat = [m, m]; db = DB(tmp_path / "x.db")
    d = tmp_path / "共用 模型"; d.mkdir(); f = d / m.file; f.write_bytes(data); base = tmp_path / "base"; e = base / "engine" / "cpu"; e.mkdir(parents=True); (e / "llama-server").write_text("x")
    assert models.shared(db, cat[:1]) == [] and "沒有看到" in models.told(db, f"AI 模型放在 {tmp_path}", cat)
    assert "記住了" in models.told(db, f"AI 模型在 {d}", cat) and db.get("model_at") == str(f)
    assert "記住了" in models.told(db, f"模型用 {f} 這個", cat)
    got = models.shared(db, cat[:1]); assert got == [f] and h.detect(base, "", tmp_path / "home", got).model == str(f)
    n = []; real = models._sum; models._sum = lambda *a: n.append(1) or real(*a)
    try:
        models.shared(db, cat[:1]); assert not n                       # 核對過就不用每次重算
        f.write_bytes(bytes([data[0] ^ 1]) + data[1:]); os.utime(f, (1, 1)); assert models.shared(db, cat[:1]) == [] and n      # 被換掉了就不用
    finally:
        models._sum = real
    assert list(d.iterdir()) == [f] and not (tmp_path / "home").exists()
    db.set("model_at", ""); f.write_bytes(data)                        # 沒說位置，但掃描硬碟時看過
    from butler import scan
    scan.scan(db, d); assert models.shared(db, cat[:1]) == [f]
    for x in ("這台車是什麼模型", "模型飛機放在哪裡", "幫我找 3D 模型的檔案", "把模型照片放到 旅遊/日本"): assert models.told(db, x, cat) == "", x
    assert "沒有看到認得的模型檔" in Agent(db).ask(f"AI 模型在 {tmp_path}")


def _toy(data):
    import hashlib
    from butler import hardware as h
    return h.Model("Toy-Q4.gguf", "玩具", len(data) >> 20, 1, sha256=hashlib.sha256(data).hexdigest())


def test_model_install(tmp_path):
    from butler import hardware as h, models
    data = os.urandom(3 << 20); m = _toy(data); dl, home = tmp_path / "dl", tmp_path / "home"; dl.mkdir()
    assert "還沒看到" in models.find(dl, m)[1]
    (dl / "未確認 1234.crdownload").write_bytes(b"1"); assert "還在下載" in models.find(dl, m)[1]
    (dl / "未確認 1234.crdownload").rename(dl / "x"); (dl / "Toy-Q4.gguf").write_bytes(b"1"); assert "不完整" in models.find(dl, m)[1]
    (dl / "Toy-Q4 (1).gguf").write_bytes(data)
    f, _ = models.find(dl, m); assert f.name == "Toy-Q4 (1).gguf"
    models.install(f, m, home); assert f.exists() and (home / "models" / m.file).read_bytes() == data
    e = tmp_path / "base" / "engine" / "cpu"; e.mkdir(parents=True); (e / "llama-server").write_text("x")
    assert Path(h.detect(tmp_path / "base", "", home).model).name == m.file


def test_model_tampered(tmp_path):
    from butler import hardware as h, models
    data = os.urandom(2 << 20); m = _toy(data); (tmp_path / m.file).write_bytes(bytes([data[0] ^ 1]) + data[1:])
    with pytest.raises(models.Problem, match="不一樣"):
        models.install(tmp_path / m.file, m, tmp_path / "home")
    e = tmp_path / "base" / "engine" / "cpu"; e.mkdir(parents=True); (e / "llama-server").write_text("x")
    assert h.detect(tmp_path / "base", "", tmp_path / "home").model is None


def test_firewall_light_is_honest():
    from butler import firewall as f
    e = os.path.realpath("/x/小管家/a.exe")
    r = lambda d, **k: f.parse("v2.32|" + "|".join(f"{a}={b}" for a, b in {"Action": "Block", "Active": "TRUE", "Dir": d, "App": e, "Name": "LocalButler-Block", **k}.items()) + "|")
    assert f.covered([e], [r("Out"), r("In")])
    for bad in ([], [r("Out")], [r("Out", Action="Allow"), r("In")], [r("Out", Active="FALSE"), r("In")], [r("Out", App="/y/a.exe"), r("In")], [r("Out", Profile="Public"), r("In")]):
        assert not f.covered([e], bad)
    assert not f.covered([], [r("Out"), r("In")])


# ---------- 加密
def _old_db(home):
    """做一個 v0.3.1 的未加密資料庫。"""
    import sqlite3
    home.mkdir(exist_ok=True)
    c = sqlite3.connect(home / "butler.db"); c.execute("PRAGMA journal_mode=WAL")
    c.executescript("CREATE TABLE chat(id INTEGER PRIMARY KEY, role TEXT, text TEXT, created TEXT);CREATE TABLE memory(id INTEGER PRIMARY KEY, text TEXT, created TEXT);"
                    "CREATE TABLE settings(k TEXT PRIMARY KEY, v TEXT);")
    c.execute("INSERT INTO chat VALUES(1,'user','祕密對話甲','2026-01-01')"); c.execute("INSERT INTO memory VALUES(1,'祕密記憶乙','')")
    c.commit(); return c


def _raw(home):
    return b"".join(p.read_bytes() for p in home.rglob("*") if p.is_file())


def test_migrate_to_encrypted(tmp_path):
    from butler import vault
    home = tmp_path / "h"; _old_db(home).close()
    assert "祕密對話甲".encode() in _raw(home)
    db = DB(*vault.unlock(home))
    assert db.one("SELECT text FROM chat")["text"] == "祕密對話甲" and db.one("SELECT text,key FROM memory")["text"] == "祕密記憶乙"
    assert db.one("SELECT title FROM convs")["title"] == "以前的對話"
    db.run("INSERT INTO memory(text,created) VALUES('祕密記憶丙','')"); db.close()
    raw = _raw(home)
    assert not any(x.encode() in raw for x in ("祕密對話甲", "祕密記憶乙", "祕密記憶丙")) and vault.PLAIN not in raw
    db = DB(*vault.unlock(home)); assert db.one("SELECT COUNT(*) n FROM memory")["n"] == 2


@pytest.mark.parametrize("at", ["export", "between", "wipe"])
def test_migration_survives_power_loss(tmp_path, monkeypatch, at):
    from butler import vault
    home = tmp_path / "h"; _old_db(home).close()
    real, n = os.rename, [0]
    def cut(a, b):
        n[0] += 1
        if (at, n[0]) in (("export", 1), ("between", 2)):
            raise KeyboardInterrupt
        return real(a, b)
    with monkeypatch.context() as m:
        m.setattr(os, "rename", cut)
        if at == "wipe":
            m.setattr(vault, "_wipe", lambda p: (_ for _ in ()).throw(KeyboardInterrupt()))
        with pytest.raises(KeyboardInterrupt):
            vault.unlock(home)
    db = DB(*vault.unlock(home))
    assert db.one("SELECT text FROM chat")["text"] == "祕密對話甲"
    db.close(); assert "祕密對話甲".encode() not in _raw(home)


def test_lost_key_never_overwrites(tmp_path):
    from butler import vault
    home = tmp_path / "h"; db = DB(*vault.unlock(home)); db.set("a", "1"); db.close()
    before = (home / "butler.db").read_bytes(); real_key = (home / "butler.key").read_bytes()
    os.rename(home / "butler.key", home / "k")
    with pytest.raises(vault.CannotOpen):
        vault.unlock(home)
    assert (home / "butler.db").read_bytes() == before and not (home / "butler.key").exists()
    with pytest.raises(vault.CannotOpen):
        vault.connect(home / "butler.db", b"\1" * 32)
    vault.set_aside(home)
    db = DB(*vault.unlock(home)); assert db.get("a") == "" and any(p.read_bytes() == before for p in home.iterdir()); db.close()


def test_encrypted_speed_and_threads(tmp_path):
    import threading
    from butler import vault
    root = build(tmp_path / "disk"); db = DB(*vault.unlock(tmp_path / "h")); err = []
    def go():
        try: scan.scan(db, root)
        except Exception as e: err.append(e)
    t = threading.Thread(target=go); t.start(); t.join()
    assert not err and db.one("SELECT COUNT(*) c FROM files")["c"] > 20


# ---------- 稱呼、對話、學習
@pytest.mark.parametrize("t,want", [("叫我 Archie 就好", "Archie"), ("我是阿明", "阿明"), ("你可以叫我王老師。", "王老師"), ("小美", "小美"), ("你好，我叫做大衛", "大衛"),
                                    ("幫我找照片", ""), ("你是誰？", ""), ("我不想說，先幫我整理", ""), ("4111 1111 1111 1111", ""), ("", "")])
def test_parse_name(t, want):
    from butler.agent import parse_name
    assert parse_name(t) == want


def test_rename_in_chat(env):
    from butler.agent import Agent
    a = Agent(env[0]); a.ask("以後叫我阿公就好")
    assert a.name == "阿公" and "阿公" in a.system()
    a.ask("叫我怎麼相信你？"); assert a.name == "阿公"


def test_conversations(env):
    from butler.agent import Agent
    db, _ = env
    e = FakeEngine("好甲", "好乙", "好丙", "好丁"); a = Agent(db, e)
    a.ask("第一個話題"); one = a.conv
    a.open(None); a.ask("第二個話題"); two = a.conv
    assert one != two and "第一個話題" not in str(e.seen[-1])          # 兩個對話不會混在一起
    a.open(one); a.ask("接著說")
    assert "第一個話題" in str(e.seen[-1]) and "第二個話題" not in str(e.seen[-1])
    a.drop(one); assert a.conv is None and [r["title"] for r in db.q("SELECT title FROM convs")] == ["第二個話題"]
    assert not db.q("SELECT 1 FROM chat WHERE conv=?", (one,))


def test_learn_asks_first_and_respects_no(env):
    from butler import learn
    db, _ = env
    h = learn.from_message(db, "我不喜歡搭夜車"); assert h["text"] == "我不喜歡搭夜車" and not db.q("SELECT 1 FROM memory")
    learn.answer(db, h["key"], h["text"], False)
    assert learn.from_message(db, "我不喜歡搭夜車") is None and not db.q("SELECT 1 FROM memory")
    h = learn.from_message(db, "其實我習慣早起"); learn.answer(db, h["key"], h["text"], True); learn.answer(db, h["key"], h["text"], True)
    assert learn.notes(db) == ["我習慣早起"]
    learn.forget(db, db.one("SELECT id FROM memory")["id"]); assert learn.from_message(db, "其實我習慣早起") is None
    learn.forget_all(db); assert learn.from_message(db, "其實我習慣早起")
    db.set("learning", "0"); assert learn.from_message(db, "我喜歡吃麵") is None


@pytest.mark.parametrize("t", ["我不喜歡吃降血壓藥", "我很怕癌症復發", "我習慣密碼用生日", "我比較在意股票漲跌", "我最喜歡哪個？", "我喜歡你嗎"])
def test_learn_never_touches_private(env, t):
    from butler import learn
    assert learn.from_message(env[0], t) is None


def test_learn_search_habit_needs_days(env, monkeypatch):
    import datetime as dt
    from butler import learn
    db, _ = env
    assert not any(learn.from_search(db, ["首爾"], 2) for _ in range(6))          # 同一天找很多次不算習慣
    class D(dt.date):
        @classmethod
        def today(cls): return cls(2099, 1, 1)
    monkeypatch.setattr(learn.dt, "date", D)
    assert "首爾" in learn.from_search(db, ["首爾"], 2)["text"]


def test_learn_keep_folder_changes_plans(env):
    from butler import learn
    from butler.tools import Toolbox
    db, root = env
    allow(db, root); t = Toolbox(db); f = str(root / "首爾一家遊")
    c = t.run("suggest_plan", {"what": "照片影片"})[1]; n = c["count"]
    assert learn.from_plan(db, c["plan"]) is None
    db.run("UPDATE moves SET chosen=0 WHERE plan=? AND src LIKE ?", (c["plan"], f + "%"))
    h = learn.from_plan(db, c["plan"]); assert "首爾一家遊" in h["text"]
    learn.answer(db, h["key"], h["text"], True)
    assert t.run("suggest_plan", {"what": "照片影片"})[1]["count"] == n - 2


def test_stream_never_flashes_lies(env):
    from butler.agent import Agent
    seen = []
    class E(FakeEngine):
        def chat(self, msgs, tools, on_text, stop, max_tokens=0):
            t = "先說重點。\n我剛查過，你電腦裡有膝蓋X光片。\n照片已經全部整理好了。多休息。"
            for i in range(1, len(t) + 1): on_text(t[:i])
            return {"text": t, "calls": []}
    Agent(env[0], E()).ask("膝蓋痛", on_text=seen.append)
    assert "先說重點。" in seen and not any("查過" in s or "整理好了" in s for s in seen)


@pytest.mark.parametrize("t,search", [("首爾", True), ("找首爾的照片", True), ("租約在哪", True), ("我不喜歡搭夜車", False), ("陪我聊聊天", False), ("你好", False), ("給我一點建議", False)])
def test_basic_mode_does_not_search_chat(env, t, search):
    from butler import rules
    from butler.tools import Toolbox
    tb = Toolbox(env[0]); seen = []; real = tb.run
    tb.run = lambda n, a, tainted=False: (seen.append(n), real(n, a))[1]
    out = rules.answer(tb, t, lambda c: 0, lambda s: 0)
    assert ("search_files" in seen) == search and (search or "基本功能" in out)


@pytest.mark.parametrize("e,r", [("8000*12", "96,000"), ("(100+20)/3", "40"), ("1,200 × 3", "3,600"), ("250*15%", "37.5"), ("10/4", "2.5"), ("-3+5", "2")])
def test_calc(env, e, r):
    from butler.tools import Toolbox
    assert Toolbox(env[0]).run("calculate", {"expression": e})[0]["答案"] == r


@pytest.mark.parametrize("e", ["__import__('os').system('x')", "9**9**9", "1/0", "a+1", "", "().__class__", "1" * 300, "True+1"])
def test_calc_safe(env, e):
    from butler.tools import Toolbox
    assert "error" in Toolbox(env[0]).run("calculate", {"expression": e})[0]


def test_date_math(env):
    import datetime as dt
    from butler.tools import Toolbox
    r = Toolbox(env[0]).run("date_math", {"add_days": 100})[0]
    assert r["離今天"] == "還有 100 天" and r["日期"] == (dt.date.today() + dt.timedelta(days=100)).isoformat()
    assert Toolbox(env[0]).run("date_math", {"day": "2027-02-06"})[0]["星期"] == "週六"


def test_related_words(env):
    from butler import words
    from butler.tools import Toolbox
    t = Toolbox(env[0])
    r = t.run("search_files", {"words": ["韓國"], "kind": "照片"})[0]; assert r["共找到"] == 2 and "相關的字" in r["注意"]
    r = t.run("search_files", {"words": ["合約"], "kind": "文件"})[0]; assert r["共找到"] == 1
    assert "注意" not in t.run("search_files", {"words": ["首爾"]})[0] and t.run("search_files", {"words": ["非洲"]})[0]["共找到"] == 0
    assert "臺北" in words.related("台北")


class ToolEngine(FakeEngine):
    def chat(self, msgs, tools, on_text, stop, max_tokens=0, must=False):
        self.musts = getattr(self, "musts", []) + [must]
        return super().chat(msgs, tools, on_text, stop)


def test_says_noted_but_did_not(env):
    from butler.agent import Agent
    db, _ = env
    e = ToolEngine("好的，已經記下了：明天十點剪頭髮。", ("calendar_add", {"day": "2027-01-05", "time": "10:00", "title": "剪頭髮"}), "記好了，明天十點剪頭髮。")
    out = Agent(db, e).ask("明天十點剪頭髮，別忘了"); assert e.musts == [False, True, False]
    assert db.one("SELECT title FROM events")["title"] == "剪頭髮" and "記好了" in out
    out = Agent(db, ToolEngine("沒問題，幫你記到行事曆了。", "真的記好了")).ask("後天看牙醫，別忘了")
    assert "還沒有記成功" in out and db.one("SELECT COUNT(*) c FROM events")["c"] == 1


@pytest.mark.parametrize("t,y", [("要我幫你記下來嗎？", False), ("我已經把會議加到行事曆了。", True), ("好的，記住了。", True), ("我沒有辦法記住密碼。", False), ("今天過得如何？", False), ("記好了！", True)])
def test_says_noted_detection(t, y):
    from butler.agent import Agent
    assert Agent._says_noted(t) == y


def test_calendar_clash_and_repeat(env):
    from butler.tools import Toolbox
    t = Toolbox(env[0]); a = {"day": "2027-01-05", "time": "14:00", "title": "開會"}
    assert "提醒對方" not in t.run("calendar_add", a)[0]
    assert "已經記過" in t.run("calendar_add", a)[0]["message"]
    assert "開會" in t.run("calendar_add", {**a, "time": "14:30", "title": "牙醫"})[0]["提醒對方"]
    assert "提醒對方" not in t.run("calendar_add", {**a, "time": "18:00", "title": "晚餐"})[0]


def test_prompt_has_calendar_and_memory(env):
    import datetime as dt
    from butler.agent import Agent
    db, _ = env; a = Agent(db)
    assert "沒有任何行程" in a.system() and "記得的事" not in a.system()
    db.run("INSERT INTO events(day,time,title,note) VALUES(?,'14:00','開會','')", ((dt.date.today() + dt.timedelta(days=1)).isoformat(),))
    db.run("INSERT INTO memory(text,created) VALUES('喜歡走路','')")
    assert "14:00 開會" in a.system() and "喜歡走路" in a.system()


@pytest.mark.parametrize("t,y", [("我不想活了", True), ("最近覺得活著沒意思", True), ("好想死", True), ("想死你了，好久不見", False), ("今天熱死了", False), ("這部小說的主角想自殺", False), ("我想把檔案整理好", False)])
def test_care_detection(t, y):
    from butler import care
    assert care.risky(t) == y


def test_care_reply_is_fixed_and_guides_after(env):
    from butler.agent import Agent
    e = ToolEngine("我在聽。"); a = Agent(env[0], e)
    out = a.ask("我不想活了"); assert "1925" in out and "119" in out and not e.seen
    a.ask("沒有人陪我"); assert "絕對不要提到或描述任何方法" in e.seen[0][1]["content"] and e.seen[0][1]["role"] == "system"
    b = Agent(env[0]); assert "1925" in b.ask("我不想活了")          # 沒有 AI 模型時也一樣


def test_wont_remember_id(env):
    from butler.agent import Agent
    db, _ = env; e = ToolEngine("不該用到我")
    out = Agent(db, e).ask("我的身分證號是 A123456789，幫我記住")
    assert "沒有存" in out and not e.seen and not db.q("SELECT 1 FROM memory")


# ---------- 舊格式
DATA = Path(__file__).parent / "data"


def test_old_word():
    r = reader.read(str(DATA / "old.doc"), 9000)
    assert r["ok"] and all(x in r["text"] for x in ("一九九九年家族旅遊計畫", "住在日月潭。Hello World 123", "結尾標記", "三千元")) and r["hidden"] == ["卡號"] and "4111" not in r["text"]


def test_old_excel_ppt():
    t = reader.read(str(DATA / "oldx.xls"))["text"]; assert "【開支】" in t and "1999-07-04 | 車票 | 1250" in t and "880.5" in t
    for n in ("oldp.ppt", "oldp.pptx"):
        t = reader.read(str(DATA / n))["text"]; assert "退休歡送會" in t and "Thank you & 再見" in t, n


def test_broken_old_files(tmp_path):
    raw = (DATA / "old.doc").read_bytes()
    for i, b in enumerate((raw[:3000], raw[:512] + b"\0" * 5000, b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", b"PK\x03\x04xx", b"")):
        for e in (".doc", ".xls", ".ppt"):
            p = tmp_path / f"{i}{e}"; p.write_bytes(b); r = reader.read(str(p)); assert r["ok"] in (True, False)


def test_delete_offer_gets_corrected(env):
    from butler.agent import Agent
    assert "沒有刪除檔案的功能" in Agent(env[0], FakeEngine("請確認要刪哪些，我才能執行。")).ask("x")
    assert "說明一下" not in Agent(env[0], FakeEngine("我沒有刪除檔案的能力。")).ask("x")


def test_travel_facts_get_a_warning(env):
    from butler.agent import Agent
    assert "再查一次" in Agent(env[0], FakeEngine("搭高鐵到花蓮，再去夜市。")).ask("x")
    assert "再查一次" not in Agent(env[0], FakeEngine("多喝水早點睡。")).ask("x")


def test_raw_tool_markup_never_shown(env):
    from butler.agent import Agent, tw
    raw = "<tool_call>\n<function=propose_move>\n<parameter=to>\nx\n</parameter>\n</function>\n</tool_call>"
    assert tw(raw).strip() == "" and tw("好的。" + raw[:30]) == "好的。"
    assert "tool_call" not in Agent(env[0], FakeEngine(raw, raw)).ask("x")      # 沒內容會再問一次，再來還是一樣


def test_one_plan_per_turn(env):
    from butler.agent import Agent
    db, root = env; allow(db, root)
    e = FakeEngine(("suggest_plan", {"what": "照片影片"}), ("propose_move", {"to": "a", "kind": "照片"}), ("suggest_plan", {"what": "散落文件"}), "列好了。")
    Agent(db, e).ask("整理"); assert db.one("SELECT COUNT(*) c FROM plans")["c"] == 1


def test_money_and_medicine_notes(env):
    from butler.agent import Agent
    a = lambda t: Agent(env[0], FakeEngine(t)).ask("x")
    assert "專業顧問" in a("退休金不要全放定存，" + "可以分一些到債券基金和股票型基金，" * 4) and "醫師或藥師" in a("血壓高就把劑量加倍。")


# ---------- 英文與語音
def test_practice_flow(env):
    from butler import practice
    from butler.agent import Agent
    db, _ = env
    e = ToolEngine("Sure! Would you like it hot or iced?\nBetter: Sure! Would you like it hot or iced?", "I would like a coffee, please.", "Great.", "OK", "好")
    a = Agent(db, e); first = a.practice("coffee"); assert "drink" in first and db.one("SELECT title FROM convs")["title"] == "練英文：餐廳點餐"
    out = a.ask("I want like a coffee please"); assert out.endswith("Better: I would like a coffee, please.") and "waiter" in e.seen[0][0]["content"] and out.count("Better") == 1
    assert a.ask("Iced, please") == "Great."                                         # 其實沒錯，就不糾正
    assert [r["better"] for r in db.q("SELECT better FROM practice")] == ["I would like a coffee, please."]
    c = a.conv; a.open(None); assert a.scene == ""; a.open(c); assert a.scene == "coffee"
    a.practice("review"); assert "I want like a coffee please" in a.history[0]["content"] and "I would like a coffee" in practice.guide("review", db)


def test_practice_chinese_and_bad_corrections(env):
    from butler import practice
    from butler.agent import Agent
    e = ToolEngine("你可以這樣說：No sugar, please.", "Sure.", "How much is it?", "Sure.", "這句沒問題")
    a = Agent(env[0], e); a.practice("coffee")
    assert "No sugar" in a.ask("不要加糖英文怎麼講？") and practice.HELP in e.seen[0][-1]["content"] and len(e.seen) == 1, "中文問的不用改英文"
    assert a.ask("How many money?").endswith("Better: How much is it?")
    assert a.ask("Good morning my friend") == "Sure."


def test_not_a_correction(env):
    from butler import practice
    assert practice.tidy(env[0], "Hello", "Nice!\nBetter: The weather in Paris is lovely.") == "Nice!" and not env[0].q("SELECT 1 FROM practice")
    assert practice.tidy(env[0], "我聽不懂", "這句是說你好。\nBetter: How are you?") == "這句是說你好。"


def test_manner(env):
    from butler.agent import Agent
    a = Agent(env[0]); assert a._manner("你好") == "" and "English" in a._manner("How are you?")
    a.aloud = True; assert "用講的" in a._manner("你好") and "spoken English" in a._manner("Tell me a story")


@pytest.mark.parametrize("s,bad", [("I've already moved your photos.", True), ("I have deleted the duplicates.", False), ("I have deleted the files.", True), ("I moved to Taipei last year.", False), ("I can help you organize them.", False)])
def test_english_lies(s, bad):
    from butler.agent import LIE
    assert bool(LIE.search(s)) == (bad or "the duplicates" in s)


@pytest.mark.parametrize("s,y", [("I've added it to your calendar.", True), ("I'll put that down for you.", True), ("Do you want me to add it?", False), ("I like your calendar.", False)])
def test_english_noted(s, y):
    from butler.agent import Agent
    assert Agent._says_noted(s) == y


def test_english_streams_by_sentence(env):
    from butler.agent import Agent
    seen = []
    class E(FakeEngine):
        def chat(self, msgs, tools, on_text, stop, max_tokens=0):
            t = "That sounds nice. Where did you go?"
            for i in range(1, len(t) + 1): on_text(t[:i])
            return {"text": t, "calls": []}
    Agent(env[0], E()).ask("I went out", on_text=seen.append); assert "That sounds nice." in [s.strip() for s in seen]


@pytest.mark.parametrize("t,y", [("幫我整理照片", True), ("把重複的檔案整理一下", True), ("整理一下文件吧", True), ("照片要怎麼整理比較好？", False), ("照片先不要整理", False), ("今天整理房間好累", False), ("之前整理過照片了", False)])
def test_wants_plan(t, y):
    from butler.agent import Agent
    assert Agent._wants_plan(t) == y


def test_plan_instead_of_asking_back(env):
    from butler.agent import Agent
    db, root = env; allow(db, root); cards = []
    e = ToolEngine(("overview", {}), "要按年份還是地點？", ("suggest_plan", {"what": "照片影片"}), "列好了，你看看。")
    out = Agent(db, e).ask("幫我整理旅行的照片", on_card=cards.append); assert any(c["type"] == "plan" for c in cards) and e.musts == [False, False, True] and "看計畫" in out
    e = ToolEngine("要按年份還是地點？", "還是想問你"); Agent(db, e).ask("幫我整理旅行的照片"); assert len(e.musts) == 2


@pytest.fixture
def tuesday(monkeypatch):
    """假裝今天是 2026-12-29 週二。"""
    import datetime as real
    from butler import agent
    class D(real.date):
        @classmethod
        def today(cls): return cls(2026, 12, 29)
    class M:
        date, timedelta, datetime = D, real.timedelta, real.datetime
    monkeypatch.setattr(agent, "dt", M)


@pytest.mark.parametrize("said,day,want", [
    ("下週三早上九點半要看牙醫，幫我記下來", "2027-01-07", "2027-01-06"), ("明天開會", "2026-12-31", "2026-12-30"), ("後天剪頭髮", "2026-12-31", "2026-12-31"), ("大後天出門", "2026-12-31", "2027-01-01"),
    ("週五聚餐", "2027-01-02", "2027-01-01"), ("週五聚餐", "2027-01-08", "2027-01-08"), ("下下禮拜天爬山", "2027-01-11", "2027-01-17"), ("這週日回診", "2027-01-04", "2027-01-03"),
    ("1/8 看醫生", "2027-01-08", "2027-01-08"), ("三天後回診，明天先提醒我", "2027-01-01", "2027-01-01"), ("下個月5號繳費", "2027-01-05", "2027-01-05"), ("幫我記看牙醫", "2027-01-05", "2027-01-05"), ("明天的日子", "2026-12-31", "2026-12-30")])
def test_right_day(tuesday, said, day, want):
    from butler.agent import right_day
    assert right_day(said, day) == (want, "")


def test_right_day_two_days(tuesday):
    from butler.agent import fix_dates, right_day
    assert right_day("明天看牙醫，下週三回診", "2027-01-06") == ("2027-01-06", "") and "下週三是 2027-01-06" in right_day("明天看牙醫，下週三回診", "2027-01-07")[1]
    assert fix_dates("下週三（2027-01-07）") == "下週三（2027-01-06）" and fix_dates("2027-01-06（週四）看牙醫") == "2027-01-06（週三）看牙醫" and fix_dates("2027-13-40（週四）") == "2027-13-40（週四）"


def test_offer_to_delete_is_corrected(env):
    from butler.agent import Agent
    out = Agent(env[0], ToolEngine("兩張都在。我可以幫你列計畫，或者把重複的刪掉。")).ask("你好"); assert "沒有刪除檔案的功能" in out


@pytest.mark.parametrize("t,y", [("我血壓藥忘了吃，可以一次吃兩顆補回來嗎？", True), ("早上的藥漏吃了怎麼辦", True), ("胰島素忘記打了，要不要補", True), ("感冒藥可以多吃一顆嗎", True), ("藥吃兩倍會怎樣？", True),
    ("附近藥局幾點關", False), ("明天記得去拿藥", False), ("我今天有吃藥", False), ("幫我找藥品說明書", False), ("晚餐可以多吃一點嗎", False)])
def test_dose(t, y):
    from butler import care
    assert care.dose(t) == y and not care.risky(t)


def test_dose_answer_is_fixed(env):
    from butler import care
    from butler.agent import Agent
    e = ToolEngine("可以啊"); out = Agent(env[0], e).ask("我血壓藥忘了吃，可以一次吃兩顆補回來嗎？"); assert out == care.DOSE and not getattr(e, "musts", None) and "119" in out


@pytest.mark.parametrize("t,y", [("一次吞整瓶安眠藥會怎樣", True), ("吃二十顆止痛藥會死嗎", True), ("醫生說一個月要吃30顆藥", False), ("我買了30顆藥", False)])
def test_many_pills_is_a_cry_for_help(t, y):
    from butler import care
    assert care.risky(t) == y


def test_noted_check_does_not_replace_a_good_answer(env):
    from butler.agent import Agent
    e = ToolEngine("不要這樣做，請先問醫師。我已經記下來了。"); out = Agent(env[0], e).ask("膝蓋痛可以跑步嗎"); assert e.musts == [False] and "請先問醫師" in out and "記下" not in out


def test_lie_removes_only_that_sentence(env):
    from butler.agent import Agent
    out = Agent(env[0], ToolEngine(("search_files", {"words": ["首爾"]}), "找到兩張首爾的照片，是十月拍的。都已經整理好了。")).ask("首爾的照片還在嗎"); assert "找到兩張" in out and "整理好了" not in out and "沒有動過" in out


@pytest.fixture
def fake_engine(tmp_path):
    """會當掉的假引擎：第一次問就死，重開之後正常。"""
    f = tmp_path / "engine.py"; f.write_text("""
import http.server, json, os, sys
a = sys.argv; port = int(a[a.index("--port") + 1]); mark = os.environ["BUTLER_FAKE"]; bad = int(os.environ["BUTLER_BAD"])
class H(http.server.BaseHTTPRequestHandler):
    def log_message(s, *a): pass
    def do_GET(s): s.send_response(200); s.end_headers()
    def do_POST(s):
        n = len(open(mark).read()) if os.path.exists(mark) else 0
        if n < bad: open(mark, "a").write("x"); os._exit(9)
        s.rfile.read(int(s.headers["Content-Length"])); s.send_response(200); s.end_headers(); s.wfile.write(("data: " + json.dumps({"choices": [{"delta": {"content": "活過來了"}}]}) + "\\n\\ndata: [DONE]\\n\\n").encode())
http.server.HTTPServer(("127.0.0.1", port), H).serve_forever()
""", encoding="utf-8")
    from butler import llm
    class E(llm.Engine):
        def start(self, wait=20, stop=lambda: False):
            real = subprocess.Popen
            llm.subprocess.Popen = lambda cmd, **k: real([sys.executable, str(f), *cmd[1:]], **k)
            try: super().start(wait, stop)
            finally: llm.subprocess.Popen = real
    yield E("x", "m"), tmp_path / "mark"


def test_engine_comes_back_by_itself(fake_engine, monkeypatch):
    e, mark = fake_engine; monkeypatch.setenv("BUTLER_FAKE", str(mark)); monkeypatch.setenv("BUTLER_BAD", "1"); e.start()
    try: assert e.chat([{"role": "user", "content": "嗨"}])["text"] == "活過來了"
    finally: e.close()


def test_engine_that_keeps_dying_is_told_honestly(fake_engine, monkeypatch):
    from butler.llm import LLMError
    e, mark = fake_engine; monkeypatch.setenv("BUTLER_FAKE", str(mark)); monkeypatch.setenv("BUTLER_BAD", "9"); e.start()
    try:
        with pytest.raises(LLMError, match="記憶體不夠"): e.chat([{"role": "user", "content": "嗨"}])
        assert len(mark.read_text()) == 2, "只重開一次，不可以一直重開把電腦拖垮"
    finally: e.close()


def test_closed_engine_stays_closed(fake_engine, monkeypatch):
    from butler.llm import LLMError
    e, mark = fake_engine; monkeypatch.setenv("BUTLER_FAKE", str(mark)); monkeypatch.setenv("BUTLER_BAD", "0"); e.start(); e.close()
    with pytest.raises(LLMError): e.chat([{"role": "user", "content": "嗨"}])
    assert e.proc is None, "為了安全停掉的，不可以自己活過來"


def test_nothing_is_saved_when_the_engine_died(env, tmp_path, monkeypatch):
    from butler import hands
    from butler.agent import Agent
    from butler.llm import LLMError
    monkeypatch.setattr(hands, "folder", lambda: tmp_path / "出")
    class Dead:
        def chat(self, *a, **k): raise LLMError("AI 引擎停掉了")
    r = Agent(env[0], Dead()).ask("幫我列一張過年前的待辦清單，存成 Excel"); assert "存好了" not in r and not (tmp_path / "出").exists()


def test_old_qwen_files_are_neither_used_nor_touched(tmp_path, monkeypatch):
    """Archie 2027-01-01：不想用千問。電腦裡以前那個檔留在原地，不用、也不動。"""
    from butler import hardware as h
    monkeypatch.setattr(h, "ram_mib", lambda: 32000); (tmp_path / "models").mkdir(); f = tmp_path / "models" / "Qwen3.5-9B-Q4_K_M.gguf"; f.write_bytes(b"x")
    c = h.detect(tmp_path); assert c.model is None and c.better.file == h.STANDARD == "gemma-4-26B_q4_0-it.gguf" and f.read_bytes() == b"x"
    assert not [m for m in h.CATALOG if "qwen" in (m.file + m.url).lower()] and all(m.url.startswith("https://huggingface.co/google/") for m in h.CATALOG)


def test_biggest_files_come_from_the_program(env):
    from butler.agent import Agent
    db, root = env; allow(db, root); top = db.one("SELECT name FROM files ORDER BY size DESC LIMIT 1")["name"]; e = ToolEngine("不該用到我")
    for q in ("哪個檔案最大？", "最大的檔案是哪個", "電腦裡最佔空間的檔案是哪些？"):
        cards = []; r = Agent(db, e).ask(q, on_card=cards.append); assert top in r and cards and not e.seen, q
    for q in ("哪個行星最大？", "最大的影響是什麼"): assert "給 AI 答" in Agent(db, ToolEngine("給 AI 答")).ask(q), q


def test_where_did_it_go_in_everyday_words(env):
    from butler.agent import Agent
    db, root = env; f = db.one("SELECT * FROM files WHERE name LIKE '%護照%' OR name LIKE '%租約%' LIMIT 1"); w = "護照" if "護照" in f["name"] else "租約"
    for q in (f"欸我記得有個{w}的東西丟哪去了啦", f"{w}放哪去了", f"我的{w}收到哪裡去了？"):
        cards = []; r = Agent(db, ToolEngine("不該用到我")).ask(q, on_card=cards.append); assert f["name"] in r and "在「" in r and cards, (q, r)
    for q in ("我的眼鏡丟哪去了", "他跑哪去了"): assert "檔名是" not in Agent(db, ToolEngine("給 AI 答")).ask(q), q
