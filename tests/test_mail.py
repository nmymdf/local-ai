import datetime as dt, imaplib, re, socket, sys
from email.message import EmailMessage
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent.parent)); sys.path.insert(0, str(Path(__file__).parent))
from fake_imap import FakeBox
from butler import letters as L
from mailman import box as B, onlyhost
ROOT = Path(__file__).parent.parent
T = dt.date(2026, 12, 29)
TRASH = '"[Gmail]/&V4NXPmh2-"'


def mk(frm, subject, text="", html="", mid="<1@x>", files=(), **h):
    m = EmailMessage(); m["From"], m["To"], m["Subject"], m["Message-ID"], m["Date"] = frm, "me@gmail.com", subject, mid, "Tue, 29 Dec 2026 09:00:00 +0800"
    for k, v in h.items(): m[k.replace("_", "-")] = v
    m.set_content(text or "請看網頁版")
    if html: m.add_alternative(html, subtype="html")
    for f in files: m.add_attachment(b"x", maintype="application", subtype="octet-stream", filename=f)
    return m.as_bytes(policy=m.policy.clone(linesep="\r\n"))


BULK = {"List_Unsubscribe": "<https://x.tw/u>"}
CASES = [
 # ---- 可疑
 ("可疑", mk("中華郵政 <service@post-tw.info>", "您的包裹無法配送", html='<p>請於24小時內點擊 <a href="http://post-tw.info/pay">https://www.post.gov.tw</a> 補繳運費，並輸入信用卡卡號</p>')),
 ("可疑", mk("國泰世華銀行 <cathay.bank.tw@gmail.com>", "帳戶異常通知", "您的帳戶已被凍結，請立即驗證。")),
 ("可疑", mk("PayPal <service@paypa1.com>", "Your account is limited", "Please verify your account within 24 hours")),
 ("可疑", mk("王小明 <a123@outlook.com>", "發票", "附件請查收", files=["發票.pdf.exe"])),
 ("可疑", mk("財政部國稅局 <info@tax-refund.top>", "退稅通知", "您有一筆退稅，請點 https://bit.ly/3abc 領取")),
 ("可疑", mk("投資老師 <vip@stock888.club>", "飆股名單", "老師帶你穩賺，加入群組請提供卡號")),
 ("可疑", mk("Netflix <billing@nflx-pay.com>", "Payment failed", html='<a href="http://185.12.3.4/login">Update</a> Your account will be suspended')),
 # ---- 正常的銀行信和提醒，不可以冤枉
 ("帳單和期限", mk("台灣電力公司 <ebill@taipower.com.tw>", "電費電子帳單", "本期應繳金額 1,234 元，繳費期限：115/01/15，請準時繳納。", Authentication_Results="mx.google.com; dkim=pass; spf=pass; dmarc=pass")),
 ("帳單和期限", mk("玉山銀行 <estatement@esunbank.com>", "信用卡電子帳單", "繳款截止日 2027/01/08。提醒您：本行不會要求您提供密碼或卡號。", Authentication_Results="mx; dmarc=pass", **BULK)),
 ("帳單和期限", mk("保險專員 <agent@life-ins.com.tw>", "保單續保通知", "您的汽車保險將於 1 月 20 日到期，請記得續保。")),
 ("帳單和期限", mk("GoDaddy <renewals@godaddy.com>", "Domain renewal notice", "Your domain expires on Jan 12, 2027. Invoice attached.")),
 # ---- 真人
 ("要處理", mk("陳大文 <chen@gmail.com>", "Re: 週末聚餐", "星期六六點方便嗎？麻煩回我一下", In_Reply_To="<0@x>")),
 ("要處理", mk("林小姐 <lin@company.com.tw>", "報價單", "您好，報價如附件，請確認後回覆。", files=["報價單.pdf"])),
 # ---- 廣告
 ("廣告", mk("momo購物網 <edm@momoshop.com.tw>", "週年慶限時下殺 3 折", "全館免運，優惠到期日 1/5，折價券送你", **BULK)),
 ("廣告", mk("旅行社 <news@travel.com.tw>", "春節早鳥優惠", "限時特價，取消訂閱請按這裡", **BULK)),
 # ---- 通知
 ("通知", mk("Google <no-reply@accounts.google.com>", "安全性快訊", "您的帳戶在新的裝置上登入", Authentication_Results="mx; dmarc=pass")),
 ("通知", mk("GitHub <notifications@github.com>", "Build passed", "All checks have passed", List_Id="<x.github.com>")),
]


