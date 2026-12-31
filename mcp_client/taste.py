"""추천 결과 포스터의 취향 타이틀과 해석을 고른다. AI를 부르지 않는다.

문구는 mcp_server/taste_titles.csv(타이틀 24개), hobby_tries.csv(취미마다 해 볼 수 있는 일), hobby_notes.csv(취미 소개)에 있다.
- 첫 문장은 답에서 확인한 선호나 희망, 두 번째 문장은 추천한 취미로 해 볼 수 있는 일이다.
- 타이틀은 좋아한다고 한 점과 추천 취미가 함께 뒷받침할 때만 쓴다. 해 봤거나 하고 있다는 것만으로는 성향을 짐작하지 않는다.
- 예산, 시간, 컨디션, 직접 적은 글은 옮기지 않는다. 결과에는 정해 둔 문구의 번호와 근거의 이름표만 남는다.
"""

from functools import cache
from math import log

from mcp_server.recommend import read_csv, traits

COUNT, MIXED = 3, "24"  # 포스터에 넣는 취미 수, 근거가 부족할 때 쓰는 타이틀
PLAIN = {"정적", "동적", "혼자", "같이", "쉬움", "어려움", "드묾"}  # 누구에게나 흔한 특징이라 조금 가볍게 본다
# 좋아한다고 한 점: (하는 일, 그 일의 이름, 맺는말). "하나씩 완성해 가" + "는" + "과정" + "을 좋아하시는군요."
LIKED = {
    "혼자몰입": ("혼자 한 가지에 깊이 몰입하", "시간", "을 좋아하시는군요."), "기록향상": ("어제보다 나아진 자신을 발견하", "순간", "에 보람을 느끼시는군요."), "야외": ("탁 트인 바깥에서 시간을 보내", "즐거움", "을 아시는군요."),
    "체력": ("땀 흘리며 몸을 움직이", "시간", "에서 활력을 얻으시는군요."), "근력": ("몸에 힘이 붙어 가", "과정", "을 즐기시는군요."), "마음안정": ("마음이 차분히 가라앉", "시간", "을 아끼시는군요."),
    "유연성": ("굳은 몸을 부드럽게 풀", "시간", "을 좋아하시는군요."), "기술배우기": ("새로운 기술을 하나씩 익혀 가", "과정", "에서 재미를 느끼시는군요."), "물": ("물속에서 자유롭게 움직이", "시간", "을 좋아하시는군요."),
    "스릴": ("짜릿하게 가슴이 뛰", "순간", "을 즐기시는군요."), "리듬": ("리듬에 몸을 맡기", "순간", "을 즐기시는군요."), "맞대결": ("상대와 실력을 겨루", "순간", "을 즐기시는군요."), "팀플레이": ("한 팀으로 호흡을 맞추", "순간", "을 좋아하시는군요."),
    "이야기": ("한 편의 이야기에 깊이 빠져들", "순간", "을 좋아하시는군요."), "음악": ("좋아하는 음악에 귀 기울이", "시간", "을 아끼시는군요."), "미술": ("작품 앞에 머물며 찬찬히 바라보", "시간", "을 좋아하시는군요."),
    "현장감": ("현장의 생생한 분위기에 빠져들", "순간", "을 좋아하시는군요."), "자연관찰": ("자연을 가까이에서 들여다보", "시간", "을 좋아하시는군요."), "깊은대화": ("마음속 이야기를 나누", "시간", "을 소중히 여기시는군요."),
    "새친구": ("새로운 사람과 가까워지", "순간", "을 반기시는군요."), "함께활동": ("여럿이 어울려 함께하", "시간", "을 좋아하시는군요."), "보람": ("누군가에게 보탬이 되", "순간", "에 보람을 느끼시는군요."), "꾸미기": ("마음에 들게 하나씩 꾸미", "과정", "을 즐기시는군요."),
    "희소성": ("드문 것을 찾아내", "순간", "을 즐기시는군요."), "맛과향": ("맛과 향을 천천히 음미하", "시간", "을 좋아하시는군요."), "추억기록": ("추억을 기록으로 남기", "시간", "을 소중히 여기시는군요."), "전략": ("다음 수를 궁리하", "시간", "을 즐기시는군요."),
    "경쟁": ("아슬아슬한 승부를 펼치", "순간", "을 즐기시는군요."), "협동": ("서로 힘을 합치", "순간", "을 좋아하시는군요."), "손맛": ("손끝으로 전해지는 감각에 집중하", "순간", "을 즐기시는군요."), "손으로만들기": ("손으로 하나씩 완성해 가", "과정", "을 좋아하시는군요."),
    "글쓰기": ("생각을 글로 옮기", "시간", "을 좋아하시는군요."), "그림디자인": ("그림과 디자인을 가까이하", "시간", "을 좋아하시는군요."), "디지털": ("컴퓨터로 무언가를 만들어 내", "과정", "을 즐기시는군요."), "먹을거리": ("맛있는 것을 직접 만들", "시간", "을 즐기시는군요."),
    "실용품": ("쓸모 있는 것을 직접 만들", "과정", "에서 보람을 느끼시는군요."), "자기표현": ("나만의 방식으로 마음을 표현하", "시간", "을 좋아하시는군요."), "집중휴식": ("한 가지에 차분히 집중하", "시간", "을 아끼시는군요."), "새지식": ("몰랐던 것을 알아 가", "즐거움", "을 좋아하시는군요."),
    "실용기술": ("생활에 쓸모 있는 기술을 배우", "과정", "을 즐기시는군요."), "문제풀기": ("막혔던 문제를 풀어내", "순간", "을 즐기시는군요."), "자연": ("자연 가까이에 머무르", "시간", "을 좋아하시는군요."), "새로운장소": ("가 보지 않은 곳을 찾아가", "순간", "에 설레시는군요."),
    "느긋함": ("서두르지 않고 느긋하게 보내", "시간", "을 아끼시는군요."), "사진남기기": ("마음에 남는 장면을 사진에 담", "순간", "을 좋아하시는군요."), "정적": ("조용하고 차분하게 머무르", "시간", "을 좋아하시는군요."), "동적": ("몸을 활짝 움직이", "시간", "을 즐기시는군요."),
    "혼자": ("혼자만의 속도로 보내", "시간", "을 좋아하시는군요."), "같이": ("사람들과 함께 어울리", "시간", "을 좋아하시는군요."), "쉬움": ("부담 없이 가볍게 즐기", "시간", "을 좋아하시는군요."), "어려움": ("오래 두고 익혀 가", "과정", "을 즐기시는군요."),
    "드묾": ("흔치 않은 것을 만나", "순간", "을 반기시는군요."), "공간감상": ("공간의 분위기를 찬찬히 둘러보", "시간", "을 좋아하시는군요."), "소품구경": ("마음에 드는 물건을 구경하", "시간", "을 즐기시는군요."), "귀여운것": ("작고 귀여운 것을 발견하", "순간", "을 반기시는군요."),
}
# 질문에서 고른 답 가운데, 그것만으로도 타이틀을 뒷받침하는 것
SAID = {
    "새로운것": "이번에는 지금과 다른 새로운 취미를 찾고 계시는군요.",
    "정적일때 혼자": "차분한 취미는 혼자만의 속도로 즐기고 싶으시군요.", "정적일때 같이": "차분한 취미도 여럿이 함께 즐기고 싶으시군요.",
    "동적일때 혼자": "움직이는 취미는 혼자만의 속도로 즐기고 싶으시군요.", "동적일때 같이": "움직이는 취미는 여럿이 함께 즐기고 싶으시군요.",
}
SEEING = {"공간감상", "소품구경", "미술"}  # 보고 즐기는 것. 보다가 만들고 싶어졌다는 말로 이어진다
HOPE = "직접 만들어 보고 싶"
NUMBERS = {1: "한", 2: "두", 3: "세"}


