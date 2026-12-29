# 兩支程式放在同一個資料夾、共用零件：LocalButler.exe（小管家，不上網）和 LocalMailman.exe（收信員，只連信箱）
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules, copy_metadata
datas = [("butler/ui/assets", "butler/ui/assets"), ("butler/assets", "butler/assets"), *collect_data_files("opencc")]
binaries, hidden = [], ["sqlcipher3.dbapi2", "olefile", "xlrd"]
for p in ("qwen_tts", "sherpa_onnx", "_sounddevice_data", "pillow_heif", "rapidocr", "onnxruntime", "pypdfium2", "pypdfium2_raw"):
    d, b, h = collect_all(p); datas += d; binaries += b; hidden += h
for p in "transformers torch tqdm regex requests packaging filelock numpy tokenizers huggingface-hub safetensors accelerate pyyaml".split():
    datas += copy_metadata(p)
for p in "einops transformers.models.auto transformers.models.mimi transformers.models.qwen2 transformers.models.qwen3 transformers.models.whisper transformers.generation".split():
    hidden += collect_submodules(p)
a = Analysis(["main.py"], datas=datas, binaries=binaries, hiddenimports=hidden, excludes=["gradio", "tensorflow", "matplotlib", "mailman", "imaplib", "smtplib"])
m = Analysis(["mailman_main.py"], datas=[("butler/ui/assets", "butler/ui/assets")], excludes=["torch", "transformers", "numpy", "scipy", "PIL", "gradio", "tensorflow", "matplotlib", "smtplib", "sqlite3"])
exe = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name="LocalButler", console=False)
man = EXE(PYZ(m.pure), m.scripts, [], exclude_binaries=True, name="LocalMailman", console=False)
COLLECT(exe, man, a.binaries, a.datas, m.binaries, m.datas, name="LocalButler")
