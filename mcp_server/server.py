"""취미 추천 MCP 서버. 질문지로 내 정보를 물어 저장하고, 새 대화에서도 그 정보로 취미를 추천한다."""

import json
import random
from datetime import date
from pathlib import Path
from typing import Literal, NotRequired

from mcp.server.mcpserver import MCPServer
from typing_extensions import TypedDict

import recommend as rec
from memo import write_memo

PROFILE = Path(__file__).resolve().parent / "my_profile.json"
MEMO = Path(__file__).resolve().parent.parent / "내_취미_메모.txt"

server = MCPServer(
    "hobby-recommender",
    instructions=(
        "취미를 추천할 때의 순서: get_questions로 한 단계씩 묻고 save_profile로 저장한다 -> recommend_hobbies로 여러 묶음을 보여 준다 "
        "-> 사용자가 고른 것을 자세히 설명한다 -> update_my_list로 하는중, 해보고싶음, 추천받음을 구분해 목록에 담는다 "
        "-> 끝나면 make_memo로 메모지에 정리해 드릴지 묻는다."
    ),
)

Day = Literal["월", "화", "수", "목", "금", "토", "일"]
Category = Literal["운동", "감상", "사교", "수집·쇼핑", "게임", "창작", "배움·휴식", "야외·여행"]


class FreeSlot(TypedDict):
    days: list[Day]
    time_of_day: Literal["자투리", "오전", "오후", "저녁", "심야", "하루종일"]
    minutes: int


class Case(TypedDict):
    when: Literal["정적일때", "동적일때", "평일", "주말"]
    company: NotRequired[Literal["혼자", "같이"]]
    energy: NotRequired[Literal["정적", "동적"]]
    place: NotRequired[Literal["집", "밖"]]


class Hobby(TypedDict):
    name: str
    feeling: Literal["좋음", "별로"]
    liked: NotRequired[list[str]]
    disliked: NotRequired[list[str]]
    wanted: NotRequired[list[str]]
    comment: NotRequired[str]
    doing: NotRequired[bool]


class ListedHobby(TypedDict):
    name: str
    status: Literal["하는중", "해보고싶음", "추천받음", "그만둠"]


# 질문지의 단계 -> 하나라도 저장되어 있으면 답한 것으로 보는 항목. 5단계는 골라서 답하는 것이라 뺐다.
STEPS = {
    1: ["hobbies", "direction"],
    2: ["energy", "cases", "company", "difficulty"],
    3: ["free_slots", "time_note"],
    4: ["monthly_budget_comfortable", "monthly_budget_max", "starting_budget_max"],
}


# 처음 만난 사용자에게 건네는 말. 챗봇도 켜지자마자 이 말을 보여 준다.
GREETING = """안녕하세요, 반갑습니다! 저는 취미 추천 도우미예요.
평소 취미와 선호하시는 점을 바탕으로, 잘 맞는 취미를 추천해 드릴게요.

먼저 지금 하고 계시거나 해 보신 취미를 한두 가지 말씀해 주시겠어요?
좋아하는 이유나 즐거웠던 순간도 함께 적어 주시면, 더 잘 맞는 취미를 찾아 드릴 수 있어요.
(예: 독서요. 조용히 이야기에 빠져드는 순간이 좋은데, 혼자라 가끔 심심해요.)"""


def load() -> dict:
    return rec.new_names(json.loads(PROFILE.read_text(encoding="utf-8"))) if PROFILE.exists() else {}


