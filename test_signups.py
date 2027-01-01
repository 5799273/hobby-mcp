"""공개할 두 버전, 포스터, 출시 알림 신청, 숫자, 메일, 관리 화면 시험. 임시 폴더만 쓰고 메일은 보내지 않는다.

TEST_DATABASE_URL에 시험용 Postgres 주소를 넣으면 같은 시험을 그곳에서도 한다. 그 안의 표를 지우니 진짜 데이터베이스는 넣지 않는다.
"""

import asyncio
import io
import json
import os
import re
import tempfile
import threading
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx2 as httpx
from PIL import Image, ImageChops, ImageColor, ImageStat

import admin
from app import app, web
from mcp_client import poster
from mcp_server.recommend import read_csv
from shop import counts, guard, mail, routes, settings, signups
from shop.db import NAMES, Database
from shop.signups import FAILED, Signups
from test_app import Visitor

FORM = {"email": "Reader@Example.com", "age": True, "privacy": True, "transfer": True, "launch": True, "news": False}
READY = {"OPERATOR_NAME": "시험 운영자", "OPERATOR_EMAIL": "owner@example.com", "OPERATOR_PHONE": "02-000-0000", "OPERATOR_ADDRESS": "시험 주소", "PRIVACY_START": "시험 시행일"}


async def refused(who: Visitor, path: str, body: dict) -> str:
    answer = await who.web.post(path, json={"me": None, "body": body})
    assert answer.status_code == 409, (path, answer.status_code, answer.text)
    return answer.json()["error"]


async def pages(client):
    """어느 버전에서나 같은 것: 공유 정보와 포스터"""
    text = (await client.get("/")).text
    for name, value in (("title", "2027년, 나는 무엇을 좋아하게 될까?"), ("url", "https://hobby-mcp.vercel.app/"), ("image", "https://hobby-mcp.vercel.app/og.jpg?v=1")):
        assert f'<meta property="og:{name}" content="{value}">' in text, name
    assert "4,990" not in text and "4990" not in text and "결제" not in text  # 공개 화면의 파일에도 가격과 결제가 없다
    picture = Image.open(io.BytesIO((await client.get("/og.jpg")).content))
    assert picture.size == (1200, 630)
    shown, saved = await client.get("/poster/086.jpg"), await client.get("/poster/086.jpg?save=1")
    assert Image.open(io.BytesIO(shown.content)).size == (2160, 2700) and shown.headers["content-type"] == "image/jpeg"
    assert "content-disposition" not in shown.headers and "INDEX_HOBBY_086.jpg" in saved.headers["content-disposition"]
    ranked, kept = await client.get("/poster/086.jpg?rank=4"), await client.get("/poster/086.jpg?rank=4&save=1")
    assert ranked.content == kept.content != shown.content and "INDEX_HOBBY_086.jpg" in kept.headers["content-disposition"]
    for odd in ("0", "7", "-1", "4.0", "x", ""):  # 순위가 아니면 탭 없는 포스터
        assert (await client.get(f"/poster/086.jpg?rank={odd}")).content == shown.content, odd
    for wrong in ("/poster/099.jpg", "/poster/..%2fapp.jpg", "/order.js", "/admin.html", "/people"):
        assert (await client.get(wrong)).status_code == 404, wrong


