"""포스터, 숫자 세기, 매거진 출시 알림 신청의 주소. 추천 화면(web.py)에 붙여 쓴다.

공개할 버전은 settings.edition()이 정한다. 신청은 저장할 곳, 운영자 정보, 처리방침 시행일이 모두 있을 때만 열린다.
닫혀 있을 때는 이메일을 받지도 저장하지도 않는다.
"""

import asyncio
import html
import os
import re
from importlib.util import find_spec
from pathlib import Path
from urllib.parse import parse_qs

from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from mcp_client.poster import RANKS, draw_poster
from mcp_client import taste
from mcp_client.result import draw_result
from mcp_server.recommend import read_csv

from . import mail, settings
from .counts import count
from .db import Database, Refused
from .guard import address
from .signups import Signups, expired

HERE = Path(__file__).resolve().parent
FILES = HERE.parent / "mcp_client"
EMAIL = re.compile(r"[^@\s,;<>\"]+@[^@\s,;<>\"]+\.[^@\s,;<>\".]{2,}")
CLOSED = "아직 준비 중이에요."
PLAIN = """<!DOCTYPE html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex"><meta name="referrer" content="no-referrer">
<title><!--제목--> | INDEX : HOBBY</title><style>body{margin:0;background:#f3efe6;color:#232526;font:16px/1.7 "Malgun Gothic","Apple SD Gothic Neo",sans-serif;word-break:keep-all}
main{max-width:640px;margin:0 auto;padding:32px 20px 64px}h1{font-size:26px}h2{font-size:17px;margin:28px 0 4px}p{margin:0;white-space:pre-line;overflow-wrap:anywhere}a{color:#6e1f30}
button{display:block;width:100%;max-width:420px;margin-top:12px;padding:13px;font:inherit;font-weight:700;color:#fff;background:#6e1f30;border:0;cursor:pointer}</style>
<main><a href="/">INDEX : HOBBY</a><h1><!--제목--></h1><!--글--></main></html>"""
CACHED = {"Cache-Control": "public, max-age=3600, s-maxage=86400"}


def open_online(app) -> None:
    """인터넷에서 켤 때. 데이터베이스가 있으면 숫자를 세고, 신청은 준비가 모두 끝났을 때만 연다."""
    place = settings.value("DATABASE_URL")
    if place:
        app.state.db = Database(place)
    if settings.edition() != "preorder":
        return
    if left := settings.missing():
        print("출시 알림 신청을 닫아 둠. 채울 환경변수:", ", ".join(left))
        return
    app.state.signups = Signups(app.state.db)
    app.state.post = mail.mailer()


def email_of(body: dict) -> str:
    email = str(body.get("email") or "").strip()
    if len(email) > 254 or not EMAIL.fullmatch(email):
        raise Refused("이메일 주소를 다시 확인해 주세요.")
    return email


def plain(title: str, inside: str) -> Response:
    return HTMLResponse(PLAIN.replace("<!--제목-->", title).replace("<!--글-->", inside), headers={"Cache-Control": "no-store"})


def signups_of(request: Request) -> Signups:
    signups = getattr(request.app.state, "signups", None)
    if settings.edition() != "preorder" or not signups:
        raise Refused(CLOSED)
    return signups


