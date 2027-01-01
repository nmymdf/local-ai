# AI 測速：單獨一支，和小管家的打包分開
a = Analysis(["speed_main.py"], datas=[("butler/ui/assets", "butler/ui/assets")],
             excludes=["torch", "transformers", "numpy", "scipy", "PIL", "sqlite3", "sqlcipher3", "tkinter", "matplotlib", "mailman", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtPdf"])
exe = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name="AI測速", console=False)
COLLECT(exe, a.binaries, a.datas, name="AI測速")
