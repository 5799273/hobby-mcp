"""운영자만 쓰는 관리 화면. admin.bat을 두 번 누르면 이 컴퓨터의 브라우저에서만 열린다(localhost:8001).

방문과 신청 숫자, 구독자, 안내 메일 보내기가 있다. 인터넷에는 이 화면이 없다. 비밀 값은 .env에서 읽는다.
"""

import asyncio
import os
import sys
import threading
import webbrowser
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "mcp_client"), str(HERE / "mcp_server")]
from shop import mail, settings  # noqa: E402
from shop.counts import EVENTS, today  # noqa: E402
from shop.db import Database, Refused, now  # noqa: E402
from shop.signups import Signups  # noqa: E402
from web import JsonOnly  # noqa: E402

PORT = 8001
SHOWN = 200


def read_env(path: Path) -> None:
    """.env의 이름=값을 환경변수로 옮긴다. 이미 있는 값은 바꾸지 않는다."""
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            name, mark, value = line.partition("=")
            if mark and not name.lstrip().startswith("#"):
                os.environ.setdefault(name.strip(), value.strip().strip("\"'"))


def note(db: Database, did: str, n: int) -> None:
    db.run(("insert into admin_log values (?,?,?)", (now(), did, n)))


def numbers(db: Database, body: dict) -> dict:
    """전체 신청 수와, 최근 며칠 동안 어디에서 와서 무엇을 했는지"""
    days = min(max(int(body.get("days") or 7), 1), 90)
    since = (datetime.fromisoformat(today()) - timedelta(days=days - 1)).date().isoformat()
    [(people, launch, news, discount, untold)] = db.run(("""select count(*), count(launch_agreed), count(news_agreed), coalesce(sum(discount), 0),
        coalesce(sum(case when told is null then 1 else 0 end), 0) from signups""", ()))
    rows = db.run(("select source, medium, campaign, what, sum(n) from counts where day>=? group by source, medium, campaign, what", (since,)))
    places: dict[tuple, dict] = {}
    for source, medium, campaign, what, n in rows:
        places.setdefault((source, medium, campaign), {})[what] = int(n)
    daily: dict[str, dict] = {}
    for day, what, n in db.run(("select day, what, sum(n) from counts where day>=? group by day, what order by day", (since,))):
        daily.setdefault(day, {})[what] = int(n)
    return {
        "test": db.test, "mail": bool(mail.mailer()), "events": EVENTS, "kinds": mail.KINDS, "me": settings.value("OPERATOR_EMAIL"),
        "people": {"모두": people, "출시·할인 안내": launch, "새 소식": news, "할인 대상": int(discount), "확인 메일을 못 보낸 사람": int(untold)},
        "places": [{"name": " / ".join(filter(None, place)) or "직접 (광고 꼬리표 없음)", "counts": found} for place, found in sorted(places.items(), key=lambda p: -p[1].get("visit", 0))],
        "daily": [{"name": day, "counts": found} for day, found in daily.items()],
    }


def people(db: Database, body: dict) -> dict:
    find = str(body.get("find") or "").strip().lower()
    rows = db.run(("select code, email, applied, launch_agreed, news_agreed, discount, notice, told from signups where (?='' or email=?) order by applied desc limit ?", (find, find, SHOWN)))
    note(db, "구독자 보기", len(rows))
    names = ("code", "email", "applied", "launch", "news", "discount", "notice", "told")
    return {"people": [dict(zip(names, row)) for row in rows], "limit": SHOWN}


def stop(db: Database, body: dict) -> dict:
    launch, news = body.get("launch") is True, body.get("news") is True
    if not body.get("code") or not (launch or news):
        raise Refused("그만 보낼 안내를 골라 주세요.")
    Signups(db).stop(launch, news, code=str(body["code"]))
    note(db, "동의 철회 처리", 1)
    return {"ok": True}


