"""測速小程式：找模型、量時間、說明文字。"""
import http.server, json, os, sys, threading, time
from pathlib import Path
import pytest
from speedtest import finder, measure as M

N = 4096


def gguf(p, size=N, head=b"GGUF"):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(head + b"\0" * (size - 4))
    return p


def test_the_one_shared_model():
    assert finder.MODEL.file == "Qwen3.5-9B-Q4_K_M.gguf" and finder.SIZE >> 20 == finder.MODEL.mib


def test_wrong_files_are_refused(tmp_path):
    assert not finder.wrong(gguf(tmp_path / "a.gguf"), N)
    assert "大小" in finder.wrong(gguf(tmp_path / "b.gguf", 100), N)
    assert "壞" in finder.wrong(gguf(tmp_path / "c.gguf", head=b"XXXX"), N)
    assert ".gguf" in finder.wrong(gguf(tmp_path / "d.bin"), N)
    assert "打不開" in finder.wrong(tmp_path / "no.gguf", N)


def test_finds_it_in_the_usual_places_even_renamed(tmp_path):
    gguf(tmp_path / "Downloads" / "half.gguf", 50)
    want = gguf(tmp_path / "Downloads" / "Qwen3.5-9B-Q4_K_M (1).gguf")
    assert finder.search([tmp_path / "沒有這裡", tmp_path / "Downloads"], size=N) == want


def test_never_looks_through_the_disk(tmp_path, monkeypatch):
    """Archie 12/30：不要翻整台電腦的檔案。"""
    gguf(tmp_path / "Downloads" / "別的資料夾" / "m.gguf")
    assert finder.search([tmp_path, tmp_path / "Downloads"], size=N) is None
    where = finder.places(tmp_path / "app", tmp_path / "Downloads")
    assert tmp_path / "Downloads" in where and len(where) <= 8 and all(len(p.parts) > 2 for p in where)
    s = Path(finder.__file__).read_text(encoding="utf-8")
    assert not any(x in s for x in ("GetLogicalDrives", "os.walk", "rglob", "scandir"))


def test_searching_changes_nothing(tmp_path):
    p = gguf(tmp_path / "a" / "m.gguf")
    was = (p.stat().st_mtime_ns, p.read_bytes())
    finder.search([tmp_path / "a"], size=N)
    assert (p.stat().st_mtime_ns, p.read_bytes()) == was and len(list(tmp_path.rglob("*"))) == 2


def test_reads_nvidia_numbers():
    assert M.parse_smi("NVIDIA GeForce GTX 1050 Ti, 4096, 512, 581.42\n") == [dict(name="NVIDIA GeForce GTX 1050 Ti", total=4096, used=512, driver="581.42")]
    assert M.parse_smi("N/A\n") == []


def test_reads_what_the_engine_says():
    log = ["I load_tensors: offloaded 12/33 layers to GPU", "I load_tensors:      Vulkan0 model buffer size =  1900.50 MiB",
           "I load_tensors:  Vulkan_Host model buffer size =  3000.00 MiB", "I x:    Vulkan0 KV buffer size =   300.00 MiB", "I x:    Vulkan0 compute buffer size =   200.00 MiB"]
    assert M.from_log(log, "Vulkan0") == (2400, "12/33")


def result(**k):
    a = dict(pc=M.PC("NVIDIA GeForce GTX 1050 Ti", 4096, "Intel Core i7-8700", 32700, 21000, "581.42"), load=41.3, first_short=2.41, first_long=128.6,
             rate=6.25, tokens=4.1, chars=280, vram_used=3412, vram_model=2900, layers="12/33", on_gpu=True, engine="vulkan")
    return M.Result(**{**a, **k})


def test_words_are_plain_and_right():
    d = dict(M.rows(result()))
    assert d["載入模型"] == "41.3 秒" and d["第一個字（附一長段資料）"] == "2 分 8 秒" and d["寫字速度"] == "每秒 6.2 個字"
    assert d["用到的顯示卡記憶體"] == "3,412 MB，共 4,096 MB"
    assert M.summary(result()) == "寫 300 個字大約要 48.0 秒。"
    assert dict(M.rows(result(on_gpu=False)))["用到的顯示卡記憶體"] == "沒有用到"
    assert "約 2,900" in dict(M.rows(result(vram_used=0)))["用到的顯示卡記憶體"]


def test_copied_text_has_no_folder(tmp_path):
    t = M.report(result(note=["提醒"]), r"C:\Users\某人\Downloads\Qwen3.5-9B-Q4_K_M.gguf" if os.name == "nt" else "/home/某人/Qwen3.5-9B-Q4_K_M.gguf")
    assert "某人" not in t and "Qwen3.5-9B-Q4_K_M.gguf" in t and "作者：ArchieKUO" in t and t.endswith("提醒")


def serve(gap, first):
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_POST(self):
            b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert b["chat_template_kwargs"] == {"enable_thinking": False} and b["cache_prompt"] is False
            self.send_response(200); self.end_headers()
            time.sleep(first)
            for i in range(11):
                self.wfile.write(("data: " + json.dumps({"choices": [{"delta": {"content": "秋天"}}]}) + "\n\n").encode()); self.wfile.flush(); time.sleep(gap)
            self.wfile.write(b'data: {"choices":[],"timings":{"predicted_per_second":10.0}}\n\ndata: [DONE]\n\n')
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def test_times_are_true():
    s = serve(.05, .4)
    first, text, took, info = M.Meter(port=s.server_port).ask("x", 50)
    s.shutdown()
    assert .4 <= first < .7 and .5 <= took < .9 and text == "秋天" * 11 and info["predicted_per_second"] == 10


def test_stop_in_the_middle():
    s, got = serve(.05, 0), []
    with pytest.raises(M.Stopped):
        M.Meter(port=s.server_port).ask("x", 50, got.append, lambda: len(got) > 2)
    s.shutdown()
    assert len(got) == 3


def test_missing_engine_is_said_plainly(tmp_path):
    with pytest.raises(M.LLMError, match="解開"):
        M.Test(tmp_path, tmp_path / "m.gguf").run()


def test_program_writes_and_deletes_nothing():
    for f in Path(M.__file__).parent.glob("*.py"):
        s = f.read_text(encoding="utf-8")
        for bad in ("write_text", "write_bytes", "unlink", "rmtree", "os.remove", "os.rename", "shutil", '"w"', '"wb"', "urllib", "requests"):
            assert bad not in s, (f.name, bad)