def routes(call) -> list[Route]:
    """call은 MCP 서버의 도구를 부르는 함수(web.py)"""

    def answer(work):
        """거절한 이유를 화면에 그대로 전한다"""

        async def run(request: Request) -> Response:
            try:
                return JSONResponse(await work(request), headers={"Cache-Control": "no-store"})
            except Refused as error:
                return JSONResponse({"error": str(error)}, status_code=409)

        return run

    async def info(request: Request) -> dict:
        """공개한 버전과 상태"""
        if getattr(request.app.state, "orders", None) is not None:
            from .order_routes import order_info

            return await order_info(request, call)
        policy = {"policy": True} if shows_policy(request) else {}
        if settings.edition() == "free":
            return {"edition": "free"} | policy
        signups = getattr(request.app.state, "signups", None)
        if not signups:
            return {"edition": "preorder", "open": False, "test": False} | policy
        return {"edition": "preorder", "open": True, "test": signups.test, "privacy": settings.privacy(), "transfer": settings.transfer(), "kinds": mail.KINDS} | policy

    async def tally(request: Request) -> dict:
        """숫자 하나를 더한다. 세지 못해도 쓰는 사람에게는 알리지 않는다."""
        db, body = getattr(request.app.state, "db", None), await request.json()
        if db and isinstance(body, dict):
            try:
                await asyncio.to_thread(count, db, body)
            except Exception as error:
                print("숫자 저장 오류:", type(error).__name__)
        return {"ok": True}

    async def tidy(request: Request) -> dict:
        """하루 한 번 Vercel이 부른다(vercel.json). 기한이 지난 것만 지우므로 누가 불러도 괜찮다."""
        if db := getattr(request.app.state, "db", None):
            try:
                await asyncio.to_thread(db.run, *expired())
            except Exception as error:
                print("기한 지난 기록 지우기 오류:", type(error).__name__)
                raise Refused("지우지 못했어요.") from None
        return {"ok": True}

    async def preorder(request: Request) -> dict:
        signups, body = signups_of(request), await request.json()
        email = email_of(body).lower()
        if any(body.get(name) is not True for name in ("age", "privacy", "transfer", "launch")):
            raise Refused("필수 항목에 모두 동의해 주셔야 신청할 수 있어요.")
        await asyncio.to_thread(signups.knock, address(request.scope), "지금은 저장하지 못했어요. 신청되지 않았으니 잠시 뒤 다시 눌러 주세요.")
        code = await asyncio.to_thread(signups.add, email, body.get("news") is True)
        if code:
            try:
                await asyncio.to_thread(mail.confirm, signups, getattr(request.app.state, "post", None), email, code)
            except Refused:  # 신청은 이미 저장됐다. 확인 메일은 관리 화면에서 다시 보낸다
                pass
        # 이미 신청한 주소여도 같은 답을 한다. 누가 신청했는지 알아낼 수 없게 하기 위해서다
        return {"day": mail.today(), "from": f"{mail.BRAND} ({settings.value('OPERATOR_NAME') or '시험'})"}

    async def withdraw(request: Request) -> dict:
        signups, body = signups_of(request), await request.json()
        email, launch, news = email_of(body).lower(), body.get("launch") is True, body.get("news") is True
        if not launch and not news:
            raise Refused("그만 받을 안내를 골라 주세요.")
        await asyncio.to_thread(signups.knock, address(request.scope), "지금은 처리하지 못했어요. 아직 취소되지 않았으니 잠시 뒤 다시 눌러 주세요.")
        await asyncio.to_thread(signups.stop, launch, news, email=email)
        return {"day": mail.today()}

    async def stop(request: Request) -> Response:
        """메일 속 수신거부. 메일 앱이 주소를 미리 열어 봐도 취소되지 않게, 단추를 눌러야(POST) 처리한다."""
        code, title = request.query_params.get("code", "")[:100], "수신거부 · Unsubscribe"
        try:
            signups = signups_of(request)
            if request.method == "POST":
                what = parse_qs((await request.body())[:1000].decode("latin-1")).get("what", ["all"])[0]
                await asyncio.to_thread(signups.stop, what != "news", what != "launch", code=code)
                return plain(title, f"<p>{mail.today()}에 광고성 정보 수신 동의 철회를 처리했어요. 고르신 안내는 더 보내지 않아요.\nYou have been unsubscribed.</p>")
            found = await asyncio.to_thread(signups.who, code)
        except Refused as error:
            return plain(title, f"<p>{html.escape(str(error))}</p>")
        if not found:
            return plain(title, "<p>이미 취소됐거나 받고 있는 안내가 없어요.\nYou are not subscribed.</p>")
        kinds = [(key, name) for (key, name), on in zip(mail.KINDS.items(), found[1:]) if on]
        choices = kinds + [("all", "모든 안내 (Unsubscribe from all)")] if len(kinds) > 1 else [("all", f"{kinds[0][1]} (Unsubscribe)")]
        keys = "".join(f'<button name="what" value="{key}">{html.escape(name)} 그만 받기</button>' for key, name in choices)
        return plain(title, f'<p>누르면 바로 처리돼요. 로그인은 필요 없어요.</p><form method="post" action="/stop?code={html.escape(code)}">{keys}</form>')

    def shows_policy(request: Request) -> bool:
        """운영자가 내용을 확인하고 시행일을 적은 뒤에만 보인다. 시험 화면에서는 초안을 본다."""
        signups = getattr(request.app.state, "signups", None)
        return bool(signups and signups.test) or all(map(settings.value, ("OPERATOR_NAME", "OPERATOR_EMAIL", "PRIVACY_START")))

    async def privacy(request: Request) -> Response:
        if not shows_policy(request):
            return Response(status_code=404)
        return plain("개인정보처리방침", "".join(f"<h2>{html.escape(title)}</h2><p>{html.escape(words)}</p>" for title, words in settings.policy()))

    async def leaf(request: Request) -> Response:
        """매거진 샘플. 매거진을 알리는 버전에서만 보인다."""
        number = request.path_params["number"]
        if settings.edition() != "preorder" or number not in ("1", "2", "3", "4"):
            return Response(status_code=404)
        return FileResponse(FILES / "preview" / f"{number}.webp", media_type="image/webp", headers=CACHED)

    async def cover(request: Request) -> Response:
        if settings.edition() == "free" and getattr(request.app.state, "orders", None) is None:
            return Response(status_code=404)
        return FileResponse(FILES / "magazine_cover.webp", media_type="image/webp", headers=CACHED)

    async def poster(request: Request) -> Response:
        """취향 포스터. 취미와 추천 순위로 정해져 있어서 누가 받아도 같고, 개인 정보가 없다. ?rank=4 이면 NO.4 탭을 붙이고, ?save=1 이면 다운로드된다."""
        hobby = next((h for h in read_csv("hobbies.csv") if h["번호"] == request.path_params["number"]), None)
        if not hobby:
            return Response(status_code=404)
        rank = request.query_params.get("rank", "")
        rank = int(rank) if rank in {str(n + 1) for n in range(len(RANKS))} else 0
        picture = await asyncio.to_thread(draw_poster, hobby["번호"], hobby["이름"], rank)
        saved = {"Content-Disposition": f'attachment; filename="INDEX_HOBBY_{hobby["번호"]}.jpg"'} if request.query_params.get("save") else {}
        return Response(picture, media_type="image/jpeg", headers=CACHED | saved)

    async def result(request: Request) -> Response:
        """추천 결과 포스터. 취미 번호와 정해 둔 문구의 이름표만 받아 그려서 바로 돌려주고 남기지 않는다."""
        body = await request.json()
        numbers = [item["번호"] for item in body["items"]][:taste.COUNT]
        if not numbers or len(set(numbers)) < len(numbers) or not taste.hobbies().keys() >= set(numbers):
            return JSONResponse({"error": "저장할 추천이 없어요."}, status_code=400)
        picture = await asyncio.to_thread(draw_result, numbers, str(body.get("타이틀") or ""), str(body.get("근거") or ""), str(body.get("종류") or "취향"))
        return Response(picture, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    def file(name: str, media: str):
        async def send(request: Request) -> Response:
            return FileResponse(FILES / name, media_type=media, headers=CACHED)

        return send

    more = []
    if find_spec("shop.order_routes") and find_spec("magazine.writer") and not os.environ.get("VERCEL"):  # 보류한 주문. 내 컴퓨터에만 있다
        from .order_routes import order_routes

        more = order_routes(call, answer)
    return [
        Route("/api/shop", answer(info)), Route("/api/count", answer(tally), methods=["POST"]), Route("/api/tidy", answer(tidy)),
        Route("/api/preorder", answer(preorder), methods=["POST"]), Route("/api/preorder/stop", answer(withdraw), methods=["POST"]),
        Route("/stop", stop, methods=["GET", "POST"]), Route("/privacy", privacy), Route("/preview/{number}.webp", leaf), Route("/poster/{number}.jpg", poster), Route("/result.jpg", result, methods=["POST"]),
        Route("/og.jpg", file("og.jpg", "image/jpeg")), Route("/magazine-cover.webp", cover), Route("/serif.woff2", file("fonts/serif.woff2", "font/woff2")),
        *more,
    ]
