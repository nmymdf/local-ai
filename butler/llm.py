"""跟本機 AI 引擎（llama.cpp 的 llama-server）說話。只連 127.0.0.1，每次開啟都換一把新的鑰匙。"""
from __future__ import annotations
import hashlib
import http.client
import json
import os
import re
import secrets
import socket
import subprocess
import threading
import time

from .hardware import ram_mib


class LLMError(Exception):
    pass


_AGAIN = re.compile(r"(.{6,80}?)\1{3,}\Z", re.S)


def going_round(text) -> int:
    """小模型有時會卡住，同樣幾行一直重複。發現了就回傳要切掉的位置，沒有就回傳 -1。"""
    at, seen, run, first = 0, set(), [], []
    for s in text.split("\n")[:-1]:                        # 只看已經寫完的行
        c = [x.strip() for x in re.split(r"[|｜]", s.strip().strip("|｜"))]
        if len(c) > 1 and c[0]:                            # 表格一直列同一樣東西（防水袋、防水袋、防水袋……）
            first = [*first, at] if first and c[0] == last else [at]
            last = c[0]
            if len(first) >= 3 and not re.search(r"\d", c[0]):
                return first[1]
        k = re.sub(r"^\s*(?:\d+[.、)]|[・•\-*])\s*|\s", "", s)
        if len(k) >= 4 and not re.fullmatch(r"[-|:｜]+", k):
            if k in seen:
                run.append(at)
                if len(run) >= 3:                          # 連續三行都是前面寫過的
                    return run[0]
            else:
                run = []
                seen.add(k)
        at += len(s) + 1
    m = _AGAIN.search(text[-500:])
    return max(0, len(text) - 500) + m.start() + len(m[1]) if m and re.search(r"\w", m[1]) else -1


class Gone(LLMError):
    """引擎整個斷掉了（多半是記憶體不夠，被系統關掉）。"""


