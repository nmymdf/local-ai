"""依副檔名和檔名分類。固定規則，結果每次都一樣。"""
from __future__ import annotations
import os
import re

KINDS = {
    "照片": ".jpg .jpeg .heic .heif .png .gif .bmp .tif .tiff .webp .raw .cr2 .cr3 .nef .arw .dng .orf .rw2",
    "影片": ".mp4 .mov .avi .mkv .wmv .m4v .mts .m2ts .mpg .mpeg .3gp .flv .vob .webm .rmvb .insv",
    "音樂": ".mp3 .wav .flac .m4a .aac .ogg .wma .aiff .mid .ape",
    "文件": ".doc .docx .odt .rtf .txt .md .pages .wps .tex .epub .mobi .azw3",
    "試算表": ".xls .xlsx .xlsm .csv .ods .numbers",
    "簡報": ".ppt .pptx .pps .ppsx .odp .key",
    "PDF": ".pdf",
    "信件": ".pst .ost .eml .msg .mbox .dbx",
    "壓縮檔": ".zip .rar .7z .tar .gz .bz2 .xz .cab",
    "安裝程式": ".exe .msi .apk .iso .img .dmg .appx .msix",
    "設計檔": ".psd .ai .eps .svg .indd .cdr .dwg .dxf .sketch .xd .blend .skp",
    "程式碼": ".py .js .ts .html .htm .css .java .kt .c .cpp .h .cs .php .sql .json .xml .yml .yaml .bat .cmd .ps1 .sh .ino",
    "字型": ".ttf .otf .ttc .woff .woff2",
    "字幕歌詞": ".srt .lrc .ass .vtt",
    "捷徑": ".lnk .url",
}
EXT = {e: k for k, v in KINDS.items() for e in v.split()}

_SHOT = re.compile(r"screenshot|screen shot|螢幕擷取|螢幕截圖|屏幕截图|截圖|snipaste|擷取", re.I)
IMPORTANT = [
    ("證件", r"護照|身分證|身份證|駕照|戶口|戶籍|健保卡|台胞證|passport|出生證明|結婚證"),
    ("財產", r"權狀|地契|房契|土地|遺囑|信託|存摺|股票|股權|對帳單|定存"),
    ("合約", r"合約|契約|契約書|租約|contract|agreement|同意書"),
    ("保險", r"保單|保險|insurance|理賠"),
    ("稅務", r"報稅|所得稅|扣繳|稅單|tax|發票"),
    ("醫療", r"病歷|診斷|檢查報告|體檢|健檢|處方"),
    ("學歷工作", r"畢業證|學位|成績單|履歷|在職證明|resume"),
]
_IMP = [(n, re.compile(p, re.I)) for n, p in IMPORTANT]
_IMP_EXT = {".pst": "舊信箱", ".ost": "舊信箱", ".kdbx": "密碼庫", ".pfx": "憑證", ".p12": "憑證", ".jks": "金鑰"}
_DOCLIKE = {"文件", "試算表", "簡報", "PDF", "照片", "壓縮檔", "其他"}


def kind_of(name: str) -> str:
    ext = os.path.splitext(name)[1].lower()
    k = EXT.get(ext, "其他")
    if k == "照片" and _SHOT.search(name):
        return "截圖"
    return k


def importance(name: str, kind: str) -> str:
    ext = os.path.splitext(name)[1].lower()
    if ext in _IMP_EXT:
        return _IMP_EXT[ext]
    if kind in _DOCLIKE:
        for label, rx in _IMP:
            if rx.search(name):
                return label
    return ""


_GENERIC = re.compile(
    r"^(\d{3}[a-z_]{5}|\d{3}media|dcim|camera( roll)?|img|image|images|photo|photos|picture|pictures|pic|video|videos|movie|movies|"
    r"download|downloads|desktop|documents?|backup|temp|tmp|misc|new folder.*|untitled.*|copy.*|"
    r"新增資料夾.*|新建文件夹.*|照片|相片|圖片|图片|影片|視頻|桌面|文件|下載|備份|備份.*|其他|雜項|未分類|手機|手機備份|手機照片|相機|相簿|"
    r"資料|資料夾|[a-z]|\d{1,3}|[\s_.\-]*)$", re.I)
_DATEONLY = re.compile(r"^[\d\s._\-年月日]+$")


def meaningful_folder(name: str) -> bool:
    """這個資料夾名稱是不是人取的、有意義的（例如「首爾一家遊」）。是的話要保留。"""
    n = name.strip()
    return bool(n) and not _GENERIC.match(n) and not _DATEONLY.match(n)
