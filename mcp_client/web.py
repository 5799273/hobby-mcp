"""INDEX : HOBBY, 취미 자판기 웹 화면. 켜 두고 브라우저 주소창에 localhost:8000 을 치면 열린다.

chat.py와 같은 MCP 서버에 연결한다. 질문이 고르는 방식이라 AI 키가 없어도 된다.
이 컴퓨터에서만 열리고, 입력한 정보는 서버의 my_profile.json 하나에 저장된다.
"""

import html
import io
import json
import os
import sys
import threading
import urllib.request
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

if __name__ == "__main__":  # 아래 준비가 오래 걸려서 먼저 알린다
    print("자판기를 켜는 중이에요. 20초쯤 기다리면 브라우저가 저절로 열려요.", flush=True)

import uvicorn
from mcp import Client, StdioServerParameters
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import Route

HERE = Path(__file__).resolve().parent
SERVER = HERE.parent / "mcp_server" / "server.py"
sys.path.append(str(SERVER.parent))
# 그림 그리는 함수와 표 읽는 함수만 서버 폴더에서 빌려 쓴다
from memo_image import OBJECTS, draw_memo  # noqa: E402
from recommend import read_csv, traits  # noqa: E402

sys.path.append(str(HERE.parent))
from mcp_client import taste  # noqa: E402
from mcp_client.poster import SITE  # noqa: E402
from shop import routes as shop  # noqa: E402
from shop.db import Database  # noqa: E402
from shop.signups import Signups  # noqa: E402

PORT = 8000
SHELF = 12  # 자판기에 진열하는 개수
ADDRESS = f"http://localhost:{PORT}"


async def call(request: Request, name: str, **arguments) -> dict:
    """MCP 서버의 도구를 부른다."""
    result = await request.app.state.mcp.call_tool(name, arguments)
    text = "\n".join(part.text for part in result.content if part.type == "text")
    if result.is_error:
        raise ValueError(text)
    return json.loads(text)


def page_text() -> str:
    """화면 파일에 링크를 공유할 때 보이는 제목, 설명, 그림을 채운다. 말은 site.json에서 고친다."""
    address, title, about = SITE["주소"], SITE["공유제목"], SITE["공유설명"]
    tags = {"og:type": "website", "og:site_name": "INDEX : HOBBY", "og:locale": "ko_KR", "og:url": address + "/", "og:title": title, "og:description": about,
            "og:image": f"{address}/og.jpg?v={SITE['그림판']}", "og:image:width": "1200", "og:image:height": "630", "og:image:alt": "INDEX : HOBBY 취미 자판기"}
    lines = [f'<meta name="description" content="{html.escape(about)}">', '<meta name="twitter:card" content="summary_large_image">']
    lines += [f'<meta property="{name}" content="{html.escape(value)}">' for name, value in tags.items()]
    lines += [f'<meta name="{name}" content="{html.escape(SITE[key])}">' for name, key in (("feedback-hobby", "취미신청"), ("feedback-opinion", "의견")) if SITE[key].startswith("https://")]
    return (HERE / "web.html").read_text(encoding="utf-8").replace("<!--공유 정보-->", "\n".join(lines), 1)


async def page(request: Request) -> Response:
    return HTMLResponse(page_text(), headers={"Cache-Control": "no-store"})


async def state(request: Request) -> Response:
    """전에 저장한 정보가 있는지만 알려 준다. 다른 사람이 켰을 수 있으니 내용은 보내지 않는다."""
    questions = await call(request, "get_questions")
    return JSONResponse({"app": "hobby", "saved": bool(questions["이미_저장된_정보"]), "answered": len(questions["답하지_않은_단계"]) < 4})


async def setup(request: Request) -> Response:
    """챗봇과 같은 질문지와 취미마다의 특징을 준다."""
    steps = [await call(request, "get_questions", step=n) for n in range(1, 6)]
    return JSONResponse({
        "greeting": steps[0]["시작말"], "questions": [s["질문"] for s in steps],
        "traits": {h["이름"]: traits(h) for h in read_csv("hobbies.csv")},
    })


