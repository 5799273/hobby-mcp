"""서버를 MCP로 연결해 전체 흐름을 시험한다. 내 정보를 건드리지 않게 복사본에서 한다. 실행: python test_server.py"""

import asyncio
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

from mcp import Client, StdioServerParameters

SOURCE = Path(__file__).resolve().parent / "mcp_server"
TOOLS = {"get_questions", "save_profile", "recommend_hobbies", "update_my_list", "make_memo", "get_cards"}
INNER = {"name", "feeling", "liked", "disliked", "comment", "when", "company", "energy", "place", "days", "time_of_day", "minutes"}


async def call(mcp, name, **args):
    result = await mcp.call_tool(name, args)
    text = "\n".join(p.text for p in result.content if p.type == "text")
    return text if result.is_error else json.loads(text)


def names(result) -> list[str]:
    return [h["이름"] for group in result["묶음"] for h in group["추천"]]


def show(title, result):
    print(f"\n[{title}]")
    for group in result["묶음"]:
        print(f"  {group['제목']}: {', '.join(h['이름'] for h in group['추천'])}")


async def check_tools(mcp, rec):
    tools = {t.name: t for t in (await mcp.list_tools()).tools}
    assert set(tools) == TOOLS
    for t in tools.values():  # AI 쪽에서 받아 주는 항목 이름인가
        assert all(re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", k) for k in t.input_schema["properties"])
    listed = set(tools["save_profile"].description.split("특징 낱말:")[1].split())
    assert listed == rec.all_traits(), listed ^ rec.all_traits()  # 설명의 낱말이 데이터와 같은가

    fields = set(tools["save_profile"].input_schema["properties"])
    for step in range(1, 6):
        q = await call(mcp, "get_questions", step=step)
        assert q["단계"] == step and 1 <= len(q["질문"]) <= 4
        for one in q["질문"]:
            assert len(one["선택지"]) <= 4 and one["질문"] in q["작성양식"]
            used = set(re.findall(r"[a-z_]{4,}", one["저장하는법"])) - {"category", "recommend_hobbies", "doing", "true"}
            assert used - INNER <= fields, used  # 저장하는 법에 적힌 항목이 정말 있는가


async def check_cards(start):
    """INDEX 카드 꺼내기와 실내 조건"""
    async with Client(start) as mcp:
        r = await call(mcp, "get_cards", names=["도예", "없는취미"])
        assert [c["이름"] for c in r["카드"]] == ["도예"] and r["없는_이름"] == ["없는취미"]
        everything = (await call(mcp, "get_cards", count=r["전체_개수"]))["카드"]
        assert len({c["번호"] for c in everything}) == len(everything) == r["전체_개수"]
        assert all(c["준비물"] and c["시작방법"] and c["실내외"] in {"실내", "실외", "둘다"} for c in everything)
        await call(mcp, "save_profile", indoor="실내")
        r = await call(mcp, "recommend_hobbies", without_questions=True, limit=12)
        assert names(r) and all(h["실내외"] != "실외" for group in r["묶음"] for h in group["추천"])
        await call(mcp, "save_profile", forget=["전부"])


async def check_flow(start):
    """취미 -> 성향 -> 시간 -> 예산 -> 추천 -> 고르기 -> 목록에 담기"""
    async with Client(start) as mcp:
        r = await call(mcp, "recommend_hobbies")
        assert r["묶음"] == [] and "get_questions" in r["안내"]
        assert names(await call(mcp, "recommend_hobbies", without_questions=True))

        q = await call(mcp, "get_questions")
        assert q["주제"] == "내 취미" and q["답하지_않은_단계"] == [1, 2, 3, 4]
        print(q["작성양식"])
        why = "조용히 이야기에 빠져드는 순간이 좋아"
        await call(mcp, "save_profile", direction="둘다",
                   hobbies=[{"name": "독서", "feeling": "좋음", "liked": ["이야기", "정적"], "comment": why}])
        # 아쉬운 점만 나중에 더해도 좋아하는 이유가 남는가
        r = await call(mcp, "save_profile", hobbies=[{"name": "독서", "feeling": "좋음", "disliked": ["혼자"]}])
        assert r["저장된_정보"]["hobbies"][0]["comment"] == why and r["저장된_정보"]["hobbies"][0]["liked"]

        q = await call(mcp, "get_questions")
        assert q["주제"] == "성향" and q["기존_취미의_성격"][0]["정적동적"] == "정적"
        await call(mcp, "save_profile", energy="상관없음", cases=[
            {"when": "정적일때", "company": "혼자"}, {"when": "동적일때", "company": "같이"}])
        assert (await call(mcp, "get_questions"))["주제"] == "시간"
        note = "화·목은 저녁 8시 이후, 토요일 오후. 시험 기간에는 어려워"
        await call(mcp, "save_profile", time_note=note, free_slots=[
            {"days": ["화", "목"], "time_of_day": "저녁", "minutes": 120}, {"days": ["토"], "time_of_day": "오후", "minutes": 180}])
        assert (await call(mcp, "get_questions"))["주제"] == "예산과 거리"
        r = await call(mcp, "save_profile", monthly_budget_comfortable=5, monthly_budget_max=10, starting_budget_max=10)
        assert r["답하지_않은_단계"] == []

    async with Client(start) as mcp:  # 서버를 껐다 켜도 기억하는가
        both = await call(mcp, "recommend_hobbies")
        show("둘 다", both)
        assert {h["정적동적"] for g in both["묶음"] for h in g["추천"]} >= {"정적", "동적"}  # 답한 경우가 모두 나오는가
        assert all(h["함께"] != "혼자" for g in both["묶음"] for h in g["추천"] if h["정적동적"] == "동적")
        assert len(both["묶음"]) == 4 and len(names(both)) == len(set(names(both))) and "독서" not in names(both)
        for h in (h for g in both["묶음"] for h in g["추천"]):
            assert h["월비용_만원"] <= 10 and h["시작비용_만원"] <= 10 and h["할_수_있는_때"] and h["점수"] >= 0
        await call(mcp, "save_profile", direction="이어지는것")
        similar = await call(mcp, "recommend_hobbies")
        show("비슷한 것", similar)
        await call(mcp, "save_profile", direction="새로운것")
        fresh = await call(mcp, "recommend_hobbies")
        show("다른 것", fresh)
        assert similar["묶음"][0]["제목"].startswith("지금 취미") and fresh["묶음"][0]["제목"].startswith("새로운")
        assert all(h["대분류"] != "감상" for g in fresh["묶음"] for h in g["추천"])

        sport = await call(mcp, "recommend_hobbies", category="운동", tastes=["맞대결", "실내", "없는말"])
        show("운동", sport)
        assert sport["모르는_취향"] == ["없는말"] and all(h["대분류"] == "운동" for h in sport["묶음"][0]["추천"])

        # 자격증을 딸 수 있는 취미만
        await call(mcp, "save_profile", direction="둘다")
        cert = await call(mcp, "recommend_hobbies", certificate_only=True)
        show("자격증", cert)
        assert names(cert) and all(h["자격증"] for g in cert["묶음"] for h in g["추천"])
        assert any(not h["자격증"] for g in (await call(mcp, "recommend_hobbies"))["묶음"] for h in g["추천"])  # 저장되지 않는다

        # 하는중 / 해보고싶음 / 추천받음을 구분해 담는다
        a, b, c = names(await call(mcp, "recommend_hobbies"))[:3]
        r = await call(mcp, "update_my_list", add=[
            {"name": a, "status": "하는중"}, {"name": b, "status": "해보고싶음"}, {"name": c, "status": "추천받음"},
            {"name": "캠핑", "status": "해보고싶음"}, {"name": "없는취미", "status": "추천받음"}])
        mine = r["내_취미_목록"]
        assert mine["하고_있는_취미"] == [a] and mine["해보고_싶은_취미"] == [b, "캠핑"]
        assert mine["추천받은_취미"] == [c, "없는취미"] and mine["해_본_취미"] == ["독서"] and r["데이터에_없는_이름"] == ["없는취미"]
        again = await call(mcp, "recommend_hobbies")
        assert not {a, b} & set(names(again)) and c in names(again)  # 추천받기만 한 것은 다시 나올 수 있다
        wishes = {w["이름"]: w["조건"] for w in again["해보고_싶은_취미"]}
        assert wishes == {b: "조건에 맞음", "캠핑": "가능한 요일·시간대에 안 맞음"}  # 조건에 안 맞아도 빼지 않고 알려 준다
        assert again["시간_특이사항"] == note
        await call(mcp, "save_profile", hobbies=[{"name": "독서", "feeling": "좋음", "doing": True}])
        r = await call(mcp, "update_my_list", add=[{"name": b, "status": "하는중"}], remove=["없는취미", "안담은것"])
        assert r["내_취미_목록"]["하고_있는_취미"] == [a, b, "독서"] and r["목록에_없어서_못_뺀_것"] == ["안담은것"]
        assert isinstance(await call(mcp, "update_my_list", add=[{"name": a, "status": "모름"}]), str)

    async with Client(start) as mcp:
        memo = await call(mcp, "make_memo")
        print("\n" + memo["메모"])
        assert why in memo["메모"] and note in memo["메모"] and "캠핑" in memo["메모"] and "5만 원" in memo["메모"]
        assert Path(memo["파일"]).read_text(encoding="utf-8") == memo["메모"]
        assert (await call(mcp, "update_my_list"))["내_취미_목록"]["해보고_싶은_취미"] == ["캠핑"]
        r = await call(mcp, "save_profile", forget=["my_list"])
        assert len(r["저장된_정보"]["my_list"]) == 4
        r = await call(mcp, "save_profile", forget=["답변"])  # 질문지만 다시 하면 목록은 남는다
        assert r["답하지_않은_단계"] == [1, 2, 3, 4] and len(r["저장된_정보"]["my_list"]) == 4
        assert "안내" in await call(mcp, "recommend_hobbies")
        r = await call(mcp, "save_profile", forget=["전부"])  # 전부 지우면 파일도 남지 않는다
        assert r["저장된_정보"] == {} and not (Path(start.args[0]).parent / "my_profile.json").exists()
        assert not Path(memo["파일"]).exists()  # 메모지에도 남지 않는다
        assert "아직 저장된 내용이 없어요" in (await call(mcp, "make_memo"))["메모"]
        assert not any((await call(mcp, "update_my_list"))["내_취미_목록"].values())


async def check_wrong_input(start, folder):
    async with Client(start) as mcp:
        bad = await call(mcp, "save_profile", hobbies=[{"name": "독서", "feeling": "좋음", "liked": ["조용함"]}])
        assert bad["결과"] == "저장하지 않음" and bad["모르는_특징"] == ["조용함"]
        assert isinstance(await call(mcp, "save_profile", energy="빠름"), str)  # 없는 값은 오류
        assert not (folder / "my_profile.json").exists()


def check_cases(rec):
    """경우마다 다른 선호"""
    table = {h["이름"]: h for h in rec.read_csv("hobbies.csv")}
    slots = [{"days": ["화"], "time_of_day": "저녁", "minutes": 120}, {"days": ["토"], "time_of_day": "오후", "minutes": 180}]
    top = rec.recommend({"free_slots": slots, "cases": [
        {"when": "정적일때", "company": "혼자"}, {"when": "동적일때", "company": "같이"}]}, limit=10)["추천"]
    kinds = {(table[h["이름"]]["정적동적"], table[h["이름"]]["함께"]) for h in top}
    assert ("정적", "같이") not in kinds and ("동적", "혼자") not in kinds and {k[0] for k in kinds} >= {"정적", "동적"}
    top = rec.recommend({"free_slots": slots, "cases": [
        {"when": "평일", "place": "집", "energy": "정적"}, {"when": "주말", "place": "밖", "energy": "동적"}]}, limit=10)["추천"]
    for h in top:
        day = "평일에" if table[h["이름"]]["장소"] == "집" else "주말에"
        assert any(day in why for why in h["이유"]), h


async def main() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        folder = Path(temp) / "mcp_server"
        shutil.copytree(SOURCE, folder, ignore=shutil.ignore_patterns("my_profile*", "__pycache__"))
        sys.path.insert(0, str(folder))
        import recommend as rec

        start = StdioServerParameters(command=sys.executable, args=[str(folder / "server.py")])
        async with Client(start) as mcp:
            await check_tools(mcp, rec)
        await check_wrong_input(start, folder)
        await check_cards(start)
        await check_flow(start)
        check_cases(rec)
    print("\n모든 확인 통과")


if __name__ == "__main__":
    asyncio.run(main())
