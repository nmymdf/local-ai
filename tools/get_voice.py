"""打包測試用：下載官方語音檔並核對指紋後安裝。小管家本身不下載，是使用者用瀏覽器抓。"""
import sys, tempfile, urllib.request, shutil
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from butler import voice as v
for p in v.missing(sys.argv[1]):
    f = Path(tempfile.mkdtemp()) / p.file
    with urllib.request.urlopen(p.url) as a, open(f, "wb") as b: shutil.copyfileobj(a, b, 1 << 20)
    v.install(f, p, sys.argv[1]); f.unlink(); print("好了", p.title)
assert not v.missing(sys.argv[1])
