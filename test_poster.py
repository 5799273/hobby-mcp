"""추천 결과 포스터 시험. 실행: python test_poster.py
취미 98개와 타이틀·해석의 모든 조합이 칸 안에 들어가는지, 타이틀과 해석이 답에 없는 것을 지어내지 않는지, 점수 순서가 지켜지는지 본다."""

from itertools import combinations

from mcp_client import poster, taste
from mcp_client.poster import SANS, SERIF, font, words
from mcp_client.result import FULL, GAP, HIGH, NOTE, SIDE, STORY, WIDE, compose, lines_of
from mcp_server.recommend import answered, pick_best, recommend_groups, traits

ALL, ROOM = list(taste.hobbies()), WIDE - 2 * SIDE


def data():
    notes, rows = taste.notes(), taste.titles().values()
    assert list(notes) == ALL == list(words()) == list(taste.tries()) and len(ALL) == len(set(notes.values())) == 98 and "099" not in ALL
    assert all(35 <= len(n) <= 55 for n in notes.values()), [n for n in notes.values() if not 35 <= len(n) <= 55]
    assert len(rows) == 24 and len({r["타이틀"] for r in rows}) == 24
    known = {t for h in taste.hobbies().values() for t in traits(h)}
    assert taste.LIKED.keys() <= known and all(r["필수"] <= r["응답"] <= known | {"새로운것"} for r in rows)


def numbers():
    """글자 그림에 미리 그려 둔 번호가 표의 번호와 같은지 본다. 번호를 바꾸고 make_type.py를 실행하지 않으면 여기서 걸린다."""
    seen = {}
    for n, number in enumerate(ALL):
        x, y, _, below = poster.tags(n)[1]
        for left, right, digit in ((254, 291, number[1]), (291, 330, number[2])):  # 십의 자리, 일의 자리
            seen.setdefault((left, digit), set()).add(poster.types().crop((x + left, y, x + right, below)).tobytes())
    assert len(seen) == 20 and all(len(s) == 1 for s in seen.values()) and len(set.union(*seen.values())) == 20, "make_type.py를 다시 실행해 주세요."


def sentences():
    """첫 문장 전부와, 취미 두 개로 만드는 제안 전부. 모두 한 줄이고 말이 겹치지 않는다."""
    face, tries = font(SERIF, STORY), taste.tries().values()
    first = {taste.opening(f"좋은점|{n}|{t}") for n in ("", *ALL) for t in taste.LIKED} | {taste.opening(f"좋은점||{a},{b}") for a, b in combinations(taste.LIKED, 2)}
    first |= {taste.opening(f"희망|{t}") for t in ("", *taste.SEEING)} | set(taste.SAID.values())
    assert "" not in first and not any("하셨지요" in s or "에서 바깥에서" in s or "에서 물에서" in s for s in first)
    longest = max(tries, key=lambda x: len(x[0]))[0], max(tries, key=lambda x: len(x[1]))[1]
    said = first | {f"{a}, {b}는 건 어떨까요?" for a, _ in tries for _, b in tries}
    assert all(len(lines_of(f"{a} {longest[0]}, {longest[1]}세요.", SERIF, STORY, ROOM)) <= 2 for a, _ in tries)
    long = [s for s in said if face.getlength(s) / 2 > ROOM]
    assert not long, long[:3]
    for note in taste.notes().values():
        lines = lines_of(note, SANS, NOTE, (ROOM - 2 * GAP) / 3)
        assert len(lines) <= 3 and len(lines[-1]) > 4 and " ".join(lines) == note, lines
    return len(said)


