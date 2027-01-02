"""盤點：帶著他做事。用法和 day2 一樣。大多由程式回答，信的草稿由模型寫。"""
import datetime as dt, sys, tempfile; from pathlib import Path; sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[2]), str(Path(__file__).parents[1])]
import day2
from butler import inside, post, scan
from butler.db import DB
T = dt.date.today(); D = lambda n: T + dt.timedelta(days=n); zh = lambda n: f"{D(n).year} 年 {D(n).month} 月 {D(n).day} 日"
FILES = {"帳單/水費 1月.txt": f"水費通知單\n應繳金額 820 元\n繳費期限 {zh(1)}", "帳單/停車費.txt": f"停車費繳費單\n應繳金額 3,600 元\n繳款期限：{zh(-3)}", "家裡/租約.txt": f"房屋租賃契約\n租期：{zh(-340)} 起至 {zh(25)} 止\n每月租金 19,000 元\n退租應於 14 日前通知",
         "家裡/汽車保單.txt": f"汽車保險單\n強制險\n保險期間至 {zh(12)} 中午 12 時\n保費 6,240 元", "食譜/蘿蔔糕.txt": "蘿蔔一條，在來米粉 300 克", "家裡/舊電費.txt": f"電費通知單\n應繳金額 900 元\n繳費期限 {zh(-200)}"}


def home(mail=True, files=True):
    d = Path(tempfile.mkdtemp()); r = d / "碟"; r.mkdir()
    for n, t in (FILES if files else {}).items(): (r / n).parent.mkdir(parents=True, exist_ok=True); (r / n).write_text(t, encoding="utf-8")
    db = DB(d / "x.db"); db.set("name", "Archie"); db.set("standby", "0"); scan.scan(db, r); inside.build(db)
    db.run("INSERT INTO events(day,time,title,note,remind,every,made) VALUES(?,?,?,'','準時','','')", (T.isoformat(), "23:50", "跟老同學吃飯")); db.run("INSERT INTO events(day,time,title,note,remind,every,made) VALUES(?,?,?,'','準時','day','')", (T.isoformat(), "08:00", "吃藥"))
    from butler.book import Book; Book(db).hear("待辦加上：換浴室燈泡、整理護照影本"); return db


day2.CASES = {"帶著做": (home, [["我現在該做什麼", "為什麼先做這個", "繳好了", "後面還有哪些", "做好了", "下一件", "好", "好", "明天再做"], ["早安", "好", "下一件", "下一件"], ["我是不是忘了什麼"], ["事情好多 不知道從哪開始"]]),
              "沒事": (lambda: day2_empty(), [["我現在該做什麼"], ["下一步呢"]])}


def day2_empty(): import know; return know.empty()


if __name__ == "__main__": day2.main()