async def editions():
    os.environ.pop("INDEX_EDITION", None)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test") as client:
        who = Visitor(client)
        # A안: 아무것도 정하지 않으면 매거진도 이메일도 없다
        assert await who.api("/api/shop") == {"edition": "free"}
        await pages(client)
        for path in ("/preview/1.webp", "/magazine-cover.webp", "/privacy"):
            assert (await client.get(path)).status_code == 404, path
        assert await refused(who, "/api/preorder", FORM) == routes.CLOSED

        assert "policy" not in await who.api("/api/shop") and "Unsubscribe" in (await client.get("/stop?code=x")).text

        # B안: 저장할 곳이나 운영자 정보가 하나라도 없으면 미리보기만 있고 신청은 받지 않는다
        os.environ["INDEX_EDITION"] = "preorder"
        everything = READY | {"DATABASE_URL": "postgresql://user:secret@127.0.0.1:1/none"}
        for gone in settings.NEEDED:
            os.environ.update(everything)
            os.environ[gone] = " "
            with redirect_stdout(io.StringIO()) as said:
                routes.open_online(app)
            assert not hasattr(app.state, "signups") and gone in said.getvalue() and "secret" not in said.getvalue()
        await pages(client)
        os.environ["PRIVACY_START"] = ""
        assert await who.api("/api/shop") == {"edition": "preorder", "open": False, "test": False}
        assert (await client.get("/preview/5.webp")).status_code == 404
        if (routes.FILES / "preview").exists():  # 샘플은 아직 저장소에 없다
            assert (await client.get("/preview/1.webp")).status_code == 200
        assert (await client.get("/privacy")).status_code == 404
        assert await refused(who, "/api/preorder", FORM) == routes.CLOSED
        assert (await client.post("/api/order", json={"me": None, "body": {"email": "a@example.com"}})).status_code in (404, 409)

        # 모두 준비되면 열린다
        os.environ.update(everything)
        routes.open_online(app)
        info = await who.api("/api/shop")
        assert info["open"] and info["policy"] and not info["test"] and [r[0] for r in info["privacy"]] == ["모으는 목적", "모으는 정보", "보관 기간", "거부할 권리"]
        text = (await client.get("/privacy")).text
        assert "시험 운영자" in text and "국외 이전" in text and "(운영자 이름)" not in text and "02-000-0000" not in text
        # 저장하지 못하면 신청됐다고 하지 않고, 기록에 주소나 비밀번호를 남기지 않는다. 숫자는 못 세도 조용히 넘어간다.
        with redirect_stdout(io.StringIO()) as said:
            assert await refused(who, "/api/preorder", FORM) == FAILED
            assert await who.api("/api/count", {"what": "visit"}) == {"ok": True}
        assert "OperationalError" in said.getvalue() and "secret" not in said.getvalue() and "example" not in said.getvalue().lower()
        del app.state.signups, app.state.db, app.state.post
        # 처리방침은 이메일을 받지 않는 A안에서도 운영자 정보가 있으면 보이고, 이메일 이야기는 없다
        os.environ["INDEX_EDITION"] = "free"
        text = (await client.get("/privacy")).text
        assert "출시 알림" not in text and "국외 이전" not in text and "방문 숫자" in text
        for name in everything:
            os.environ.pop(name)


class Post:
    """보내는 척만 하는 메일 회사"""

    def __init__(self):
        self.letters, self.keys, self.fail = [], [], None

    def send(self, letters, once):
        if self.fail:
            raise self.fail
        self.keys.append(once)
        self.letters += letters