def drawing():
    """모든 취미를 세 개, 두 개, 한 개짜리로 그리고 모든 타이틀을 한 번 이상 그린다. 소개와 하단 주소 사이도 잰다."""
    small, sizes, gaps = 90, [], []
    for size in (3, 2, 1):
        for n in range(0, len(ALL), size):
            numbers = ALL[n:n + size]
            title = str(n // size % 23 + 1)
            _, where = compose(numbers, title, "답|정적일때 혼자", ("취향", "없음", "조건")[n // size % 3] if size < 3 else "취향")
            assert size < 3 or where["타이틀"] == taste.titles()[title]["타이틀"]
            assert where["타이틀 폭"] <= where["폭"] * FULL + 1 and len(where["해석"]) <= 2 and max(where["해석 폭"]) <= where["폭"], where
            small = min(small, where["타이틀 크기"])
            for item in where["취미"]:
                (a, b, c, d), (e, f, g, h) = item["그림"], item["칸"]
                assert e <= a and f <= b and c <= g and d <= h, (numbers, item)
                assert item["이름 폭"] <= where["칸 폭"] and max(item["소개 폭"]) <= where["칸 폭"] and item["이름"] >= 28, item
                gaps.append(HIGH - 64 - 25 - item["끝"])
                if size == 3:
                    sizes.append(((c - a) * (d - b) / ((g - e) * (h - f))) ** 0.5)
    assert len(sizes) == len(ALL) and min(gaps) >= 60, min(gaps)
    return small, min(sizes), max(sizes), min(gaps)


def mine(name, **more):
    return {"name": name, "feeling": "좋음"} | more


def choosing():
    def pick(me, *numbers, kind="취향"):
        got = taste.choose(me, list(numbers), kind)
        page = taste.story(got["타이틀"], got["근거"], list(numbers), kind)
        return got["타이틀"], page["타이틀"], page["해석"]

    alone, crowd = {"cases": [{"when": "정적일때", "company": "혼자"}]}, {"cases": [{"when": "정적일때", "company": "같이"}]}
    assert pick(alone, "037", "056", "030")[0] != "16" and pick(crowd, "030", "029", "056")[0] != "15"  # 추천과 어긋나면 쓰지 않는다
    assert pick({"energy": "정적"}, "030", "029", "061")[0] == "24"  # 고른 답 하나로 깊이 좋아한다고 하지 않는다
    for more in ({}, {"doing": True}, {"doing": False}):  # 하고 있거나 해 봤다는 것만으로 선호를 짐작하지 않는다
        assert pick({"hobbies": [mine("독서", **more)]}, "093", "061", "062")[0] == "24"
    assert pick({"hobbies": [mine("독서", feeling="별로", disliked=["정적"])]}, "082", "029", "081")[0] == "24"
    # 여러 취미에 이유를 적었으면 모두에 있는 점일 때만 공통점으로 본다
    assert pick({"hobbies": [mine("독서", liked=["이야기"]), mine("수영", liked=["물"])]}, "093", "061", "031")[0] == "24"
    # 희망과 선호
    hope = pick({"hobbies": [mine("전시 관람", wanted=["손으로만들기"])]}, "064", "063", "069")
    love = pick({"hobbies": [mine("뜨개질·자수", liked=["손으로만들기"])]}, "064", "063", "069")
    assert hope[:2] == ("4", "이번엔, 직접 만들어 보고 싶어서.") and "좋아하시" not in hope[2][0] and love[:2] == ("4", "좋아하는 건 직접 만드는 편."), (hope, love)
    assert taste.story("4", "좋은점||손으로만들기", ["064", "063"])["목록"] == "취향을 닮은 두 가지 취미"
    assert pick({"hobbies": [mine("헬스", wanted=["기록향상"])]}, "008", "018", "002")[0] == "24"
    # 직접 적은 글, 예산, 컨디션은 남지 않는다
    secret = {"hobbies": [mine("나만 아는 비밀 모임", comment="요즘 힘들어요", liked=["같이"])], "time_note": "야근", "monthly_budget_max": 3}
    assert "비밀" not in str(taste.choose(secret, ["037", "056", "039"])) and pick(secret, "037", "056", "039")[2][0] == "사람들과 함께 어울리는 시간을 좋아하시는군요."
    for bad in ("", "답", "답|x", "취미|030", "좋은점|030", "좋은점|030|<b>", "좋은점|030|이야기,<b>", "희망|<b>", "x|y|z|w"):
        assert taste.opening(bad) == "" and taste.story("4", bad, ["064"])["타이틀"] == taste.titles()["24"]["타이틀"], bad
    # 답이 없거나 조건만 고른 경우
    none, only = taste.story("24", "", ["001", "028", "037"], "없음"), taste.story("24", "", ["001", "002"], "조건")
    assert none == {"타이틀": "아직 모르는 나의 취향을 찾아서.", "해석": ["어디서부터 시작해야 할지 모르겠다면, 서로 다른 세 가지 취미를 가볍게 만나 보세요."], "목록": "가볍게 시작하는 세 가지 취미", "질문": False}
    assert "서로 다른" not in taste.story("24", "", ["001", "002"], "없음")["해석"][0] and only["해석"][0] == "선택한 조건에 맞는 취미를 골랐어요." and "두 가지" in only["목록"]


def ordering():
    """점수가 낮은 것이 높은 것을 밀어내지 않고, 같은 점수일 때만 분야를 섞는다"""
    row = lambda n, s, f: {"번호": n, "점수": s, "대분류": f}
    got = pick_best([row("1", 7, "운동"), row("2", 7, "운동"), row("3", 6, "운동"), row("4", 6, "감상"), row("5", 2, "야외")], 4)
    assert [x["번호"] for x in got] == ["1", "2", "4", "3"]
    seen = set()
    for trial in range(30):
        first = recommend_groups({})["묶음"][0]["추천"]
        assert len({h["대분류"] for h in first}) == 3 and all(h["난이도"] == "쉬움" for h in first)
        seen.add(tuple(h["번호"] for h in first))
    assert len(seen) > 5  # 늘 같은 것이 나오지 않는다
    for me in ({"hobbies": [mine("헬스", liked=["기록향상", "동적"])], "direction": "이어지는것"}, {"hobbies": [mine("독서")]}, {"energy": "정적"}, {"monthly_budget_max": 3, "place_range": "동네"}):
        found = recommend_groups(me)
        for group in found["묶음"]:
            scores = [h["점수"] for h in group["추천"]]
            assert scores == sorted(scores, reverse=True)
        assert me.get("monthly_budget_max") is None or found["응답"] == "조건" and all(h["월비용_만원"] <= 3 and h["장소"] in ("집", "동네") for g in found["묶음"] for h in g["추천"])
    # 구경은 좋아하고 만들기는 싫다고 하면, 보던 취미에서 만드는 취미로 이어 주지 않는다
    look = recommend_groups({"hobbies": [mine("전시 관람", liked=["공간감상"], disliked=["손으로만들기"])]})["묶음"][0]["추천"]
    assert look and all(h["대분류"] != "창작" for h in look), look
    assert answered({}) == answered({"free_slots": [], "hobbies": [], "cases": [], "energy": "상관없음"}) == "없음" and answered({}, ["정적"]) == "취향"


if __name__ == "__main__":
    data()
    numbers()
    choosing()
    ordering()
    print("문장", sentences(), "개 확인")
    print("가장 작은 타이틀 글자, 그림 크기의 범위, 소개와 하단 주소 사이의 가장 좁은 틈:", drawing())
    print("추천 결과 포스터 시험을 모두 통과했어요.")