class Engine:
    def __init__(self, exe=None, model=None, port=None, key=None, ctx=8192, extra=(), keep=None):
        self.exe, self.model, self.port, self.ctx, self.extra = exe, model, port, ctx, list(extra)
        self.key = key or secrets.token_hex(24)
        self.proc = self.voice = None
        self.log: list[str] = []
        self.again = 0.0                    # 上次自動重開的時間
        self.keep = str(keep) if keep else None            # 「固定說明已經讀過」存在哪個資料夾
        self.early, self.turn, self.busy = None, 0, threading.Lock()     # 趁空檔先讀的那一次

    def start(self, wait=180, stop=lambda: False):
        if self.exe:
            s = socket.create_server(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
            s.close()
            env = {k: v for k, v in os.environ.items() if not k.upper().endswith("_PROXY") and not k.startswith(("HF_", "LLAMA_ARG"))}
            env["LLAMA_API_KEY"] = self.key       # 鑰匙不放在命令列，免得別的程式看到
            cmd = [self.exe, "-m", self.model, "--host", "127.0.0.1", "--port", str(self.port), "-c", str(self.ctx),
                   "--parallel", "1", "--jinja", "--offline", "--no-webui", "--cache-ram", "3072" if ram_mib() >= 24 * 1024 else "1536", *self.extra]
            # 換去做別的事再回來聊，讀過的留著就不用重讀。Gemma 4 26B 一份要 1.2 GB，留不下兩份的話，回來要多等一分多鐘（2027-01-01 量過）
            if self.keep:                          # 引擎會換到這個資料夾裡工作，程式和模型的位置要先寫完整才找得到
                cmd[0], cmd[2] = (os.path.abspath(p) if os.path.exists(p) else p for p in (self.exe, self.model))
            if self.keep:                          # 用相對位置：資料夾名稱有中文時，引擎不一定認得
                cmd += ["--slot-save-path", "./"]
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=self.keep,
                                         creationflags=0x08000000 if os.name == "nt" else 0)
            threading.Thread(target=self._drain, daemon=True).start()
        end = time.time() + wait
        while time.time() < end:
            if stop() or (self.proc and self.proc.poll() is not None):
                raise LLMError("AI 引擎沒有啟動成功：" + (f"代碼 {self.proc.poll()}　" if self.proc else "") + "\n".join([x for x in self.log if "error" in x.lower()][-3:] or self.log[-3:])[-500:])
            if self.ready():
                return
            time.sleep(0.5)
        raise LLMError("AI 引擎太久沒有回應")

    def _drain(self):
        for line in self.proc.stdout:
            self.log.append(line.decode("utf-8", "replace").rstrip())
            del self.log[:-200]

    def ready(self):
        try:
            c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
            c.request("GET", "/v1/models", headers={"Authorization": "Bearer " + self.key})
            ok = c.getresponse().status == 200
            c.close()
            return ok
        except OSError:
            return False

    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None

    # ---------------------------------------------------------------- 說話（只有做聲音的模型用得到）
    def speak(self, body) -> bytes:
        """回傳一段 wav。cut() 可以中途切斷。"""
        self.voice = c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=120)
        try:
            c.request("POST", "/tts", json.dumps(body).encode(), {"Content-Type": "application/json", "Authorization": "Bearer " + self.key})
            r = c.getresponse()
            data = r.read()
            if r.status != 200:
                raise LLMError(f"AI 引擎回報錯誤 {r.status}")
            return data
        except (OSError, http.client.HTTPException) as e:
            raise LLMError("AI 引擎沒有回應") from e
        finally:
            c.close()

    def cut(self):
        """把說話的連線切斷，引擎就不會再算下去。"""
        try:
            self.voice.sock.shutdown(socket.SHUT_RDWR)
        except (AttributeError, OSError):
            pass

    # ---------------------------------------------------------------- 少等一點
    def _post(self, path, body, conn=None):
        c = conn or http.client.HTTPConnection("127.0.0.1", self.port, timeout=600)
        try:
            c.request("POST", path, json.dumps(body, ensure_ascii=False).encode(), {"Content-Type": "application/json", "Authorization": "Bearer " + self.key})
            r = c.getresponse()
            data = r.read()
            if r.status != 200:
                raise LLMError(f"AI 引擎回報錯誤 {r.status}")
            return json.loads(data)
        except (OSError, ValueError, http.client.HTTPException) as e:
            raise LLMError("AI 引擎沒有回應") from e
        finally:
            c.close()

    def opening(self, fixed, tools, old="") -> str:
        """固定的說明（每次都一樣、沒有個人資料）只讀一次，讀完的結果存在本機，下次打開直接拿來用。
        old：上次存的是哪一份。回傳這次的，存不成就回傳空字串。做不到也沒關係，只是第一句要等久一點。"""
        if not self.keep:
            return ""
        file, mark = "opening.bin", "@@這裡以後每天不一樣@@"
        at = os.path.join(self.keep, file)
        try:
            p = self._post("/apply-template", {"messages": [{"role": "system", "content": fixed}, {"role": "system", "content": mark}, {"role": "user", "content": "你好"}],
                                               "tools": tools, "chat_template_kwargs": {"enable_thinking": False}})["prompt"]
            if p.count(mark) != 1:
                return ""
            p = p[:p.index(mark)]
            me = lambda x: "{0.st_size}|{0.st_mtime_ns}".format(os.stat(x))       # 換了模型或引擎就要重讀
            sig = hashlib.sha256("\n".join([p, str(self.model), me(self.model), me(self.exe), str(self.ctx)]).encode()).hexdigest()
            if old.startswith(sig + "|") and os.path.isfile(at) and old == f"{sig}|{me(at)}":
                try:
                    self._post("/slots/0?action=restore", {"filename": file})
                    return old
                except LLMError:
                    pass
            self._post("/completion", {"prompt": p, "n_predict": 0, "cache_prompt": True})
            self._post("/slots/0?action=save", {"filename": file})
            return f"{sig}|{me(at)}"
        except (LLMError, OSError, KeyError, TypeError):
            return ""

    def ahead(self, messages, tools, turn=None):
        """他還在看回答的時候，先把這次聊過的讀好，下一句就只要讀他新打的字。他一開口就停下來讓路。"""
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=600)
        with self.busy:
            if turn not in (None, self.turn):                # 還沒開始讀，他就又說話了
                return
            try:
                c.connect()
            except OSError:
                return
            self.early = c
        try:
            self._post("/v1/chat/completions", {"model": "local", "messages": messages, **({"tools": tools} if tools else {}), "max_tokens": 1,
                                                "chat_template_kwargs": {"enable_thinking": False}}, c)
        except (LLMError, AttributeError):
            pass
        finally:
            with self.busy:
                if self.early is c:
                    self.early = None

    def hush(self):
        with self.busy:
            c, self.early, self.turn = self.early, None, self.turn + 1
        if c and (s := c.sock):
            try:
                s.shutdown(socket.SHUT_RDWR)
                if os.name == "nt":                    # Windows 上只說「不聽了」還會繼續等，要真的掛斷
                    socket.close(s.detach())
            except OSError:
                pass

    def chat(self, messages, tools=None, on_text=lambda t: None, stop=lambda: False, max_tokens=700, must=False, temperature=0.3, form=None):
        """引擎斷了就自己重開一次再問；短時間內又斷，就不再重開，老實說原因。"""
        self.hush()
        ask = lambda: self._chat(messages, tools, on_text, stop, max_tokens, must, temperature, form)
        try:
            return ask()
        except Gone:
            for _ in range(20):                          # 斷線比「程式已結束」早一點點知道
                if self.proc is None or self.proc.poll() is not None:
                    break
                time.sleep(0.1)
            if not self.exe or self.proc is None or self.proc.poll() is None or stop() or time.time() - self.again < 120:
                raise
            self.again = time.time()
            self.start(stop=stop)
            return ask()

    def _chat(self, messages, tools=None, on_text=lambda t: None, stop=lambda: False, max_tokens=700, must=False, temperature=0.3, form=None):
        """回傳 {"text":..., "calls":[{"id","name","args"}]}。on_text 會一直收到目前為止的整段文字。"""
        body = {"model": "local", "messages": messages, "stream": True, "temperature": temperature, "top_p": 0.9,
                "max_tokens": max_tokens, "chat_template_kwargs": {"enable_thinking": False}}
        if tools:
            body["tools"] = tools
            if must:
                body["tool_choice"] = "required"
        if form:                                                # 只准照這個格式寫（JSON），由引擎把關
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "form", "strict": True, "schema": form}}
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=600)
        text, calls, cut = "", {}, False
        try:
            c.request("POST", "/v1/chat/completions", json.dumps(body, ensure_ascii=False).encode(),
                      {"Content-Type": "application/json", "Authorization": "Bearer " + self.key})
            r = c.getresponse()
            if r.status != 200:
                raise LLMError(f"AI 引擎回報錯誤 {r.status}：{r.read(300).decode('utf-8', 'replace')}")
            for raw in r:
                if stop():
                    break
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                ch = json.loads(data).get("choices") or []
                if not ch:
                    continue
                d = ch[0].get("delta") or {}
                cut |= ch[0].get("finish_reason") == "length"
                if d.get("content"):
                    text += d["content"]
                    if not form and len(text) > 60 and (n := going_round(text)) >= 0:
                        text = text[:n].rstrip()
                        on_text(text)
                        break                              # 斷線，引擎就會停下來
                    on_text(text)
                for t in d.get("tool_calls") or []:
                    x = calls.setdefault(t.get("index", 0), {"id": "", "name": "", "args": ""})
                    x["id"] = t.get("id") or x["id"]
                    f = t.get("function") or {}
                    x["name"] += f.get("name") or ""
                    x["args"] += f.get("arguments") or ""
        except (OSError, http.client.HTTPException) as e:
            raise Gone("AI 引擎停掉了，可能是電腦記憶體不夠。關掉一些程式再試，或重開小管家") from e
        finally:
            c.close()
        out = []
        for i, x in sorted(calls.items()):
            try:
                a = json.loads(x["args"] or "{}")
            except ValueError:
                a = None
            out.append({"id": x["id"] or f"c{i}", "name": x["name"], "args": a, "raw": x["args"] or "{}"})
        if cut and not form and not out and (n := max(text.rfind(x) for x in "。！？\n")) > len(text) * 0.5:
            text = text[:n + 1].rstrip()                   # 太長被切斷：收在最後一個完整的句子或整行
        return {"text": text, "calls": out, "cut": cut}
