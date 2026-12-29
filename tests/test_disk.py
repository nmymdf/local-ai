"""老硬碟會遇到的怪事：壞檔名、壞日期、超長路徑、唯讀、被別的程式開著、硬碟沒插。在 Windows 上是真的試。"""
import os, shutil, stat, sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent.parent))
from butler import dates, guard, plans, scan
from butler.db import DB
WIN = os.name == "nt"


@pytest.fixture
def disk(tmp_path):
    r = tmp_path / "d"; r.mkdir(); (r / "信.txt").write_text("一", encoding="utf-8")
    db = DB(tmp_path / "x.db"); scan.scan(db, r); db.run("UPDATE roots SET can_move=1")
    return db, r


def go(db, *pairs):
    pid, bad = plans.create(db, "t", [plans.Move(str(a), str(b), "") for a, b in pairs])
    return pid, bad, plans.execute(db, pid, plans.approve(db, pid)) if pid else None


def test_broken_name_does_not_stop_the_scan(disk):
    db, r = disk
    if WIN: (r / "壞\ud800字.txt").write_bytes(b"1")
    else: open(os.path.join(os.fsencode(r), b"\xa4\xa4\xa4\xe5.txt"), "wb").close()
    (r / "後面").mkdir(); (r / "後面" / "好.txt").write_text("1")
    x = scan.scan(db, r)
    assert x["files"] == 2 and x["errors"] == 1 and db.one("SELECT why FROM unread")["why"] == "檔名有壞掉的字"


@pytest.mark.parametrize("t", [-5e9, 0, 2.6e11, 1e18])
def test_broken_dates(disk, t):
    db, r = disk
    assert dates.day(t) == "不詳" and dates.best_date("x.bin", "其他", t)[0] is None
    if abs(t) < 1e12:
        try: os.utime(r / "信.txt", (t, t))
        except OSError: return
        assert scan.scan(db, r)["files"] == 1


def test_backup_is_never_called_complete_when_something_was_not_read(disk, tmp_path, monkeypatch):
    db, r = disk
    (r / "鎖").mkdir(); (r / "鎖" / "帳.txt").write_text("1"); shutil.copytree(r, tmp_path / "b")
    real = os.scandir
    monkeypatch.setattr(os, "scandir", lambda p: (_ for _ in ()).throw(PermissionError()) if str(p) == str(r / "鎖") else real(p))
    scan.scan(db, r); scan.scan(db, tmp_path / "b")
    x = scan.compare(db, r, tmp_path / "b")
    assert [Path(p).name for p in x["unread"]] == ["鎖"]
    monkeypatch.undo(); scan.scan(db, r)
    x = scan.compare(db, r, tmp_path / "b"); assert not x["unread"] and x["same"] == 2
    n = [0]
    def stop(): n[0] += 1; return n[0] > 1
    with pytest.raises(scan.Stopped): scan.scan(db, r, stop=stop)
    with pytest.raises(scan.Stopped): scan.compare(db, r, tmp_path / "b")


def test_very_long_path_is_seen_but_never_moved(disk, tmp_path):
    db, r = disk
    deep = str(r)
    while len(deep) < 300: deep = os.path.join(deep, "很長的資料夾名稱" * 3)
    raw = "\\\\?\\" + deep if WIN else deep
    os.makedirs(raw); p = os.path.join(deep, "老照片.txt")
    with open(os.path.join(raw, "老照片.txt"), "wb") as f: f.write(b"123")
    x = scan.scan(db, r); row = db.one("SELECT * FROM files WHERE name='老照片.txt'")
    assert x == {"files": 2, "bytes": x["bytes"], "errors": 0, "locked_dirs": 0} and row["path"] == p and row["locked"] == "路徑太長"
    if WIN: assert scan.full_hash(p)
    assert go(db, (p, r / "短.txt"))[1][0][1] == "路徑太長"
    assert go(db, (r / "信.txt", os.path.join(deep, "信.txt")))[1][0][1] == "搬過去之後路徑會太長"


def test_read_only_file_moves_and_stays_read_only(disk):
    db, r = disk
    os.chmod(r / "信.txt", stat.S_IREAD)
    pid, _, x = go(db, (r / "信.txt", r / "新" / "信.txt"))
    assert x["done"] == 1 and not os.stat(r / "新" / "信.txt").st_mode & stat.S_IWUSR
    assert plans.undo(db, pid)["back"] == 1 and (r / "信.txt").exists()
    os.chmod(r / "信.txt", stat.S_IREAD | stat.S_IWRITE)


@pytest.mark.skipif(not WIN, reason="只有 Windows 會鎖住開著的檔案")
def test_file_in_use(disk):
    db, r = disk
    with open(r / "信.txt", "rb"): pid, _, x = go(db, (r / "信.txt", r / "新" / "信.txt"))
    assert x["skipped"] == 1 and (r / "信.txt").exists() and "別的程式開著" in db.one("SELECT note FROM moves")["note"]


def test_same_file_twice_is_not_a_duplicate(disk):
    db, r = disk
    (r / "a.bin").write_bytes(b"x" * 99); os.link(r / "a.bin", r / "b.bin")
    scan.scan(db, r); scan.hash_duplicates(db)
    assert scan.duplicate_groups(db) == [] and scan.duplicate_total(db) == {"count": 0, "bytes": 0}
    (r / "c.bin").write_bytes(b"x" * 99); (r / "d.bin").write_bytes(b"x" * 99); scan.scan(db, r); scan.hash_duplicates(db)
    assert [len(g) for g in scan.duplicate_groups(db)] == [3] and scan.duplicate_total(db) == {"count": 2, "bytes": 198}


def test_crash_then_disk_unplugged_then_back(disk):
    db, r = disk
    src, dst = r / "信.txt", r / "新" / "信.txt"
    pid, _ = plans.create(db, "t", [plans.Move(str(src), str(dst), "")])
    db.run("UPDATE moves SET status='moving'"); db.run("UPDATE plans SET status='running'")
    dst.parent.mkdir(); os.rename(src, dst); away = r.with_name("拔掉"); os.rename(r, away)
    assert plans.recover(db) == 0 and db.one("SELECT status FROM moves")["status"] == "moving" and db.one("SELECT status FROM plans")["status"] == "running"
    os.rename(away, r)
    assert plans.recover(db) == 1 and db.one("SELECT status FROM moves")["status"] == "done"
    assert plans.undo(db, pid)["back"] == 1 and src.exists()