async def signing(db: Database):
    os.environ.update(READY | {"INDEX_EDITION": "preorder"})
    store, post = Signups(db), Post()
    app.state.db, app.state.signups, app.state.post = db, store, post
    signups.EACH_HOUR = 1000
    rows = lambda: db.run(("select email, notice, launch_agreed, launch_stopped, news_agreed, news_stopped, discount, applied, code, told from signups order by email", ()))  # noqa: E731
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test") as client:
        who = Visitor(client)
        for bad in ("", "a", "a@b", "a b@c.kr", "a@c.kr\nBcc: x@y.kr", "a@c.kr,b@c.kr", "x" * 250 + "@c.kr"):
            assert "이메일" in await refused(who, "/api/preorder", FORM | {"email": bad}), bad
        for missing in ({"privacy": False}, {"launch": False}, {"launch": "yes"}, {"privacy": None}, {"age": False}, {"transfer": 1}):
            assert "동의" in await refused(who, "/api/preorder", FORM | missing)
        assert rows() == [] and post.letters == []

        # 여러 번 눌러도 한 줄이고 확인 메일도 한 통이다. 선택 동의를 안 하면 소식은 동의한 것이 아니다.
        for _ in range(3):
            assert "시험 운영자" in (await who.api("/api/preorder", FORM))["from"]
        [(email, notice, launch, _, news, _, discount, applied, code, told)] = rows()
        assert (email, notice, news, discount) == ("reader@example.com", settings.NOTICE_VERSION, None, 1) and launch and applied and told
        [first] = post.letters
        assert first["to"] == ["reader@example.com"] and "(광고)" not in first["subject"] and code in first["text"] and "소식" not in first["text"]

        # 다시 신청하면서 소식까지 고르면 더해지고, 그다음 빼고 신청해도 몰래 없어지지 않는다
        await who.api("/api/preorder", FORM | {"news": True})
        await who.api("/api/preorder", FORM)
        [row] = rows()
        assert row[2] == launch and row[4] and row[7] == applied and row[8] == code and len(post.letters) == 2

        # 출시 알림만 취소하면 할인 대상에서 빠지고 소식은 남는다. 소식까지 멈추면 주소가 지워진다.
        assert "골라" in await refused(who, "/api/preorder/stop", {"email": "reader@example.com"})
        await who.api("/api/preorder/stop", {"email": "READER@example.com", "launch": True})
        [row] = rows()
        assert row[2] is None and row[3] and row[4] and row[6] == 0
        await who.api("/api/preorder/stop", {"email": "reader@example.com", "news": True})
        assert rows() == []
        assert "day" in await who.api("/api/preorder/stop", {"email": "nobody@example.com", "launch": True, "news": True})

        # 확인 메일을 못 보내도 신청은 남고, 기록에 주소가 없다
        post.fail = mail.Unsure("시험")
        with redirect_stdout(io.StringIO()) as said:
            await who.api("/api/preorder", FORM | {"news": True})
        post.fail = None
        assert rows()[0][9] is None and "example" not in said.getvalue()

        # 메일 속 수신거부: 주소를 열기만 해서는 취소되지 않고, 단추를 누르거나 메일 앱이 부르면 처리된다
        code = rows()[0][8]
        page = (await client.get(f"/stop?code={code}")).text
        assert "Unsubscribe" in page and "reader" not in page and rows()[0][2] and rows()[0][4]
        await client.post(f"/stop?code={code}", data={"what": "news"})
        assert rows()[0][2] and rows()[0][4] is None
        assert (await client.post(f"/stop?code={code}", data={"List-Unsubscribe": "One-Click"})).status_code == 200
        assert rows() == [] and "not subscribed" in (await client.get(f"/stop?code={code}")).text
        assert (await client.post("/api/preorder", data={"email": "a@c.kr"})).status_code == 415  # 다른 주소는 여전히 JSON만

        # 여럿이 한꺼번에 신청해도 섞이거나 빠지지 않는다
        await asyncio.gather(*[Visitor(client).api("/api/preorder", FORM | {"email": f"p{n % 6}@example.com", "news": n % 6 < 2}) for n in range(18)])
        found = rows()
        assert [r[0] for r in found] == [f"p{n}@example.com" for n in range(6)] and [bool(r[4]) for r in found] == [True, True, False, False, False, False]

        # 보관 기간이 지난 신청은 다음 신청 때 지워진다
        db.run(("update signups set applied='2020-01-01T00:00:00+00:00' where email=?", ("p5@example.com",)))
        await who.api("/api/preorder", FORM | {"email": "p0@example.com"})
        assert [r[0] for r in rows()] == [f"p{n}@example.com" for n in range(5)]

        # 새 신청이 없어도 하루 한 번 기한이 지난 것만 지운다
        db.run(("update signups set applied='2020-01-01T00:00:00+00:00' where email=?", ("p4@example.com",)), ("insert into tries values ('old','2020-01-01T00',1)", ()))
        assert (await client.get("/api/tidy")).status_code == 200
        assert [r[0] for r in rows()] == [f"p{n}@example.com" for n in range(4)] and db.run(("select n from tries where who='old'", ())) == []
        await who.api("/api/preorder", FORM | {"email": "p4@example.com"})

        # 한곳에서 되풀이하면 막고, 인터넷 주소는 그대로 저장하지 않는다
        db.run(("delete from tries", ()))
        signups.EACH_HOUR = 3
        for _ in range(3):
            await who.api("/api/preorder", FORM | {"email": "p0@example.com"})
        assert await refused(who, "/api/preorder", FORM | {"email": "p0@example.com"}) == signups.OFTEN
        assert all("127" not in r[0] and len(r[0]) == 32 for r in db.run(("select who from tries", ())))

        # 숫자: 정해 둔 것만 세고, 광고 이름은 다듬는다
        counts.seen.clear()
        for body in ({"what": "visit"}, {"what": "visit"}, {"what": "done", "source": "Instagram", "medium": "reels", "campaign": "2027 new<b>"}, {"what": "이상한것"}, [], {"what": ["visit"]}):
            await who.api("/api/count", body)
        assert sorted(db.run(("select what, source, medium, campaign, n from counts", ()))) == [("done", "instagram", "reels", "2027newb", 1), ("visit", "", "", "", 2)]
        counts.MANY, many = 3, counts.MANY
        for n in range(6):
            await who.api("/api/count", {"what": "visit", "source": f"s{n}"})
        counts.MANY = many
        assert db.run(("select n from counts where source='기타'", ())) == [(4,)]
    sending(db, post)
    await managing(db)
    del app.state.signups, app.state.db, app.state.post
    for name in READY:
        os.environ.pop(name)