@cache
def hobbies() -> dict[str, dict]:
    return {h["번호"]: h for h in read_csv("hobbies.csv")}


@cache
def notes() -> dict[str, str]:
    return {row["번호"]: row["소개"] for row in read_csv("hobby_notes.csv")}


@cache
def tries() -> dict[str, tuple[str, str]]:
    return {row["번호"]: (row["하거나"], row["해보기"]) for row in read_csv("hobby_tries.csv")}


@cache
def titles() -> dict[str, dict]:
    rows = {row["번호"]: row for row in read_csv("taste_titles.csv")}
    for row in rows.values():
        row["응답"], row["필수"] = ({t for t in row[k].split(";") if t} for k in ("응답", "필수"))
        row["취미"] = set(hobbies()) if row["취미"] == "전부" else set(row["취미"].split(";"))
    return rows


def last(word: str) -> int:
    """끝소리의 번호. 0이면 받침이 없고, 8이면 ㄹ이다."""
    code = ord(word.rstrip(")")[-1]) - 0xAC00
    return code % 28 if 0 <= code < 11172 else 0


def doing(stem: str) -> str:
    """"만들" -> "만드는", "둘러보" -> "둘러보는" """
    return (stem[:-1] + chr(ord(stem[-1]) - 8) if last(stem) == 8 else stem) + "는"