async def profile(request: Request) -> Response:
    """저장된 답변. 사용자가 고치겠다고 골랐을 때만 화면이 부른다."""
    me = (await call(request, "get_questions"))["이미_저장된_정보"]
    return JSONResponse({key: value for key, value in me.items() if key != "my_list"})


async def forget(request: Request) -> Response:
    await request.json()
    await call(request, "save_profile", forget=["답변"])
    return JSONResponse({"ok": True})


async def opinion(request: Request) -> Response:
    """하고 있거나 그만둔 취미가 어땠는지 저장한다. 아쉬운 점만 있으면 별로였던 것으로 본다."""
    body = await request.json()
    hobby = {key: body[key] for key in ("name", "comment", "liked", "disliked", "wanted") if body.get(key)}
    hobby["feeling"] = "별로" if (body.get("whole") or body.get("disliked") and not body.get("liked") and not body.get("wanted")) else "좋음"
    await call(request, "save_profile", hobbies=[hobby])
    return JSONResponse({"ok": True})


async def recommend(request: Request) -> Response:
    """취향을 저장하고 맞는 취미를 묶음별로 준다. 취향이 비어 있으면 저장된 것을 쓴다."""
    body = await request.json()
    if "profile" in body:
        await call(request, "save_profile", **(body["profile"] | {"forget": ["답변"]}))
    options = {"tastes": body.get("tastes", []), "without_questions": True, "limit": SHELF}
    if body.get("category"):
        options["category"] = body["category"]
    result = await call(request, "recommend_hobbies", **options)
    mine = await call(request, "update_my_list")
    if body.get("category"):  # 칸을 채우려고 안 맞는 취미까지 넣지 않는다
        result["묶음"][0]["추천"] = [h for h in result["묶음"][0]["추천"] if h["점수"] >= 0]
    groups = [g for g in result["묶음"] if g["추천"]]
    # 포스터에는 화면에 먼저 나오는 첫 묶음의 세 가지까지만 넣는다. 모자라도 다른 묶음에서 채우지 않는다. 한 번 정한 것을 화면과 저장에 함께 쓴다.
    numbers = [h["번호"] for h in groups[0]["추천"]][:taste.COUNT] if groups else []
    me = (await call(request, "get_questions"))["이미_저장된_정보"] or {}
    return JSONResponse({
        "groups": groups, "poster": {"items": [{"번호": n} for n in numbers]} | taste.choose(me, numbers, result.get("응답", "취향")), "excluded": result["제외"], "wishes": result["해보고_싶은_취미"],
        "note": result["시간_특이사항"], "mine": mine["내_취미_목록"],
    })


async def shuffle(request: Request) -> Response:
    """조건 없이 아무 취미나 진열한다."""
    result = await call(request, "get_cards", count=SHELF)
    return JSONResponse({"cards": result["카드"]})


async def collection(request: Request) -> Response:
    mine = (await call(request, "update_my_list"))["내_취미_목록"]
    names = mine["하고_있는_취미"] + mine["해보고_싶은_취미"] + mine["추천받은_취미"] + mine["해_본_취미"]
    found = await call(request, "get_cards", names=names or ["없음"])
    others = found["없는_이름"] if names else []
    return JSONResponse({"cards": found["카드"], "others": others, "mine": mine, "total": found["전체_개수"]})


async def object_image(request: Request) -> Response:
    """취미의 오브제 그림. 있는 번호의 파일만 보낸다."""
    number = request.path_params["number"]
    if number not in {h["번호"] for h in read_csv("hobbies.csv")}:
        return Response(status_code=404)
    return FileResponse(OBJECTS / f"{number}.webp", media_type="image/webp", headers={"Cache-Control": "public, max-age=3600, s-maxage=86400"})


async def my_list(request: Request) -> Response:
    body = await request.json()
    result = await call(request, "update_my_list", add=body.get("add", []), remove=body.get("remove", []))
    return JSONResponse(result["내_취미_목록"])


