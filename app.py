"""인터넷에 배포하는 버전. Vercel이 이 파일의 app을 찾아 실행한다. 내 컴퓨터에서는 start.bat을 쓴다.

여러 사람이 쓰기 때문에 서버에는 아무것도 저장하지 않는다. 각자의 정보는 자기 브라우저에만 있고,
요청할 때마다 함께 보내면 서버는 계산만 해서 돌려준다. 추천은 mcp_server의 도구를 그대로 쓴다.
"""

import copy
import json
import os
import sys
import time
from contextvars import ContextVar
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "mcp_client"), str(HERE / "mcp_server")]
os.environ["TZ"] = "Asia/Seoul"  # 메모지 날짜를 한국 시간으로
if hasattr(time, "tzset"):
    time.tzset()

import server as tools  # noqa: E402
import web  # noqa: E402
from shop.guard import Calm  # noqa: E402
from mcp import Client  # noqa: E402
from starlette.applications import Starlette  # noqa: E402
from starlette.middleware import Middleware  # noqa: E402
from starlette.requests import Request  # noqa: E402
from starlette.responses import HTMLResponse, JSONResponse  # noqa: E402
from starlette.routing import Route  # noqa: E402

LIMIT = 100_000  # 한 사람이 보낼 수 있는 정보의 크기(바이트)
# 지금 요청을 보낸 사람의 정보. 요청마다 따로라서 다른 사람과 섞이지 않는다.
person: ContextVar[dict] = ContextVar("person")


def load() -> dict:
    return tools.rec.new_names(copy.deepcopy(person.get()["me"]))


def store(me: dict) -> None:
    person.get().update(me=me, changed=True)


class NoFile:
    """파일 대신 쓴다. 지우면 그 사람의 정보를 비우고, 쓰기는 하지 않는다."""

    def unlink(self, missing_ok: bool = False) -> None:
        store({})

    def write_text(self, *args, **kwargs) -> None:
        pass


tools.load, tools.store, tools.PROFILE, tools.MEMO = load, store, NoFile(), NoFile()


class InProcess:
    """MCP 서버를 따로 켜지 않고 같은 프로그램 안에서 연결한다."""

    async def call_tool(self, name: str, arguments: dict):
        async with Client(tools.server) as mcp:
            return await mcp.call_tool(name, arguments)


class Envelope:
    """브라우저가 {"me": 내 정보, "body": 내용}으로 보낸 것을 풀고, 바뀐 정보를 답에 함께 담는다."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        box = {"me": {}, "changed": False}
        person.set(box)
        if scope["method"] != "POST" or scope["path"] == "/stop":  # 수신거부는 메일 앱이 정해진 형식으로 부른다
            return await self.app(scope, receive, send)

        raw = b""
        async for part in Request(scope, receive).stream():
            raw += part
            if len(raw) > LIMIT:
                return await JSONResponse({"error": "내용이 너무 길어요. 조금 줄여 주세요."}, status_code=413)(scope, receive, send)
        try:
            letter = json.loads(raw)
            box["me"], body = letter.get("me") or {}, letter.get("body")
            if not isinstance(box["me"], dict):
                raise ValueError
        except (ValueError, AttributeError):
            return await JSONResponse({"error": "처리하지 못했어요."}, status_code=400)(scope, receive, send)

        data = json.dumps(body).encode()

        async def reread():
            return {"type": "http.request", "body": data, "more_body": False}

        inner = {**scope, "method": "GET" if body is None else "POST"}
        if not scope["path"].startswith("/api/"):  # 메모지 파일은 그대로 보낸다
            return await self.app(inner, reread, send)

        status, answer = 200, b""

        async def catch(message):
            nonlocal status, answer
            if message["type"] == "http.response.start":
                status = message["status"]
            else:
                answer += message.get("body", b"")

        await self.app(inner, reread, catch)
        try:
            result = json.loads(answer)
        except ValueError:
            result = {"error": "처리하지 못했어요."}
        if status < 400:
            result = {"data": result, "me": box["me"] if box["changed"] else None}
        await JSONResponse(result, status_code=status, headers={"Cache-Control": "no-store"})(scope, receive, send)


async def wrong(request: Request, error: Exception) -> JSONResponse:
    """입력한 내용이 기록에 남지 않게 오류 종류만 적는다."""
    print("오류:", type(error).__name__)
    return JSONResponse({"error": "처리하지 못했어요. 입력한 내용을 확인하고 다시 눌러 주세요."}, status_code=400)


PAGE = web.page_text().replace('<html lang="ko">', '<html lang="ko" data-online>', 1)


async def page(request: Request) -> HTMLResponse:
    """누구에게나 같은 화면이라 Vercel이 보관했다가 바로 준다. 서버가 잠들어 있어도 첫 화면은 기다리지 않는다."""
    return HTMLResponse(PAGE, headers={"Cache-Control": "public, max-age=0, s-maxage=3600, stale-while-revalidate=86400"})


app = Starlette(
    routes=[Route("/", page), *[r for r in web.app.routes if r.path != "/"]],
    middleware=[Middleware(Calm), Middleware(web.JsonOnly), Middleware(Envelope)],
    exception_handlers=dict.fromkeys((ValueError, OSError, KeyError, TypeError, AttributeError), wrong),
)
app.state.mcp = InProcess()
web.shop.open_online(app)
