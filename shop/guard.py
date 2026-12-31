"""짧은 시간에 너무 많이 부르는 것을 막는다. 서버 한 대 안에서만 세므로 Vercel의 방화벽과 함께 쓴다."""

import os
import time
from hashlib import sha256

from starlette.responses import JSONResponse

EACH = 300  # 한 주소가 1분에 부를 수 있는 횟수. 휴대폰은 여럿이 한 주소를 함께 쓰기도 해서 넉넉하게 둔다


def address(scope) -> str:
    """방문자의 인터넷 주소. Vercel 안에서는 Vercel이 적어 준 것만 믿는다."""
    if os.environ.get("VERCEL"):
        return dict(scope["headers"]).get(b"x-real-ip", b"").decode("latin-1")
    return (scope.get("client") or ("",))[0]


def hidden(who: str, secret: str, hour: str) -> str:
    """인터넷 주소를 알아볼 수 없게 바꾼다. 시간이 바뀌면 같은 주소도 다른 값이 된다."""
    return sha256(f"{secret}|{hour}|{who}".encode()).hexdigest()[:32]


class Calm:
    def __init__(self, app):
        self.app, self.minute, self.calls = app, 0, {}

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] == "POST":
            minute, who = int(time.time() // 60), address(scope)
            if minute != self.minute:
                self.minute, self.calls = minute, {}
            self.calls[who] = self.calls.get(who, 0) + 1
            if self.calls[who] > EACH:
                return await JSONResponse({"error": "잠시 쉬었다가 다시 눌러 주세요."}, status_code=429, headers={"Retry-After": "60"})(scope, receive, send)
        await self.app(scope, receive, send)