def store(me: dict) -> None:
    """쓰다가 멈춰도 원래 파일이 망가지지 않게, 새 파일에 쓴 뒤 바꾼다."""
    temp = PROFILE.with_suffix(".tmp")
    temp.write_text(json.dumps(me, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(PROFILE)


def steps_left(me: dict) -> list[int]:
    """아직 답하지 않은 질문지 단계"""
    return [step for step, keys in STEPS.items() if all(me.get(key) in (None, []) for key in keys)]


@server.tool()
def get_questions(step: Literal[1, 2, 3, 4, 5] | None = None) -> dict:
    """사용자에게 물어볼 질문지를 한 단계씩 돌려준다. 1 내 취미, 2 성향, 3 시간, 4 예산과 거리, 5 더 자세히(골라서).

    사용자가 취미 추천을 원하는데 저장된 정보가 없거나 부족할 때, 또는 정보를 입력하거나 고치고 싶어 할 때 먼저 쓴다.
    "편하게 말해 주세요"라고만 하지 말고, 반드시 이 질문지로 묻는다.
    step을 넣지 않으면 아직 답하지 않은 첫 단계를 준다.

    말투는 친근하지만 예의 있는 존댓말로 한다. 답을 들으면 한 문장으로 짧게 공감하고 다음을 묻는다.
    1단계를 처음 물을 때는 결과의 "시작말"을 그대로 먼저 건넨다. 시작말에는 1단계의 앞 질문 두 개가 들어 있다.

    묻는 방법:
    1. 한 번에 한 단계만 묻는다. 질문과 선택지는 바꾸지 않는다.
    2. 선택지를 눌러 고르게 하는 도구가 있으면 그것으로 묻고, 없으면 "작성양식"을 그대로 보여 준다.
       선택지가 "직접 적기"뿐인 질문은 선택지를 지어내지 말고, 채팅에 글로 답하게 한다.
    3. 1단계에서 좋아하는 이유를 한 단어로만 답하면, 어떤 순간이 그런지 한 번만 더 묻는다.
    4. 2단계는 "기존_취미의_성격"과 사용자가 적은 이유로 짐작한 것을 먼저 한 문장으로 말하고, 맞는지 확인하며 묻는다.
       예: "독서를 차분해서 좋아하신다니, 조용히 혼자 하는 걸 좋아하시는 것 같아요. 맞나요?"
       짐작한 것은 사용자가 맞다고 한 뒤에만 저장한다.
    5. 답을 받으면 "저장하는법"대로 바로 save_profile로 저장하고, 다음 단계를 묻는다.
    6. 답하지 않거나 모르겠다고 한 질문은 다시 묻지 않고 넘어간다. 그때는 다음 step을 직접 넣는다.
    7. 4단계까지 끝나거나 사용자가 그만하자고 하면 recommend_hobbies로 추천한다. 5단계는 사용자가 더 답하고 싶을 때만 묻는다.
    """
    me = load()
    left = steps_left(me)
    step = step or (left[0] if left else 5)
    rows = [q for q in rec.read_csv("profile_questions.csv") if q["단계"] == str(step)]
    form = [f"[{step}단계. {rows[0]['주제']}] 번호나 말로 편하게 답해 주세요. 모르는 것은 비워도 돼요."]
    for i, q in enumerate(rows, 1):
        choices = q["선택지"].split(";")
        form.append(f"\n{i}. {q['질문']}")
        if choices != ["직접 적기"]:
            form.append("   " + "  ".join(f"({n}) {c}" for n, c in enumerate(choices, 1)))
        form.append("   답: ")
    return {
        "단계": step,
        "시작말": GREETING if step == 1 else "",
        "주제": rows[0]["주제"],
        "질문": [{"질문": q["질문"], "선택지": q["선택지"].split(";"), "저장하는법": q["저장하는법"]} for q in rows],
        "작성양식": "\n".join(form),
        "기존_취미의_성격": rec.summarize_current(me) if step == 2 else [],
        "이미_저장된_정보": me,
        "답하지_않은_단계": left,
    }


@server.tool()
def save_profile(
    free_slots: list[FreeSlot] | None = None,
    time_note: str | None = None,
    can_take_long_leave: bool | None = None,
    life_pattern: Literal["평일출근", "주6일", "불규칙", "자유로움"] | None = None,
    monthly_budget_comfortable: int | None = None,
    monthly_budget_max: int | None = None,
    starting_budget_max: int | None = None,
    place_range: Literal["집", "동네", "전용시설", "먼곳"] | None = None,
    indoor: Literal["실내", "실외", "상관없음"] | None = None,
    company: Literal["혼자", "같이", "상관없음"] | None = None,
    energy: Literal["정적", "동적", "상관없음"] | None = None,
    difficulty: Literal["쉬움", "어려움", "상관없음"] | None = None,
    popularity: Literal["흔함", "드묾", "상관없음"] | None = None,
    direction: Literal["이어지는것", "새로운것", "둘다"] | None = None,
    certificate: Literal["자격증만", "상관없음"] | None = None,
    cases: list[Case] | None = None,
    hobbies: list[Hobby] | None = None,
    forget: list[str] | None = None,
) -> dict:
    """취미 추천에 쓸 사용자의 정보를 저장한다. 사용자가 여유 시간, 예산, 성향, 해 본 취미나 그 취미의 좋고 싫은 점을 말하면 쓴다.
    사용자에게 물어볼 때는 get_questions의 질문지를 쓴다.

    사용자가 말한 것만 넣고, 말하지 않은 것은 추측해서 넣지 않는다. 넣지 않은 항목은 전에 저장한 값이 그대로 남는다.
    - free_slots: 취미에 쓸 수 있는 시간 전부. 새로 넣으면 전체가 바뀐다. minutes는 한 번에 쓸 수 있는 분.
      예: 화·목 저녁 2시간 -> [{"days": ["화", "목"], "time_of_day": "저녁", "minutes": 120}]
    - time_note: 시간에 대해 사용자가 한 말 그대로. 특이사항(피하고 싶은 때, 바쁜 시기, 불규칙한 점)까지 빠짐없이 적는다.
    - can_take_long_leave: 며칠씩 이어서 쉴 수 있는지
    - 예산은 모두 만원 단위. comfortable은 부담 없는 월 금액, max는 최대 월 금액, starting은 처음 장비 비용의 최대.
    - place_range: 갈 수 있는 가장 먼 곳. 집 < 동네 < 전용시설 < 먼곳
    - indoor: 실내에서만, 또는 실외에서만 하고 싶다고 할 때. 둘 다 좋으면 상관없음.
    - company: 꼭 혼자여야 하거나 꼭 같이여야 할 때만 혼자/같이. 그 밖에는 상관없음.
    - cases: 경우마다 선호가 다를 때. 새로 넣으면 같은 when의 것만 바뀐다. place는 집/밖.
      예: "정적인 건 혼자, 동적인 건 같이" -> [{"when": "정적일때", "company": "혼자"}, {"when": "동적일때", "company": "같이"}]
      예: "평일엔 집에서 조용히, 주말엔 밖에서" -> [{"when": "평일", "place": "집", "energy": "정적"}, {"when": "주말", "place": "밖"}]
    - energy 정적/동적, difficulty 배우기 쉬움/어려움, popularity 흔함/드묾
    - direction: 지금 취미와 비슷한 것을 원하면 이어지는것, 다른 것을 원하면 새로운것, 둘 다면 둘다
    - certificate: 자격증을 딸 수 있는 취미만 보고 싶다고 하면 자격증만
    - hobbies: 지금 하거나 해 본 취미. 같은 이름을 다시 넣으면 넣은 것만 바뀐다. 추천받아 고른 취미는 여기가 아니라 update_my_list에 담는다.
      doing은 지금도 하고 있으면 true, 예전에 했으면 false, 모르면 넣지 않는다. comment에는 사용자의 말을 그대로,
      liked와 disliked에는 그 뜻에 맞는 아래 특징 낱말만 넣는다. 맞는 낱말이 없으면 comment에만 적는다.
      예: "뜨개질은 만드는 건 좋은데 혼자라 심심해" -> liked ["손으로만들기"], disliked ["혼자"]
      좋아한다고 한 것만 liked에 넣는다. 해 봤다거나 하고 있다는 말만으로는 넣지 않는다. 해 보고 싶다고 한 것은 wanted에 넣는다.
      예: "전시를 보니 나도 만들어 보고 싶어" -> wanted ["손으로만들기"]
    - forget: 지울 항목 이름이나 취미 이름. ["답변"]이면 질문지 답만 지우고 내 취미 목록은 남긴다.
      ["전부"]면 취미 목록과 메모지까지 모두 지운다. 되돌릴 수 없으니 먼저 목록까지 지워도 되는지 확인한다.
      본인이 지우는 것이면 지우기 전에 메모지를 다운로드해 둘지 묻고, 원하면 txt와 jpg 중 고르게 해 make_memo의 download에 넣는다.
      다른 사람이라고 하면 저장된 내용을 보여 주지 않고 바로 지운다.
      처음부터 다시 하고 싶다고 하면 답변만 지울지 전부 지울지 묻는다. 다른 사람이 쓰려고 한다면 전부 지우기를 권한다.

    특징 낱말: 정적 동적 쉬움 어려움 흔함 드묾 혼자 같이 비용부담 시간부담 이동부담
    혼자몰입 맞대결 팀플레이 기록향상 기술배우기 스릴 마음안정 리듬 실내 야외 물 근력 체력 유연성
    이야기 음악 미술 현장감 자연관찰 깊은대화 새친구 함께활동 보람 꾸미기 희소성 맛과향 장비탐구 추억기록
    전략 경쟁 협동 손맛 손으로만들기 글쓰기 그림디자인 디지털 먹을거리 실용품 자기표현 집중휴식
    새지식 실용기술 생명돌보기 문제풀기 자연 새로운장소 느긋함 사진남기기 공간감상 소품구경 귀여운것
    """
    new = {
        "free_slots": free_slots, "time_note": time_note, "can_take_long_leave": can_take_long_leave, "life_pattern": life_pattern,
        "monthly_budget_comfortable": monthly_budget_comfortable, "monthly_budget_max": monthly_budget_max,
        "starting_budget_max": starting_budget_max, "place_range": place_range, "company": company, "indoor": indoor,
        "energy": energy, "difficulty": difficulty, "popularity": popularity, "direction": direction,
        "certificate": certificate,
    }
    # 모르는 낱말은 추천에 쓰이지 않으므로, 저장하지 않고 고쳐서 다시 부르게 한다.
    words = rec.all_traits()
    wrong = [t for h in hobbies or [] for t in h.get("liked", []) + h.get("disliked", []) + h.get("wanted", []) if t not in words]
    if wrong:
        return {"결과": "저장하지 않음", "모르는_특징": wrong, "쓸_수_있는_특징": sorted(words)}

    me = load()
    if "전부" in (forget or []):
        me = {}
        PROFILE.unlink(missing_ok=True)
        MEMO.unlink(missing_ok=True)
    if "답변" in (forget or []):
        me = {"my_list": me["my_list"]} if me.get("my_list") else {}
    for name in forget or []:
        if name != "my_list":  # 목록은 update_my_list로만 바꾼다
            me.pop(name, None)
        if me.get("hobbies"):
            me["hobbies"] = [h for h in me["hobbies"] if h["name"] != name]
    me.update({key: value for key, value in new.items() if value is not None})
    if cases:
        me["cases"] = list(({c["when"]: c for c in me.get("cases", [])} | {c["when"]: c for c in cases}).values())
    if hobbies:
        merged = {h["name"]: h for h in me.get("hobbies", [])}
        for h in hobbies:
            merged[h["name"]] = merged.get(h["name"], {}) | h
        me["hobbies"] = list(merged.values())
    if me:
        store(me)

    names = {h["이름"] for h in rec.read_csv("hobbies.csv")}
    ask = "시간을 말했지만 free_slots가 없어 시간으로 거르지 못한다. 요일, 시간대, 한 번에 쓸 수 있는 시간을 묻고 저장한다."
    return {
        "결과": "저장함",
        "더_확인할_것": ask if me.get("time_note") and not me.get("free_slots") else "",
        "저장된_정보": me,
        "목록에_없는_취미": [h["name"] for h in me.get("hobbies", []) if h["name"] not in names],
        "답하지_않은_단계": steps_left(me),
    }


@server.tool()
def recommend_hobbies(
    category: Category | None = None,
    tastes: list[str] | None = None,
    certificate_only: bool = False,
    without_questions: bool = False,
    limit: int = 5,
) -> dict:
    """저장된 사용자의 정보로 맞는 취미를 여러 묶음으로 나눠 이유와 함께 돌려준다. 취미를 추천해 달라거나 뭐 하고 놀지 물으면 먼저 쓴다.

    저장된 정보가 하나도 없으면 추천하지 않고 질문지부터 쓰라고 알려 준다.
    - without_questions: 사용자가 질문 없이 바로 추천해 달라고 했을 때만 true
    사용자가 방금 새 정보를 말했으면 save_profile로 저장한 뒤에 쓴다.
    - category: 사용자가 원하는 분야를 말했을 때만 넣는다.
    - limit: 분야를 정했을 때 보여 줄 개수
    - tastes: 원하는 것이나 지금 기분에 맞는 특징 낱말. 분야를 정했으면 결과의 "취향_질문"에 있는 선택지에서 고른다. 예: 운동이면 ["맞대결", "실내"]

    - certificate_only: 이번에만 자격증을 딸 수 있는 취미로 좁힐 때 true. 자격증 종류는 어학, 컴퓨터, 운동, 요리처럼 다양하니,
      사용자가 "자격증"이라고만 하면 이것을 켜서 보여 주고 끌리는 것을 고르게 한다.

    추천한 뒤에 할 일: 취미 이름 앞에는 결과의 "이모지"를 붙인다.
    1. 묶음 제목별로 취미와 이유를 짧고 쉬운 말로 보여 준다. 결과에 있는 취미만 추천하고, 점수는 말하지 않는다.
       비용과 시간은 어림값이라고 알린다. "제외"는 조건에 안 맞아 뺀 취미와 그 이유다.
    2. 관심 가는 것을 고르게 한다. 여러 개를 눌러 고르는 도구가 있으면 그것으로, 없으면 번호로 묻는다. 여러 개를 골라도 된다.
    3. 고른 취미마다 왜 맞는지, 언제 할 수 있는지, 드는 돈과 시간, 주의할 점, 처음 해 볼 일 하나를 알려 준다.
       준비물과 처음 해 볼 일은 결과의 "준비물", "시작방법"을 쓴다.
       "자격증"이 있으면 함께 알려 준다. 국가 지도자 자격은 가르치는 사람을 위한 것이라 취미로 시작하는 단계보다 어렵다고 말한다.
    4. 목록에는 이렇게 담는다.
       - 사용자가 "해 보고 싶다"고 말한 취미: 다시 묻지 말고 바로 해보고싶음으로 담고, 담았다고 알린다.
       - 사용자가 "하고 있다"고 말한 취미: 다시 묻지 말고 바로 하는중으로 담는다.
       - 고르기만 한 취미: 취미마다 "하고 있어요 / 해 보고 싶어요 / 추천으로만 남겨 둘게요 / 담지 않을래요" 중에서 고르게 한다.
         차례로 하는중, 해보고싶음, 추천받음으로 담는다. 여러 취미를 묶어서 "전부 담기"처럼 묻지 않는다.
    5. 마음에 드는 것이 없다고 하면 어떤 점이 아쉬운지 묻고, 저장한 뒤 다시 추천한다.

    "해보고_싶은_취미"는 전에 해 보고 싶다고 한 것이다. 새 추천보다 먼저 짧게 언급하고, 조건에 걸리는 점이 있으면 어떻게 하면 되는지 알려 준다.
    "시간_특이사항"은 계산에 안 들어간 내용이다. 추천을 설명할 때 어긋나는 것이 있으면 말해 준다.
    """
    me = load()
    left = steps_left(me)
    if certificate_only:
        me["certificate"] = "자격증만"  # 저장하지는 않는다
    if len(left) == len(STEPS) and not without_questions:
        return {"묶음": [], "안내": "저장된 정보가 없다. get_questions로 1단계 질문부터 묻는다."}
    if category:
        found = rec.recommend(me, category, tastes, limit)
        rows = [q for q in rec.read_csv("preferences.csv") if q["대분류"] == category]
        questions = {q["질문"]: q["선택지"].split(";") for q in rows}
        options = {t for choices in questions.values() for t in choices}
        result = {
            "묶음": [{"제목": f"{category}에서 잘 맞는 것", "추천": found.pop("추천")}],
            **found,
            "취향_질문": questions,
            "모르는_취향": [t for t in tastes or [] if t not in options],
        }
    else:
        result = rec.recommend_groups(me, tastes=tastes)
    result["해보고_싶은_취미"] = rec.check_wishes(me)
    result["시간_특이사항"] = me.get("time_note", "")
    result["답하지_않은_단계"] = left
    return result


@server.tool()
def get_cards(names: list[str] | None = None, count: int = 1) -> dict:
    """취미의 INDEX 카드를 돌려준다. 번호, 소개, 비용, 시간, 난이도, 준비물, 처음 시작하는 방법이 들어 있다.

    사용자가 특정 취미를 자세히 알고 싶어 하면 names에 이름을 넣는다.
    조건 없이 아무거나 뽑아 달라고 하면 names를 비운다. 저장된 정보와 상관없이 count개를 무작위로 뽑는다.
    비용과 시간은 어림값이라고 알린다.
    """
    hobbies = rec.read_csv("hobbies.csv")
    if names:
        chosen = [h for name in names for h in hobbies if h["이름"] == name]
    else:
        chosen = random.sample(hobbies, max(1, min(count, len(hobbies))))
    found = {h["이름"] for h in chosen}
    return {"카드": [rec.card(h) for h in chosen], "없는_이름": [n for n in names or [] if n not in found], "전체_개수": len(hobbies)}


def grouped_list(me: dict) -> dict:
    """내 취미를 상태별로 나눈다. 목록에 담은 것과 질문지에서 말한 것을 합친다."""
    groups = {"하고_있는_취미": [], "해보고_싶은_취미": [], "추천받은_취미": [], "해_본_취미": []}
    place = {"하는중": "하고_있는_취미", "해보고싶음": "해보고_싶은_취미", "추천받음": "추천받은_취미", "그만둠": "해_본_취미"}
    listed = {h["name"]: h["status"] for h in me.get("my_list", [])}
    for name, status in listed.items():
        groups[place[status]].append(name)
    for h in me.get("hobbies", []):
        if h["name"] not in listed:
            groups["하고_있는_취미" if h.get("doing") else "해_본_취미"].append(h["name"])
    return groups


@server.tool()
def update_my_list(add: list[ListedHobby] | None = None, remove: list[str] | None = None) -> dict:
    """사용자의 취미 목록에 취미를 담거나, 상태를 바꾸거나, 빼고, 상태별로 나눈 목록을 돌려준다. 아무것도 넣지 않으면 목록만 보여 준다.

    사용자가 어떤 취미를 "해 보고 싶어", "하고 있어", "시작했어", "그만뒀어"라고 할 때, 추천에서 고른 것을 담을 때, 목록을 보여 달라고 할 때 쓴다.
    - add: 담을 취미와 상태. 이미 있으면 상태만 바뀐다. 이름은 추천 결과에 나온 그대로 쓴다.
      예: [{"name": "피크닉", "status": "해보고싶음"}, {"name": "외국어 공부", "status": "추천받음"}]
    - 상태는 취미마다 사용자가 한 말에 맞게 정한다.
      하는중: 지금 하고 있다고 한 것 / 해보고싶음: 해 보고 싶다고 한 것 / 추천받음: 관심만 보이고 아직 정하지 않은 것 / 그만둠: 그만뒀다고 한 것
      사용자가 해 보고 싶다고 하지 않은 것을 해보고싶음으로 담지 않는다.

    목록을 보여 줄 때는 "하고 있는 취미", "해 보고 싶은 취미", "추천받은 취미", "해 본 취미"로 나눠 보여 준다.
    하는중이나 그만둠으로 바꾸면 어떤 점이 좋고 아쉬웠는지 묻고, 답을 save_profile의 hobbies로 저장한다. 다음 추천이 더 정확해진다.
    """
    me = load()
    mine = {h["name"]: h for h in me.get("my_list", [])}
    today = date.today().isoformat()
    for h in add or []:
        mine[h["name"]] = {**h, "added": mine.get(h["name"], {}).get("added", today)}
    missing = [name for name in remove or [] if name not in mine]
    for name in remove or []:
        mine.pop(name, None)
    if add or remove:
        me["my_list"] = list(mine.values())
        store(me)
    names = {h["이름"] for h in rec.read_csv("hobbies.csv")}
    return {
        "내_취미_목록": grouped_list(me),
        "데이터에_없는_이름": [h["name"] for h in add or [] if h["name"] not in names],
        "목록에_없어서_못_뺀_것": missing,
    }


def save_download(memo: str, kind: str) -> Path:
    """메모를 다운로드 폴더에 저장한다. 같은 이름이 있으면 덮어쓰지 않고 번호를 붙인다."""
    folder = Path.home() / "Downloads"
    folder.mkdir(exist_ok=True)
    name = f"내_취미_메모_{date.today()}"
    path, n = folder / f"{name}.{kind}", 2
    while path.exists():
        path, n = folder / f"{name}_{n}.{kind}", n + 1
    if kind == "jpg":
        from memo_image import draw_memo  # 그림이 필요할 때만 불러온다. 없어도 다른 도구는 쓸 수 있다.

        draw_memo(memo, path)
    else:
        path.write_text(memo, encoding="utf-8")
    return path


@server.tool()
def make_memo(download: list[Literal["txt", "jpg"]] | None = None) -> dict:
    """저장된 내 취미, 성향, 시간, 예산을 메모지 한 장으로 정리해 내용을 돌려주고, 원하면 다운로드 폴더에 저장한다.

    사용자가 메모지로 보고 싶다고 하거나, 내 취미를 정리해 달라고 하거나, 저장된 정보를 지우기 전에 쓴다.
    추천과 목록 담기가 끝나면 "메모지를 다운로드하시겠어요? (1) 글 파일 txt (2) 그림 jpg (3) 둘 다 (4) 괜찮아요"라고 한 번 묻는다.
    download: 사용자가 고른 형식. 예: ["txt"], ["jpg"], ["txt", "jpg"]. 보기만 하면 비운다. 고르기 전에 마음대로 저장하지 않는다.
      다운로드한 파일은 저장된 정보를 전부 지워도 남는다. 휴대폰으로 보낼 때는 jpg를 권한다.
    결과의 "메모"를 바꾸지 말고 그대로 보여 주고, 다운로드한 위치를 알려 준다. "못_만든_것"이 있으면 이유를 알려 준다.
    """
    memo = write_memo(load())
    MEMO.write_text(memo, encoding="utf-8")
    saved, failed = [], {}
    for kind in dict.fromkeys(download or []):
        try:
            saved.append(str(save_download(memo, kind)))
        except ImportError:
            failed[kind] = "그림 만드는 라이브러리(pillow)가 없다. requirements.txt를 다시 설치한다."
        except OSError as error:
            failed[kind] = str(error)
    return {"메모": memo, "파일": str(MEMO), "다운로드": saved, "못_만든_것": failed}


if __name__ == "__main__":
    server.run()