def allowed(number: str, picks: list[dict]) -> bool:
    """추천한 취미와 어긋나는 타이틀을 막는다"""
    moves, company = {h["정적동적"] for h in picks}, {h["함께"] for h in picks}
    return not (number in ("1", "13") and "동적" in moves or number in ("3", "10") and "정적" in moves or number == "15" and "혼자" in company or number == "16" and "같이" in company)


def answers(me: dict, picks: list[dict]) -> list[tuple[str, str]]:
    """고른 답 (특징, 이름표)"""
    found = [("새로운것", "답|새로운것")] if me.get("direction") == "새로운것" else []
    for case in me.get("cases") or []:
        said = f"{case.get('when')} {case.get('company')}"
        if said in SAID and any(h["정적동적"] + "일때" == case["when"] for h in picks):  # 추천한 취미에 해당하는 답만
            found.append((case["company"], f"답|{said}"))
    return found


def choose(me: dict, numbers: list[str], kind: str = "취향") -> dict:
    """타이틀 번호와 근거의 이름표를 고른다. kind는 무엇을 답했는지(취향, 조건, 없음)."""
    if kind != "취향" or not numbers:
        return {"타이틀": MIXED, "근거": "", "종류": kind}
    picks, by_name = [hobbies()[n] for n in numbers], {h["이름"]: h for h in hobbies().values()}
    mine = [h for h in me.get("hobbies") or [] if h.get("feeling") != "별로"]
    liked = [(t, h) for h in mine for t in h.get("liked") or [] if t in LIKED]
    wanted = [t for h in me.get("hobbies") or [] for t in h.get("wanted") or []]
    disliked = {t for h in me.get("hobbies") or [] for t in h.get("disliked") or []}
    said, best = answers(me, picks), (0.0, MIXED, "")

    def close(trait: str) -> tuple:  # 흔한 특징보다 또렷한 것, 추천한 취미에 많이 있는 것 먼저
        return trait in PLAIN, -sum(trait in traits(h) for h in picks)

    for number, row in titles().items():
        fits = sum(n in row["취미"] for n in numbers)
        if number == MIXED or not allowed(number, picks) or 3 * fits < 2 * len(picks) or disliked & row["필수"]:
            continue
        rare = fits / len(picks) * log(len(hobbies()) / len(row["취미"]))  # 몇 안 되는 취미에만 맞는 타이틀일수록 구체적이다
        hits = {t: h for t, h in reversed(liked) if t in row["응답"]}
        everyone = all(any(t in row["응답"] for t, h in liked if h is one) for one in mine if one.get("liked"))  # 한 취미에서만 좋았던 점을 전체로 넓히지 않는다
        if hits.keys() & row["필수"] and everyone:
            top = sorted(reversed(hits), key=close)
            top = [t for t in top if t not in PLAIN][:2] or top[:1]
            own = by_name.get(hits[top[0]].get("name"))
            name = own["번호"] if len(top) == 1 and own and top[0] in traits(own) else ""  # 그 취미의 성격이 아니면 이름을 붙이지 않는다
            score, tag = sum(2.5 if t in PLAIN else 3 for t in hits) / len(row["응답"]) ** 0.5 + rare, f"좋은점|{name}|{','.join(top)}"
        elif row["희망일때"] and row["필수"] & set(wanted):  # 이번에 하고 싶다고 직접 말한 것이라 무겁게 본다
            seen = next((t for t, _ in liked if t in SEEING), "")
            score, tag = 5 / len(row["응답"]) ** 0.5 + rare, f"희망|{seen}"
        elif not liked and any(t in row["필수"] for t, _ in said):
            score, tag = 1.5 / len(row["응답"]) ** 0.5 + rare, next(tag for t, tag in said if t in row["필수"])
        else:
            continue
        if score > best[0]:
            best = score, number, tag
    return {"타이틀": best[1], "근거": best[2], "종류": kind}