def sending(db: Database, post: Post):
    """안내 메일: 동의한 사람에게만, 같은 편지는 한 번만"""
    post.letters.clear()
    post.keys.clear()
    mail.AT_ONCE = 2
    ad = ("launch", "출시했어요", "매거진이 나왔어요.")
    assert mail.left(db, *ad) == 5 and mail.left(db, "news", *ad[1:]) == 2
    assert mail.send_all(db, post, *ad, 3) == {"sent": 3, "stopped": ""} and mail.left(db, *ad) == 2
    Signups(db).stop(True, True, email="p4@example.com")
    post.fail = mail.NotSent("시험")  # 거절되면 다시 보낼 수 있다
    assert mail.send_all(db, post, *ad, 100)["sent"] == 0 and mail.left(db, *ad) == 1
    post.fail = None
    assert mail.send_all(db, post, *ad, 100)["sent"] == 1 and mail.send_all(db, post, *ad, 100)["sent"] == 0
    assert sorted(to for m in post.letters for to in m["to"]) == [f"p{n}@example.com" for n in range(4)] and len(set(post.keys)) == len(post.keys)
    m = post.letters[0]
    assert m["subject"].startswith("(광고) ") and all(word in m["text"] for word in ("수신거부 (Unsubscribe): https://", "02-000-0000", "시험 주소", "owner@example.com"))
    assert "example.com" not in m["headers"]["List-Unsubscribe"] and m["headers"]["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    post.fail = mail.Unsure("시험")  # 보냈는지 모르면 다시 보내지 않는다
    assert "확실하지" in mail.send_all(db, post, "news", "소식", "글", 100)["stopped"] and mail.left(db, "news", "소식", "글") == 0
    post.fail = None


async def managing(db: Database):
    """관리 화면. 이 컴퓨터에서만 열리고, 구독자를 본 기록이 남는다."""
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=admin.make(db)), base_url="http://localhost") as client:
        assert (await client.get("/")).status_code == 200 and (await client.get("/", headers={"Host": "evil.example"})).status_code == 400
        assert (await client.post("/people", data={"find": ""})).status_code == 415
        info = (await client.post("/numbers", json={"days": 7})).json()
        assert info["people"]["모두"] == 4 and info["people"]["새 소식"] == 2 and info["people"]["할인 대상"] == 4 and info["events"] == counts.EVENTS, info
        assert any(p["name"] == "instagram / reels / 2027newb" and p["counts"] == {"done": 1} for p in info["places"])
        found = (await client.post("/people", json={"find": "P1@example.com"})).json()["people"]
        assert [p["email"] for p in found] == ["p1@example.com"]
        assert (await client.post("/withdraw", json={"code": found[0]["code"], "launch": True, "news": True})).json() == {"ok": True}
        assert len((await client.post("/people", json={})).json()["people"]) == 3
        look = (await client.post("/letter", json={"do": "look", "kind": "launch", "subject": "새 편지", "text": "글"})).json()
        assert look["left"] == 3 and look["subject"] == "(광고) 새 편지"
        assert (await client.post("/letter", json={"do": "send", "kind": "launch", "subject": "새 편지", "text": "글", "left": 3, "limit": 9})).status_code == 409  # 메일을 연결하기 전
        assert [r[0] for r in db.run(("select did from admin_log order by at, did", ()))].count("구독자 보기") == 2


