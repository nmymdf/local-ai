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


_KEY = r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy"


def _read():
    """直接讀 Windows 的防火牆設定：（防火牆是不是都開著, 小管家的規則）。"""
    import winreg
    rules, on = [], True
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _KEY + r"\FirewallRules") as k:
        for i in range(winreg.QueryInfoKey(k)[1]):
            v = str(winreg.EnumValue(k, i)[1])
            if RULE in v:
                rules.append(parse(v))
    for p in ("StandardProfile", "PublicProfile", "DomainProfile"):
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _KEY + "\\" + p) as k:
            on &= winreg.QueryValueEx(k, "EnableFirewall")[0] == 1
    return on, rules


def parse(line) -> dict:
    return {a.lower(): b for a, _, b in (x.partition("=") for x in line.split("|")) if b}


def covered(exes, rules) -> bool:
    """每個程式的進、出兩個方向，都要有一條「封鎖、啟用中、位置正確」的規則。
    不能只看規則名稱：程式換了資料夾，舊規則還在，但其實擋不到新的位置。"""
    have = {(os.path.normcase(os.path.expandvars(r.get("app", ""))), r.get("dir", "").lower()) for r in rules
            if r.get("action", "").lower() == "block" and r.get("active", "").lower() == "true" and "profile" not in r}
    return bool(exes) and all((os.path.normcase(os.path.realpath(e)), d) in have for e in exes for d in ("out", "in"))


def status(exes) -> bool | None:
    """True=每個程式都確認擋住；False=有缺；None=無法檢查。不確定就不說安全。"""
    if os.name != "nt":
        return None
    try:
        on, rules = _read()
    except OSError:
        return None
    return on and covered(exes, rules)


def write_script(exes, folder) -> str:
    path = os.path.join(folder, "firewall.cmd")
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("@echo off\r\nchcp 65001 >nul\r\n")
        for c in commands(exes):
            f.write(subprocess.list2cmdline(c).replace("%", "%%") + "\r\n")
    return path


def install(exes, script_dir) -> bool:
    if os.name != "nt" or not exes:
        return False
    import ctypes
    return ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", f'/c "{write_script(exes, script_dir)}"', None, 0) > 32