def opening(tag: str) -> str:
    """근거의 이름표를 첫 문장으로 바꾼다. 정해 둔 것이 아니면 빈 글."""
    kind, *rest = tag.split("|")
    if kind == "답" and len(rest) == 1:
        return SAID.get(rest[0], "")
    if kind == "희망" and len(rest) == 1 and rest[0] in {"", *SEEING}:
        return f"{LIKED[rest[0]][0]}다 {HOPE}어지셨군요." if rest[0] else f"이번에는 {HOPE}으시군요."
    parts = rest[1].split(",") if kind == "좋은점" and len(rest) == 2 else []
    if not 1 <= len(parts) <= 2 or len(set(parts)) < len(parts) or not LIKED.keys() >= set(parts):
        return ""
    stem, noun, end = LIKED[parts[-1]]
    if len(parts) == 2:
        return f"{LIKED[parts[0]][0]}고, {doing(stem)} {noun}{end}"
    if rest[0] in hobbies():
        return f"{doing(stem)} {noun}{'이' if last(noun) else '가'} {hobbies()[rest[0]]['이름']}의 매력이었군요."
    return f"{doing(stem)} {noun}{end}"


def story(number: str, tag: str, numbers: list[str], kind: str = "취향") -> dict:
    """포스터에 적을 타이틀, 해석, 목록 제목. 성향을 묻는 말은 취향을 답했을 때만 쓴다."""
    many, fields = NUMBERS[len(numbers)], {hobbies()[n]["대분류"] for n in numbers}
    if kind in ("없음", "조건"):
        apart = "서로 다른 " if len(numbers) > 1 and len(fields) == len(numbers) else ""
        said = (["선택한 조건에 맞는 취미를 골랐어요.", "마음이 가는 것부터 가볍게 만나 보세요."] if kind == "조건" else
                [f"어디서부터 시작해야 할지 모르겠다면, {apart}{many} 가지 취미를 가볍게 만나 보세요."])
        return {"타이틀": "아직 모르는 나의 취향을 찾아서.", "해석": said, "목록": f"{'조건에 맞는' if kind == '조건' else '가볍게 시작하는'} {many} 가지 취미", "질문": False}
    row, first = titles().get(number) or titles()[MIXED], opening(tag)
    page = {"타이틀": row["타이틀"], "목록": f"취향을 닮은 {many} 가지 취미", "질문": True}
    if not first or row["번호"] == MIXED or tag.startswith("희망") and not row["희망일때"]:
        *front, end = [tries()[n] for n in numbers]
        tail = "그날의 기분에 따라 골라도 좋아요." if front else "마음이 가는 만큼 천천히 시작해도 좋아요."
        return page | {"타이틀": titles()[MIXED]["타이틀"], "해석": [" ".join(a for a, _ in front) + (", " if front else "") + end[1] + "세요.", tail]}
    if tag.startswith("희망"):
        page["타이틀"] = row["희망일때"]
    near = sorted(numbers, key=lambda n: n not in row["취미"])[:2]  # 타이틀과 이어지는 취미부터
    *front, end = [tries()[n] for n in near]
    return page | {"해석": [first, "".join(a + ", " for a, _ in front) + end[1] + ("는 건 어떨까요?" if int(row["번호"]) % 2 else "세요.")]}