@pytest.mark.parametrize("want,raw", CASES, ids=[f"{i}-{w}" for i, (w, _) in enumerate(CASES)])
def test_groups(want, raw):
    v = L.judge(L.read(raw), today=T); assert v.group == want and v.why, v


@pytest.mark.parametrize("t,want", [("繳費期限：115/01/15", ""), ("繳費期限：民國116年1月15日", "2027-01-15"), ("繳款截止日 2027/01/08", "2027-01-08"), ("將於 1 月 20 日到期", "2027-01-20"),
    ("請於 12/31 前繳納", "2026-12-31"), ("expires on Jan 12, 2027", "2027-01-12"), ("我們 12/31 要去爬山", ""), ("到期日請見附件", ""), ("繳費期限：13/45", ""), ("訂單編號 2027-01-0899 到期", "")])
def test_due(t, want):
    assert L.due(L.Letter(text=t), T) == want


def test_known_person():
    x = L.read(mk("chen@gmail.com", "照片", "給你看")); assert L.judge(x, today=T).group == "看不準" and L.judge(x, {"chen@gmail.com"}, T).group == "要處理"
    # 冒用認識的人的地址，一樣要抓
    x = L.read(mk("陳大文 <chen@gmail.com>", "急用", "幫我購買點數，把序號給我", Authentication_Results="mx; dmarc=fail")); assert L.judge(x, {"chen@gmail.com"}, T).group == "可疑"


def test_only_junk_can_be_suggested():
    assert set(L.JUNK) == {"廣告", "可疑"} and set(L.JUNK) <= set(L.GROUPS)


def test_secrets_are_masked():
    x = L.read(mk("a@b.com", "密碼：hunter2", "卡號 4111 1111 1111 1111 謝謝")); assert "4111" not in x.text and "hunter2" not in x.subject


def test_broken_mail_does_not_crash():
    import random; r = random.Random(3)
    good = CASES[0][1]
    for i in range(400):
        b = bytearray(good)
        for _ in range(r.randint(1, 40)): b[r.randrange(len(b))] = r.randrange(256)
        L.judge(L.read(bytes(b[:r.randrange(len(b))])), today=T)
    for b in (b"", b"\x00" * 50, b"Subject: =?big5?B?//8=?=\r\n\r\n\xff\xfe", "主旨: 你好\r\n\r\n內容".encode("big5"), b"Content-Type: text/plain; charset=nope\r\n\r\nhi"): L.judge(L.read(b), today=T)


def test_big5_and_hidden_text():
    x = L.read(b"From: a@b.tw\r\nSubject: =?big5?B?p0GmbqFB?=\r\nContent-Type: text/plain; charset=big5\r\n\r\n" + "麻煩回信，謝謝".encode("big5")); assert "你好" in x.subject and "麻煩回信" in x.text
    x = L.read(mk("a@b.com", "x", html="<p>帳\u200b號</p><script>alert(1)</script><style>p{}</style>")); assert "帳號" in L.read(mk("a@b.com", "x", "", "<p>帳\u200b號</p>")).text; assert "alert" not in x.text


# ---------------------------------------------------------------- 收信員
def plain(s): return lambda host: imaplib.IMAP4("127.0.0.1", s.port, timeout=10)


@pytest.fixture
def srv():
    s = FakeBox(); yield s; s.close()


def box(s, pw="app pass word"): return B.Box("imap.gmail.com", "a@gmail.com", pw, plain(s))


