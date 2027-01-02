"""顏色跟著 Windows 深色／淺色；字大。"""
from pathlib import Path
from PySide6.QtGui import QGuiApplication
from PySide6.QtCore import Qt

DARK = dict(bg="#17191d", side="#111316", card="#22252b", line="#383c45", text="#f1f1ee", sub="#a9adb5", gold="#e3b858",
            goldink="#1b1508", me="#2c3a52", ok="#6fcf97", bad="#ff8a80", hover="#2d3139")
LIGHT = dict(bg="#f7f6f2", side="#ecebe5", card="#ffffff", line="#d3d0c6", text="#1f2126", sub="#5b5f68", gold="#96690a",
             goldink="#ffffff", me="#dfe8f6", ok="#1c7a45", bad="#b3261e", hover="#e3e1d9")


def is_dark():
    return QGuiApplication.styleHints().colorScheme() != Qt.ColorScheme.Light


def colors(dark=None):
    return DARK if (is_dark() if dark is None else dark) else LIGHT


CHECK = (Path(__file__).parent / "assets" / "check.svg").as_posix()


def qss(c, pt=15):
    return f"""
* {{ font-family:'Microsoft JhengHei UI','Noto Sans CJK TC','Noto Sans TC',sans-serif; font-size:{pt}pt; color:{c['text']}; }}
QWidget#root, QScrollArea, QWidget#page, QStackedWidget {{ background:{c['bg']}; border:none; }}
QFrame#top {{ background:{c['side']}; border-bottom:1px solid {c['line']}; }}
QFrame#side {{ background:{c['side']}; border-right:1px solid {c['line']}; }}
QLabel {{ background:transparent; }}
QLabel#title {{ font-size:{pt + 5}pt; font-weight:600; }}
QLabel#h {{ font-size:{pt + 3}pt; font-weight:600; }}
QLabel#tiny {{ color:{c['sub']}; font-size:{pt - 3}pt; }}
QLabel#sub {{ color:{c['sub']}; }}
QLabel#author {{ color:{c['gold']}; font-style:italic; font-size:{pt - 1}pt; }}
QLabel#ver {{ color:{c['sub']}; font-size:{pt - 1}pt; }}
QLabel#ok {{ color:{c['ok']}; }} QLabel#bad {{ color:{c['bad']}; }}
QLabel#big {{ font-size:{pt + 9}pt; font-weight:600; }}
QFrame#card {{ background:{c['card']}; border:1px solid {c['line']}; border-radius:12px; }}
QFrame#mail {{ background:{c['card']}; border:1px solid {c['line']}; border-radius:12px; }}
QFrame#mail:hover, QFrame#mail:focus {{ border-color:{c['gold']}; }}
QLabel#strong {{ font-weight:600; }}
QLabel#gold {{ color:{c['gold']}; font-weight:600; }}
QLabel#draft {{ background:{c['bg']}; border:1px solid {c['line']}; border-radius:9px; padding:12px 14px; }}
QPushButton#tab {{ padding:7px 15px; }}
QPushButton#tab:checked {{ background:{c['gold']}; color:{c['goldink']}; border-color:{c['gold']}; font-weight:600; }}
QCheckBox::indicator {{ width:24px; height:24px; border:2px solid {c['sub']}; border-radius:6px; background:{c['bg']}; }}
QCheckBox::indicator:checked {{ background:{c['gold']}; border-color:{c['gold']}; image:url({CHECK}); }}
QCheckBox:focus::indicator {{ border-color:{c['gold']}; }}
QLineEdit#in {{ background:{c['card']}; border:1px solid {c['line']}; border-radius:9px; padding:9px 12px; }}
QLineEdit#in:focus {{ border:2px solid {c['gold']}; }}
QFrame#me {{ background:{c['me']}; border-radius:14px; }}
QPushButton {{ background:{c['card']}; border:1px solid {c['line']}; border-radius:9px; padding:8px 18px; min-height:28px; }}
QPushButton:hover {{ background:{c['hover']}; }}
QPushButton:focus {{ border:2px solid {c['gold']}; }}
QPushButton:disabled {{ color:{c['sub']}; }}
QPushButton#main {{ background:{c['gold']}; color:{c['goldink']}; border:none; font-weight:600; }}
QPushButton#nav {{ background:transparent; border:none; text-align:left; padding:8px 14px; border-radius:9px; color:{c['sub']}; }}
QPushButton#quiet {{ background:transparent; border:none; color:{c['sub']}; padding:4px 10px; }}
QPushButton#quiet:hover {{ color:{c['text']}; background:{c['hover']}; }}
QFrame#line {{ background:{c['line']}; border:none; }}
QListWidget#convs {{ background:transparent; border:none; outline:none; }}
QListWidget#convs::item {{ padding:9px 12px; border-radius:9px; }}
QListWidget#convs::item:hover {{ background:{c['hover']}; }}
QListWidget#convs::item:selected {{ background:{c['hover']}; color:{c['gold']}; }}
QPushButton#nav:hover {{ background:{c['hover']}; }}
QPushButton#nav:checked {{ background:{c['hover']}; color:{c['gold']}; font-weight:600; }}
QPlainTextEdit#ask {{ background:{c['card']}; border:1px solid {c['line']}; border-radius:12px; padding:10px 14px; }}
QPlainTextEdit#ask:focus {{ border:2px solid {c['gold']}; }}
QTableWidget {{ background:{c['card']}; border:1px solid {c['line']}; border-radius:10px; gridline-color:{c['line']}; selection-background-color:{c['hover']}; selection-color:{c['text']}; }}
QTableWidget::item {{ padding:0 10px; }}
QTableWidget::indicator {{ width:24px; height:24px; border:2px solid {c['sub']}; border-radius:6px; background:{c['bg']}; }}
QTableWidget::indicator:checked {{ background:{c['gold']}; border-color:{c['gold']}; image:url({CHECK}); }}
QHeaderView, QHeaderView::section {{ background:{c['side']}; border:none; }}
QHeaderView::section {{ padding:9px 10px; border-bottom:1px solid {c['line']}; color:{c['sub']}; }}
QTableWidget QLineEdit, QTableWidget QComboBox {{ background:{c['bg']}; border:2px solid {c['gold']}; padding:0 8px; }}
QProgressBar {{ background:{c['side']}; border:none; border-radius:5px; height:10px; text-align:center; }}
QProgressBar::chunk {{ background:{c['gold']}; border-radius:5px; }}
QScrollBar:vertical {{ background:transparent; width:14px; }} QScrollBar::handle:vertical {{ background:{c['line']}; border-radius:6px; min-height:40px; }}
QScrollBar:horizontal {{ background:transparent; height:14px; }} QScrollBar::handle:horizontal {{ background:{c['line']}; border-radius:6px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width:0; height:0; }} QScrollBar::add-page, QScrollBar::sub-page {{ background:transparent; }}
"""


def plain(t) -> str:
    """Windows 的小視窗和滑鼠提示會自己把文字當網頁。信件主旨若藏著「去別台電腦抓圖」的標籤，一顯示就會連出去，所以先拆掉。"""
    return str(t or "").replace("<", "＜")
