"""盤點第九批：照片、影片和硬碟，用很隨便的說法問。用法和 day2 一樣：python tests/ai/day9.py llama-server 模型.gguf [照片,硬碟]"""
import os, sys, tempfile, time; from pathlib import Path; sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[2]), str(Path(__file__).parents[1])]
import day2
from make_mess import photo
from butler import inside, scan
from butler.db import DB


def disk():
    d = Path(tempfile.mkdtemp()); r = d / "碟"
    for i in range(8): photo(r / "2024 京都" / f"DSC_{i:04}.jpg", f"2024:04:{3 + i // 4:02} 10:{i:02}:00", (i * 9, 90, 40))
    for i in range(5): photo(r / "2018 花蓮 家族旅行" / f"IMG_{i:04}.jpg", f"2018:08:{10 + i} 09:00:00", (20, i * 30, 90))
    for i in range(3): photo(r / "手機備份" / f"DSC_{i:04}.jpg", f"2024:04:03 10:{i:02}:00", (i * 9, 90, 40))
    for i in range(4): photo(r / "媽媽八十大壽" / f"P{i}.jpg", f"2022:11:20 12:{i:02}:00", (i * 40, 20, 20))
    photo(r / "相機" / "中秋烤肉.jpg", "2025:10:06 19:00:00", (9, 9, 99)); photo(r / "相機" / "IMG_9001.jpg", "2025:10:06 19:30:00", (9, 99, 99)); photo(r / "相機" / "IMG_9100.jpg", "2026:12:28 08:00:00", (99, 9, 99))
    for n, k in (("影片/孫子學走路.mp4", 900), ("影片/花蓮 賞鯨.mov", 2500), ("下載/setup_old.exe", 300), ("下載/電影 大備份.mkv", 6000), ("文件/遺囑 草稿.docx", 30), ("文件/房屋權狀.pdf", 50)):
        (r / n).parent.mkdir(parents=True, exist_ok=True); (r / n).write_bytes(os.urandom(k * 1024))
    db = DB(d / "x.db"); db.set("name", "Archie"); db.set("standby", "0"); scan.scan(db, r); scan.hash_duplicates(db); inside.build(db); db.run("UPDATE roots SET can_move=1"); return db


day2.CASES = {
 "照片": (disk, [["去年中秋拍的照片有嗎"], ["我最近拍的照片"], ["媽媽生日那次的照片在哪"], ["花蓮的照片跟影片"], ["找孫子的影片", "打開"], ["京都拍了幾天"], ["我去過哪些地方玩？"], ["2018 那次是跟誰去的？"]]),
 "硬碟": (disk, [["硬碟快滿了怎麼辦", "最大的是哪幾個？", "那個電影可以刪嗎"], ["有沒有一樣的檔案"], ["房屋權狀在哪裡"], ["哪些東西比較重要，要先備份？"], ["上個月新增了什麼檔案"], ["下載資料夾裡有什麼？"], ["幫我把照片照年份分好"]]),
}
if __name__ == "__main__": day2.main()
