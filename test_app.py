"""배포용 app.py 시험. 두 사람이 동시에 써도 정보가 섞이지 않고, 서버에 아무것도 남지 않는지 본다."""

import asyncio
import io
import json
from pathlib import Path

import httpx2 as httpx
from PIL import Image

from app import app
from mcp_client.poster import RANKS, SITE
from mcp_client.web import page_text

HERE = Path(__file__).resolve().parent


class Visitor:
    """브라우저 한 대. 내 정보를 직접 들고 있다."""

    def __init__(self, web):
        self.web, self.me = web, None

    async def api(self, path, body=None):
        answer = await self.web.post(path, json={"me": self.me, "body": body})
        assert answer.status_code == 200, answer.text
        result = answer.json()
        self.me = result["me"] if result["me"] is not None else self.me
        return result["data"]


async def main():
    before = {p.name for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in str(p)}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test") as web:
        assert "data-online" in (await web.get("/")).text
        text = (await web.get("/")).text
        assert all(color in text for color in RANKS)  # 화면의 번호 탭과 포스터의 순위 탭은 같은 색이다
        assert not any(word in text for word in ("지금 조건에는 걸려요", "걸리는 점이 있어요", "지금 조건으로 할 수 있어요"))  # 희망 취미를 할 수 있는지 단정하지 않는다
        kept = {key: SITE[key] for key in ("취미신청", "의견")}
        SITE.update({"취미신청": "https://example.com/form?a=1&b=2", "의견": "javascript:alert(1)"})  # 설문 주소는 https만 넣는다
        text = page_text()
        SITE.update(kept)
        assert '<meta name="feedback-hobby" content="https://example.com/form?a=1&amp;b=2">' in text and '<meta name="feedback-opinion"' not in text
        assert (await web.get("/object/069.webp")).status_code == 200
        a, b = Visitor(web), Visitor(web)

        async def use(who, name, wish):
            await who.api("/api/recommend", {"profile": {"hobbies": [{"name": name, "feeling": "좋음", "doing": True}], "monthly_budget_max": 10}})
            await who.api("/api/list", {"add": [{"name": wish, "status": "해보고싶음"}]})
            return (await who.api("/api/collection"))["mine"]

        for _ in range(3):  # 동시에 여러 번
            first, second = await asyncio.gather(use(a, "독서", "도예"), use(b, "수영", "별 보기"))
            assert first["하고_있는_취미"] == ["독서"] and first["해보고_싶은_취미"] == ["도예"], first
            assert second["하고_있는_취미"] == ["수영"] and second["해보고_싶은_취미"] == ["별 보기"], second
        assert (await Visitor(web).api("/api/state")) == {"app": "hobby", "saved": False, "answered": False}  # 처음 온 사람
        for kind, start in (("txt", b"\xef\xbb\xbf"), ("jpg", b"\xff\xd8")):
            memo = await web.post(f"/memo.{kind}", json={"me": a.me})
            assert memo.status_code == 200 and memo.content.startswith(start)
            assert kind == "jpg" or ("독서" in memo.text and "수영" not in memo.text)
        made = await a.api("/api/recommend", {"profile": {"hobbies": [{"name": "독서", "feeling": "좋음", "liked": ["이야기"], "comment": "비밀스러운 고민"}], "monthly_budget_max": 5}})
        shown = [h["번호"] for g in made["groups"] for h in g["추천"]]
        assert [x["번호"] for x in made["poster"]["items"]] == shown[:3] and "비밀" not in json.dumps(made["poster"], ensure_ascii=False) and "비밀" in json.dumps(a.me, ensure_ascii=False)
        for body in (made["poster"], {"items": [{"번호": "036", "묶음": "예전 화면", "이유": "가"}]}, {"items": [{"번호": f"{n + 36:03}"} for n in range(12)], "타이틀": "없음", "근거": "답|<b>"}):
            sheet = await web.post("/result.jpg", json={"me": None, "body": body})
            assert sheet.status_code == 200 and Image.open(io.BytesIO(sheet.content)).size == (3508, 2480) and sheet.headers["cache-control"] == "no-store"
        for bad in ({"items": []}, {"items": [{"번호": "035"}]}, {"items": [{"번호": "../x"}]}, {"items": [{"번호": "036"}] * 2}, {}, None):
            assert (await web.post("/result.jpg", json={"me": None, "body": bad})).status_code in (400, 405), bad
        await a.api("/api/forget", {})
        assert (await a.api("/api/collection"))["mine"]["해보고_싶은_취미"] == ["도예"]  # 답변만 지우면 목록은 남는다
        await a.api("/api/erase", {})
        assert a.me == {} and b.me["my_list"]
        c = Visitor(web)  # 예전 이름으로 저장한 사람
        c.me = {"hobbies": [{"name": "TRPG", "feeling": "좋음", "doing": True}], "my_list": [{"name": "역사·과학 파고들기", "status": "해보고싶음", "added": "2026-12-01"}]}
        kept = await c.api("/api/collection")
        assert not kept["others"] and kept["mine"]["해보고_싶은_취미"] == ["역사 탐구", "과학 탐구"], kept["mine"]
        assert {x["번호"] for x in kept["cards"]} == {"058", "078", "093"}
        for bad in ({"me": [1]}, {"me": {"hobbies": 3}}, [], {"me": {"a": "x" * 200_000}}):
            answer = await web.post("/api/collection", json=bad)
            assert 400 <= answer.status_code < 500, (str(bad)[:40], answer.status_code)
    after = {p.name for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in str(p)}
    assert before == after, after - before
    print("배포용 확인 통과")


if __name__ == "__main__":
    asyncio.run(main())