async def memo(request: Request) -> Response:
    """메모지를 브라우저로 보낸다. ?save=1 이면 다운로드된다."""
    text = (await call(request, "make_memo"))["메모"]
    kind = "jpg" if request.path_params["kind"] == "jpg" else "txt"
    if kind == "jpg":
        picture = io.BytesIO()
        draw_memo(text, picture)
        body, media = picture.getvalue(), "image/jpeg"
    else:
        body, media = text.encode("utf-8-sig"), "text/plain; charset=utf-8"
    headers = {"Cache-Control": "no-store"}
    if request.query_params.get("save"):
        headers["Content-Disposition"] = f"attachment; filename=\"index-hobby.{kind}\"; filename*=UTF-8''{quote('INDEX_HOBBY_컬렉션.' + kind)}"
    return Response(body, media_type=media, headers=headers)


async def erase(request: Request) -> Response:
    await request.json()  # 다른 사이트가 몰래 부르지 못하게 JSON 요청만 받는다
    await call(request, "save_profile", forget=["전부"])
    return JSONResponse({"ok": True})


async def wrong(request: Request, error: Exception) -> Response:
    print("오류:", error)
    return JSONResponse({"error": "처리하지 못했어요. 입력한 내용을 확인하고 다시 눌러 주세요."}, status_code=400)


class JsonOnly:
    """POST는 JSON만 받는다. 다른 웹사이트는 허락 없이 이 형식을 보낼 수 없다. 수신거부(/stop)는 메일 앱이 부르므로 뺀다."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] == "POST" and scope["path"] != "/stop":
            if not dict(scope["headers"]).get(b"content-type", b"").startswith(b"application/json"):
                return await JSONResponse({"error": "JSON만 받아요"}, status_code=415)(scope, receive, send)
        await self.app(scope, receive, send)


@asynccontextmanager
async def lifespan(app: Starlette):
    async with Client(StdioServerParameters(command=sys.executable, args=[str(SERVER)])) as mcp:
        app.state.mcp = mcp
        # 이 컴퓨터에서는 B안을 시험용 저장소로 연다. INDEX_EDITION=free면 A안, order면 보류한 주문 시험이다.
        os.environ.setdefault("INDEX_EDITION", "preorder")
        if os.environ["INDEX_EDITION"] == "order":
            from shop.order_routes import open_test_shop

            open_test_shop(app, HERE.parent / "shop_data")
        elif os.environ["INDEX_EDITION"] == "preorder":
            app.state.db = Database(HERE.parent / "shop_data" / "signups.db")
            app.state.signups = Signups(app.state.db)
        print(f"\n준비됐어요! 브라우저 주소창에 이 주소를 치세요: {ADDRESS}")
        print("이 창을 닫으면 꺼집니다.\n")
        if "--no-open" not in sys.argv:
            threading.Timer(1, webbrowser.open, [ADDRESS]).start()
        yield


app = Starlette(
    routes=[
        Route("/", page),
        Route("/api/state", state),
        Route("/api/setup", setup),
        Route("/api/profile", profile),
        Route("/api/forget", forget, methods=["POST"]),
        Route("/api/opinion", opinion, methods=["POST"]),
        Route("/api/recommend", recommend, methods=["POST"]),
        Route("/api/random", shuffle),
        Route("/api/collection", collection),
        Route("/object/{number}.webp", object_image),
        Route("/api/list", my_list, methods=["POST"]),
        Route("/api/erase", erase, methods=["POST"]),
        Route("/memo.{kind}", memo),
        *shop.routes(call),
    ],
    middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"]), Middleware(JsonOnly)],
    exception_handlers={ValueError: wrong, OSError: wrong},
    lifespan=lifespan,
)


def already_on() -> bool:
    try:
        with urllib.request.urlopen(f"{ADDRESS}/api/state", timeout=5) as answer:
            return json.load(answer).get("app") == "hobby"
    except (OSError, ValueError):
        return False


if __name__ == "__main__":
    if already_on():
        print(f"이미 켜져 있어요: {ADDRESS}")
        webbrowser.open(ADDRESS)
    else:
        uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