def confirm_again(db: Database, body: dict) -> dict:
    """확인 메일이 가지 않은 사람에게 다시 보낸다."""
    if not (post := mail.mailer()):
        raise Refused("메일 서비스가 연결되지 않았어요.")
    signups, sent = Signups(db), 0
    for code, email in db.run(("select code, email from signups where told is null order by applied limit ?", (min(int(body.get("limit") or 50), 100),))):
        mail.confirm(signups, post, email, code)
        sent += 1
    [(left,)] = db.run(("select count(*) from signups where told is null", ()))
    note(db, "확인 메일 다시 보내기", sent)
    return {"tried": sent, "left": left}


def letter(db: Database, body: dict) -> dict:
    """안내 메일. do가 look이면 모습과 받을 사람 수만, test면 나에게만, send면 진짜로 보낸다."""
    kind, subject, text, do = (str(body.get(k) or "") for k in ("kind", "subject", "text", "do"))
    if kind not in mail.KINDS or not subject.strip() or not text.strip():
        raise Refused("받을 사람, 제목, 내용을 모두 채워 주세요.")
    sample = mail.ad_letter(settings.value("OPERATOR_EMAIL"), "test", subject.strip(), text)
    waiting = mail.left(db, kind, subject, text)
    if do == "look":
        return {"left": waiting, "subject": sample["subject"], "text": sample["text"]}
    post = mail.mailer()
    if db.test or not post:
        raise Refused("시험용 데이터베이스이거나 메일 서비스가 연결되지 않아서 보내지 않았어요.")
    if do == "test":
        try:
            post.send([sample], f"test-{now()}")
        except (mail.NotSent, mail.Unsure) as error:
            raise Refused(f"보내지 못했어요. {error}") from None
        return {"done": f"{settings.value('OPERATOR_EMAIL')}(으)로 한 통 보냈어요. 메일함을 확인해 주세요."}
    if do != "send" or body.get("left") != waiting:
        raise Refused(f"그사이 받을 사람이 {waiting}명으로 바뀌었어요. 다시 확인하고 눌러 주세요.")
    result = mail.send_all(db, post, kind, subject, text, min(max(int(body.get("limit") or 0), 0), 5000))
    note(db, f"안내 메일 보내기 {mail.letter_id(kind, subject, text)}", result["sent"])
    return {"done": f"{result['sent']}명에게 보냈어요. {result['stopped']}".strip(), "left": mail.left(db, kind, subject, text)}


def route(path: str, work) -> Route:
    async def run(request: Request) -> Response:
        try:
            result = await asyncio.to_thread(work, request.app.state.db, await request.json())
            return JSONResponse(result, headers={"Cache-Control": "no-store"})
        except Refused as error:
            return JSONResponse({"error": str(error)}, status_code=409)
        except Exception as error:
            print("오류:", type(error).__name__)
            return JSONResponse({"error": "처리하지 못했어요. 인터넷 연결과 .env 파일을 확인해 주세요."}, status_code=500)

    return Route(path, run, methods=["POST"])


async def page(request: Request) -> Response:
    return FileResponse(HERE / "admin.html", headers={"Cache-Control": "no-store"})


def make(db: Database, start=None) -> Starlette:
    @asynccontextmanager
    async def lifespan(app):
        if start:
            start()
        yield

    app = Starlette(
        routes=[Route("/", page), route("/numbers", numbers), route("/people", people), route("/withdraw", stop), route("/confirm", confirm_again), route("/letter", letter)],
        middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"]), Middleware(JsonOnly)], lifespan=lifespan)
    app.state.db = db
    return app


if __name__ == "__main__":
    read_env(HERE / ".env")
    place = settings.value("DATABASE_URL")
    print("실제 데이터베이스에 연결해요." if place else ".env에 DATABASE_URL이 없어서 이 컴퓨터의 시험 기록을 보여 줘요.")
    print(f"브라우저 주소: http://localhost:{PORT}  이 창을 닫으면 꺼집니다.")
    uvicorn.run(make(Database(place or HERE / "shop_data" / "signups.db"), lambda: threading.Timer(1, webbrowser.open, [f"http://localhost:{PORT}"]).start()), host="127.0.0.1", port=PORT, log_level="warning")