def test_fetch_and_not_marked_read(srv):
    for i in range(3): srv.add(mk("a@b.com", f"第{i}封", mid=f"<{i}@x>"))
    b = box(srv); v, it = b.new(); got = list(it); assert v == 77 and [L.read(m.raw).subject for m in got] == ["第0封", "第1封", "第2封"] and not srv.seen
    _, it = b.new(got[-1].uid, v); assert list(it) == [], "沒有新信就不該再拿一次最後一封"
    srv.add(mk("a@b.com", "新的", mid="<9@x>")); _, it = b.new(got[-1].uid, v); assert [L.read(m.raw).subject for m in it] == ["新的"]
    srv.validity = 78; _, it = b.new(got[-1].uid, v); assert len(list(it)) == 4; b.close()


def test_backlog_is_not_skipped(srv):
    for i in range(8): srv.add(mk("a@b.com", str(i), mid=f"<{i}@x>"))
    b = box(srv); _, it = b.new(2, 77, most=3); assert [m.uid for m in it] == [3, 4, 5]; b.close()


def test_big_mail_is_cut(srv):
    srv.add(mk("a@b.com", "大", "內容" * 10, files=["a.bin"]) + b"\r\n" + b"A" * (5 << 20)); b = box(srv); m = next(b.new()[1]); assert m.cut and len(m.raw) < 400000 and L.read(m.raw).subject == "大"; b.close()


def test_trash_and_back(srv):
    a, k = srv.add(mk("x@y.com", "廣告", mid="<ad@x>")), srv.add(mk("f@y.com", "重要", mid="<keep@x>")); b = box(srv)
    assert b.to_trash([(a, "<ad@x>")], 77) == ["<ad@x>"] and list(srv.box["INBOX"]) == [k] and len(srv.box[TRASH]) == 1
    assert b.back(["<ad@x>", '<x" OR ALL>']) == ["<ad@x>"] and len(srv.box["INBOX"]) == 2 and not srv.box[TRASH]; b.close()


def test_trash_refuses_when_unsure(srv):
    a = srv.add(mk("x@y.com", "重要", mid="<real@x>")); b = box(srv)
    assert b.to_trash([(a, "<other@x>"), (a, ""), (99, "<n@x>")], 77) == [] and len(srv.box["INBOX"]) == 1
    with pytest.raises(B.BoxError, match="編號"): b.to_trash([(a, "<real@x>")], 5)
    srv.trash = False
    with pytest.raises(B.BoxError, match="垃圾桶"): b.to_trash([(a, "<real@x>")], 77)
    b.close(); s = FakeBox(move=False); u = s.add(mk("x@y.com", "a", mid="<a@x>")); b = box(s)
    with pytest.raises(B.BoxError, match="不支援"): b.to_trash([(u, "<a@x>")], 77)
    assert len(srv.box["INBOX"]) == len(s.box["INBOX"]) == 1; s.close()


def test_wrong_password(srv):
    with pytest.raises(B.BoxError, match="應用程式密碼"): box(srv, "bad")


def test_only_the_mail_host():
    try:
        onlyhost.install(); onlyhost.allow("imap.gmail.com")
        for h, p in (("example.com", 443), ("imap.gmail.com", 25), ("imap.gmail.com.evil.tw", 993), ("smtp.gmail.com", 465), ("127.0.0.1", 993)):
            with pytest.raises(OSError): socket.create_connection((h, p), timeout=3)
        with pytest.raises(OSError): socket.socket().connect(("8.8.8.8", 53))
        with pytest.raises(OSError): socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("8.8.8.8", 53))
        real = onlyhost._getaddrinfo
        onlyhost._getaddrinfo = lambda *a, **k: [(2, 1, 6, "", ("192.168.1.5", 993))]
        with pytest.raises(onlyhost.Blocked, match="不正常"): socket.create_connection(("imap.gmail.com", 993), timeout=3)
        onlyhost._getaddrinfo = real
    finally:
        onlyhost.uninstall()


def test_split_of_powers():
    """收信員不能寄信、不能永久刪、不碰 AI；小管家不能自己連信箱。"""
    man = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "mailman").rglob("*.py")); but = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "butler").rglob("*.py"))
    assert not re.search(r"smtplib|\.expunge|EXPUNGE|\.store\(|\"STORE\"|\\\\Deleted|\.append\(\"|\.delete\(|butler\.(llm|agent|tools)|os\.remove|unlink|rmtree", man)
    assert not re.search(r"imaplib|smtplib|poplib|import mailman|from mailman", but)