def resend():
    """진짜 Resend 대신 이 컴퓨터의 가짜 서버로 보내는 모양과 오류 처리를 본다"""
    got, codes = [], [200, 422, 500]

    class Fake(BaseHTTPRequestHandler):
        def do_POST(self):
            got.append((dict(self.headers), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(codes[len(got) - 1])
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    post = mail.Resend("key", "hello@example.com")
    post.url = f"http://127.0.0.1:{server.server_port}/emails/batch"
    seen = []
    for _ in codes:
        try:
            post.send([mail.confirm_letter("a@example.com", "code", True, False)], "once")
            seen.append("ok")
        except (mail.NotSent, mail.Unsure) as error:
            seen.append(type(error).__name__)
    server.shutdown()
    try:
        post.send([], "once")
    except mail.Unsure:
        seen.append("off")
    headers, [body] = got[0]
    assert seen == ["ok", "NotSent", "Unsure", "off"], seen
    assert headers["Authorization"] == "Bearer key" and headers["Idempotency-Key"] == "once" and body["from"] == '"INDEX : HOBBY" <hello@example.com>' and body["to"] == ["a@example.com"]


def calm():
    """한 주소가 너무 많이 부르면 잠시 막고, Vercel 밖에서는 꾸며 낸 주소를 믿지 않는다"""

    async def run():
        guard.EACH, usual = 5, guard.EACH
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("9.9.9.9", 1)), base_url="https://test") as client:
            codes = [(await client.post("/api/state", json={"me": None}, headers={"X-Real-IP": f"1.1.1.{n}"})).status_code for n in range(12)]
        guard.EACH = usual
        assert 429 in codes and codes[0] == 200, codes

    asyncio.run(run())


def posters():
    """취미 98개의 이름, 문구, 이름표, 그림이 모두 제자리에 들어가고, 글꼴에 없는 글자가 없다"""
    face = poster.font(poster.SERIF, 40)
    empty = bytes(face.getmask("\uffff"))  # 글꼴에 없는 글자는 모두 이 네모로 그려진다
    hobbies, words = read_csv("hobbies.csv"), poster.words()
    assert [h["번호"] for h in hobbies] == list(words)
    assert len({w["카피"] for w in words.values()}) == len({w["영문"] for w in words.values()}) == len(hobbies)
    with ThreadPoolExecutor(3) as pool:
        drawn = list(pool.map(lambda h: poster.compose(h["번호"], h["이름"])[1], hobbies))
    for h, at in zip(hobbies, drawn):
        row, thing = words[h["번호"]], at["그림"]
        assert all(c in " /" or bytes(face.getmask(c)) != empty for c in h["이름"] + row["카피"]), h["이름"]
        assert len(at["카피"]) <= 2 and at["카피"][-1] < 700, h["이름"]  # 둘째 줄이 오른쪽 주소에 닿지 않는다
        assert at["남은 폭"] >= 0 and at["이름"] >= 26, h["이름"]
        assert at["이름표"][2] < 560 and thing[0] > 60 and thing[1] > 700 and max(thing[2] - thing[0], thing[3] - thing[1]) > 340, h["이름"]
    assert not re.search(r"localhost|127\.0", web.page_text())
    # 순위 탭: 탭 자리 밖은 한 점도 바뀌지 않고, 제목의 콜론과 오른쪽 여백을 지킨다
    plain, z = poster.compose("081", "명상")[0], poster.Z
    left, right, high = poster.WIDE - poster.SIDE - poster.TAB, poster.WIDE - poster.SIDE, poster.BAND + poster.FILM
    assert left - 795 >= 12 and abs(poster.TAB / poster.BAND - 3.2) < 0.05 and len(set(poster.RANKS)) == 6
    for n, color in enumerate(poster.RANKS, 1):
        drawn = poster.compose("081", "명상", n)[0]
        assert ImageChops.difference(plain, drawn).getbbox() == (left * z, 0, right * z, high * z), n
        band = ImageStat.Stat(drawn.crop(((left + 12) * z, 4 * z, (left + 40) * z, 60 * z))).mean
        assert all(abs(a - b) < 1.5 for a, b in zip(band, ImageColor.getrgb(color))), (n, band)


def on_postgres(url: str):
    db = Database(url)
    db.ready = True
    db.run(*[(f"drop table if exists {name}", ()) for name in NAMES])
    db = Database(url)
    asyncio.run(signing(db))
    assert db.run(("select count(*) from pg_class where relrowsecurity and relname = any(?)", (list(NAMES),))) == [(len(NAMES),)]


if __name__ == "__main__":
    posters()
    asyncio.run(editions())
    print("포스터와 두 버전 확인 통과")
    resend()
    calm()
    print("메일 모양과 남용 막기 확인 통과")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        asyncio.run(signing(Database(Path(folder) / "signups.db")))
    print("신청, 취소, 숫자, 안내 메일, 관리 화면 확인 통과")
    if os.environ.get("TEST_DATABASE_URL"):
        on_postgres(os.environ["TEST_DATABASE_URL"])
        print("Postgres 확인 통과")
