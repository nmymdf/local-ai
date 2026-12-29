"""Windows 防火牆：擋住小管家和 AI 引擎所有對外連線（本機 127.0.0.1 不受影響）。
建立規則需要系統管理員同意，所以會跳出 Windows 的確認視窗，由使用者自己按。"""
from __future__ import annotations
import os
import subprocess

RULE = "LocalButler-Block"


def rule_names(exes) -> list[tuple[str, str]]:
    return [(f"{RULE}-{os.path.splitext(os.path.basename(e))[0]}-{d}", d) for e in exes for d in ("out", "in")]


# 一定要用 realpath：防火牆不認得 C:＼Users＼RUNNER~1 這種短路徑，會加不成功
def commands(exes) -> list[list[str]]:
    cmds = []
    for e in exes:
        for d in ("out", "in"):
            name = f"{RULE}-{os.path.splitext(os.path.basename(e))[0]}-{d}"
            cmds.append(["netsh", "advfirewall", "firewall", "delete", "rule", f"name={name}"])
            cmds.append(["netsh", "advfirewall", "firewall", "add", "rule", f"name={name}", f"dir={d}",
                         "action=block", f"program={os.path.realpath(e)}", "enable=yes", "profile=any"])
    return cmds


def status(exes) -> bool | None:
    """True=每個程式都確認擋住；False=有缺；None=無法檢查。
    不能只看規則名稱：程式換了資料夾，舊規則還在，但其實擋不到新的位置，所以一定要核對路徑。"""
    if os.name != "nt":
        return None
    if not exes:
        return False
    for e in exes:
        want = os.path.normcase(os.path.realpath(e))
        for name, _ in rule_names([e]):
            r = subprocess.run(["netsh", "advfirewall", "firewall", "show", "rule", f"name={name}", "verbose"],
                               capture_output=True, creationflags=0x08000000)
            if r.returncode or want not in os.path.normcase(r.stdout.decode("oem", "replace")):
                return False
    return True


def install(exes, script_dir) -> bool:
    if os.name != "nt":
        return False
    import ctypes
    path = os.path.join(script_dir, "firewall.cmd")
    with open(path, "w", encoding="utf-8") as f:
        f.write("@echo off\r\nchcp 65001 >nul\r\n")
        for c in commands(exes):
            f.write(subprocess.list2cmdline(c) + "\r\n")
    return ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", f'/c "{path}"', None, 0) > 32
