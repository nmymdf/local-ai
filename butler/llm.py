"""跟本機 AI 引擎（llama.cpp 的 llama-server）說話。只連 127.0.0.1，每次開啟都換一把新的鑰匙。"""
from __future__ import annotations
import http.client
import json
import os
import secrets
import socket
import subprocess
import threading
import time


class LLMError(Exception):
    pass


class Engine:
    def __init__(self, exe=None, model=None, port=None, key=None, ctx=8192, extra=()):
        self.exe, self.model, self.port, self.ctx, self.extra = exe, model, port, ctx, list(extra)
        self.key = key or secrets.token_hex(24)
        self.proc = None
        self.log: list[str] = []

    def start(self, wait=180, stop=lambda: False):
        if self.exe:
            s = socket.create_server(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
            s.close()
            env = {k: v for k, v in os.environ.items() if not k.upper().endswith("_PROXY") and not k.startswith(("HF_", "LLAMA_ARG"))}
            env["LLAMA_API_KEY"] = self.key       # 鑰匙不放在命令列，免得別的程式看到
            cmd = [self.exe, "-m", self.model, "--host", "127.0.0.1", "--port", str(self.port), "-c", str(self.ctx),
                   "--parallel", "1", "--jinja", "--offline", "--no-webui", *self.extra]
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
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

    def chat(self, messages, tools=None, on_text=lambda t: None, stop=lambda: False, max_tokens=700, must=False):
        """回傳 {"text":..., "calls":[{"id","name","args"}]}。on_text 會一直收到目前為止的整段文字。"""
        body = {"model": "local", "messages": messages, "stream": True, "temperature": 0.3, "top_p": 0.9,
                "max_tokens": max_tokens, "chat_template_kwargs": {"enable_thinking": False}}
        if tools:
            body["tools"] = tools
            if must:
                body["tool_choice"] = "required"
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=600)
        text, calls = "", {}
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
                if d.get("content"):
                    text += d["content"]
                    on_text(text)
                for t in d.get("tool_calls") or []:
                    x = calls.setdefault(t.get("index", 0), {"id": "", "name": "", "args": ""})
                    x["id"] = t.get("id") or x["id"]
                    f = t.get("function") or {}
                    x["name"] += f.get("name") or ""
                    x["args"] += f.get("arguments") or ""
        except (OSError, http.client.HTTPException) as e:
            raise LLMError(f"跟 AI 引擎斷線了（{type(e).__name__}）") from e
        finally:
            c.close()
        out = []
        for i, x in sorted(calls.items()):
            try:
                a = json.loads(x["args"] or "{}")
            except ValueError:
                a = None
            out.append({"id": x["id"] or f"c{i}", "name": x["name"], "args": a, "raw": x["args"] or "{}"})
        return {"text": text, "calls": out}
