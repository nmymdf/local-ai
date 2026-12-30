"""提醒的畫面：行事曆兩欄、聊天裡設提醒、右下角跳出來的卡片。用法：python tests/shots_remind.py 輸出資料夾"""
import os,sys,tempfile,datetime as dt; os.environ["QT_QPA_PLATFORM"]="offscreen"; 
from pathlib import Path; sys.path[:0]=[str(Path(__file__).parents[1])]; OUT=Path(sys.argv[1]); OUT.mkdir(parents=True,exist_ok=True)
from PySide6.QtWidgets import QApplication; from PySide6.QtGui import QPixmap, QPainter, QColor
from butler.db import DB; from butler.ui.app import Main; from butler.ui.nudge import Nudge; from butler.ui import theme
app=QApplication([]); app.setStyle("Fusion"); T=dt.date.today(); D=lambda n:(T+dt.timedelta(days=n)).isoformat()
def pump(n=20):
    import time
    for _ in range(n): app.processEvents(); time.sleep(.01)
for dark in (True,False):
    theme.is_dark=lambda d=dark: d
    db=DB(Path(tempfile.mkdtemp())/"x.db"); db.set("name","Archie")
    for r in ((D(-1),"08:00","吃藥","","準時","day"),(D(1),"14:00","看牙醫","帶健保卡","1 小時前",""),(D(9),"","保險到期","","一週前",""),(D(3),"10:00","跟老同學吃飯","","",""),("2026-10-31","20:00","記帳","","準時","month")): db.run("INSERT INTO events(day,time,title,note,remind,every,made) VALUES(?,?,?,?,?,?,'2026-01-01 00:00')",r)
    w=Main(db,Path(tempfile.mkdtemp()),None); w.apply_theme(dark); w.resize(1360,860); w.show(); w.go(3); pump(); k="dark" if dark else "light"
    w.grab().save(str(OUT/f"提醒_行事曆_{k}.png")); w.resize(1180,760); pump(); w.grab().save(str(OUT/f"提醒_行事曆_{k}_小視窗.png")); w.resize(1360,860); w.go(0); pump()
    w.ask.setPlainText("明天早上八點提醒我倒垃圾"); w.say(); pump(60); w.grab().save(str(OUT/f"提醒_聊天_{k}.png"))
    n=Nudge(db); n.check(dt.datetime.combine(T+dt.timedelta(days=1),dt.time(13,0))); pump(); g=n.grab(); o=QPixmap(g.width()+60,g.height()+60); o.fill(QColor("#355c7d")); p=QPainter(o); p.drawPixmap(30,30,g); p.end(); o.save(str(OUT/f"提醒_右下角_{k}.png")); w.quitting=True; w.close()
