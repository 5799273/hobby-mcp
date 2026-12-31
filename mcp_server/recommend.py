"""취미 추천 계산. 할 수 없는 취미를 거르고, 남은 취미에 점수를 매긴다."""

import csv
import random
from collections import Counter
from functools import cache
from pathlib import Path

FOLDER = Path(__file__).resolve().parent

LEVELS = ["틈틈이", "평일저녁", "주말반나절", "하루종일", "연휴"]
PLACES = ["집", "동네", "전용시설", "먼곳"]
# 생활패턴마다 낼 수 있는 가장 큰 여유. 가능한 시간을 직접 말하면 그것을 쓴다.
PATTERN_LEVEL = {"평일출근": "하루종일", "주6일": "주말반나절", "불규칙": "하루종일", "자유로움": "연휴"}
# 시간대마다 할 수 있는 취미의 여유. 저녁은 요일에 따라 달라서 slot_fits에서 정한다.
TIME_LEVEL = {"자투리": "틈틈이", "오전": "주말반나절", "오후": "주말반나절", "심야": "평일저녁", "하루종일": "하루종일"}
WISH = "해 보고 싶다고 한 취미"  # 추천 이유에 적는 말
# 내 정보의 항목 이름 -> hobbies.csv의 칸 이름
STYLE = {"energy": "정적동적", "difficulty": "난이도", "popularity": "흔함"}


def read_csv(name: str) -> list[dict]:
    with open(FOLDER / name, encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


# 이름이 바뀌거나 나뉜 취미. 예전에 저장한 정보도 새 이름으로 이어서 쓴다.
RENAMED = {"TRPG": ["테이블 롤플레잉 게임(TRPG)"], "역사·과학 파고들기": ["역사 탐구", "과학 탐구"]}


def new_names(me: dict) -> dict:
    """저장된 정보의 예전 취미 이름을 새 이름으로 바꾼다. 새 이름이 이미 있으면 그것을 남긴다."""
    for key in ("hobbies", "my_list"):
        old = me.get(key)
        if old and any(h["name"] in RENAMED for h in old):
            taken = {h["name"] for h in old}
            me[key] = [h | {"name": n} for h in old for n in RENAMED.get(h["name"], [h["name"]]) if n == h["name"] or n not in taken]
    return me


def emoji_for(name: str) -> str:
    """취미에 어울리는 이모지. 목록에 없는 취미는 이름에 든 낱말로 찾고, 그래도 없으면 풍선을 준다."""
    table = {h["이름"]: h["이모지"] for h in read_csv("hobbies.csv")}
    words = {"카페": "☕", "다이어리": "📔", "일기": "📝", "여행": "🎒", "게임": "🎮", "운동": "💪", "음악": "🎧", "영화": "🎬", "그림": "🎨", "사진": "📷", "책": "📚"}
    near = [e for n, e in table.items() if len(n) > 1 and n in name] + [e for word, e in words.items() if word in name]
    return table.get(name) or (near[0] if near else "🎈")


def tags(hobby: dict) -> list[str]:
    return hobby["세부취향"].split(";")


def shared(a: list[str], b: list[str]) -> list[str]:
    return [x for x in a if x in b]


def card(hobby: dict) -> dict:
    """INDEX 카드 한 장에 적을 내용"""
    same = ["번호", "이름", "이모지", "대분류", "난이도", "설명", "장소", "실내외", "함께", "정적동적", "준비물", "시작방법", "주의"]
    numbers = ["1회최소시간_분", "시작비용_만원", "월비용_만원"]
    return {k: hobby[k] for k in same} | {k: int(hobby[k]) for k in numbers} | {"자격증": [c for c in hobby["자격증"].split(";") if c]}


@cache
def views() -> list[tuple[str, set[str]]]:
    """공간이나 물건을 보고 즐기는 특징. 만드는 특징과 섞이지 않게 hobby_views.csv에 따로 적는다."""
    return [(row["특징"], set(row["번호"].split(";"))) for row in read_csv("hobby_views.csv")]


def traits(hobby: dict) -> list[str]:
    """좋은 점, 싫은 점에 쓸 수 있는 특징. 세부취향에 보는 즐거움, 스타일, 부담을 더한 것."""
    style = [hobby["정적동적"], hobby["난이도"], hobby["흔함"], hobby["함께"]]
    result = tags(hobby) + [name for name, numbers in views() if hobby["번호"] in numbers] + [x for x in style if x not in ("중간", "보통", "둘다")]
    if int(hobby["월비용_만원"]) >= 10 or int(hobby["시작비용_만원"]) >= 20:
        result.append("비용부담")
    if int(hobby["1회최소시간_분"]) >= 180:
        result.append("시간부담")
    if hobby["장소"] == "먼곳":
        result.append("이동부담")
    return result


def all_traits() -> set[str]:
    return {t for hobby in read_csv("hobbies.csv") for t in traits(hobby)}


def slot_fits(slot: dict, hobby: dict) -> bool:
    """가능한 시간 한 칸에 이 취미를 할 수 있는가. 예: {"days": ["화", "목"], "time_of_day": "저녁", "minutes": 90}"""
    time = slot["time_of_day"]
    if time == "심야" and (hobby["장소"] == "전용시설" or hobby["일정"] == "고정"):
        return False  # 문 여는 곳이 드물다
    weekend = "토" in slot["days"] or "일" in slot["days"]
    level = TIME_LEVEL.get(time) or ("주말반나절" if weekend else "평일저녁")
    minutes = slot.get("minutes")
    if minutes is None:
        minutes = 720 if time == "하루종일" else 0
    return LEVELS.index(hobby["필요한여유"]) <= LEVELS.index(level) and int(hobby["1회최소시간_분"]) <= minutes


def possible_days(hobby: dict, me: dict) -> list[str]:
    """이 취미를 할 수 있는 때. 가능한 시간을 모르면 평일과 주말 모두로 본다."""
    slots = me.get("free_slots") or []
    if not slots:
        return ["평일", "주말"]
    result = []
    for kind, days in (("평일", "월화수목금"), ("주말", "토일")):
        parts = [s | {"days": [d for d in s["days"] if d in days]} for s in slots]
        if any(p["days"] and slot_fits(p, hobby) for p in parts):
            result.append(kind)
    return result


def case_score(hobby: dict, case: dict) -> tuple[int, list[str]]:
    """경우마다 다른 선호 하나에 얼마나 맞는가. 맞으면 +2, 둘 다 되면 +1, 반대면 -3."""
    score, words = 0, []
    if case.get("company"):
        if hobby["함께"] == case["company"]:
            score += 2
            words.append(case["company"])
        elif hobby["함께"] == "둘다":
            score += 1
            words.append(f"{case['company']} 할 수 있음")
        else:
            score -= 3
    if case.get("energy"):
        if hobby["정적동적"] == case["energy"]:
            score += 2
            words.append(case["energy"])
        elif hobby["정적동적"] != "중간":
            score -= 3
    if case.get("place"):
        if (hobby["장소"] == "집") == (case["place"] == "집"):
            score += 2
            words.append(case["place"])
        else:
            score -= 3
    return score, words


def cases_score(hobby: dict, me: dict) -> tuple[int, list[str]]:
    """경우마다 다른 선호를 모두 더한다. 평일과 주말은 할 수 있는 때 중 더 잘 맞는 쪽을 쓴다."""
    cases = me.get("cases") or []
    total, reasons = 0, []
    for case in cases:
        if case["when"] == hobby["정적동적"] + "일때":
            score, words = case_score(hobby, case)
            total += score
            if words:
                reasons.append(f"{case['when']} 원하는 것: {', '.join(words)}")
    if any(c["when"] in ("평일", "주말") for c in cases):
        by_day = []
        for day in possible_days(hobby, me):
            score, words = 0, []
            for case in cases:
                if case["when"] == day:
                    score, words = case_score(hobby, case)
            by_day.append((score, day, words))
        if by_day:
            score, day, words = max(by_day, key=lambda x: x[0])
            total += score
            if score > 0:
                reasons.append(f"{day}에 원하는 것: {', '.join(words)}")
    return total, reasons


def has_own_company(hobby: dict, me: dict) -> bool:
    """누구와 할지를 경우마다 따로 정한 취미인가. 그러면 전체 선호로 거르지 않는다."""
    whens = [c["when"] for c in me.get("cases") or [] if c.get("company")]
    return hobby["정적동적"] + "일때" in whens or "평일" in whens or "주말" in whens


def blocked_by(hobby: dict, me: dict) -> str | None:
    """1단계. 할 수 없는 취미면 그 이유를, 할 수 있으면 None을 돌려준다."""
    slots = me.get("free_slots") or []
    need = hobby["필요한여유"]
    if slots:
        # 연휴가 필요한 취미는 며칠씩 쉴 수 있을 때만
        ok = me.get("can_take_long_leave") is True if need == "연휴" else any(slot_fits(s, hobby) for s in slots)
        if not ok:
            return "가능한 요일·시간대에 안 맞음"
    elif me.get("life_pattern"):
        if LEVELS.index(need) > LEVELS.index(PATTERN_LEVEL[me["life_pattern"]]):
            return "여유 부족"
    if me.get("life_pattern") == "불규칙" and hobby["일정"] == "고정":
        return "정해진 시간에 가야 함"
    if me.get("monthly_budget_max") is not None and int(hobby["월비용_만원"]) > me["monthly_budget_max"]:
        return "월 예산 초과"
    if me.get("starting_budget_max") is not None and int(hobby["시작비용_만원"]) > me["starting_budget_max"]:
        return "시작 예산 초과"
    if me.get("place_range") and PLACES.index(hobby["장소"]) > PLACES.index(me["place_range"]):
        return "이동 범위 밖"
    if me.get("indoor") in ("실내", "실외") and hobby["실내외"] not in (me["indoor"], "둘다"):
        return f"{me['indoor']}에서 하기 어려움"
    if me.get("certificate") == "자격증만" and not hobby["자격증"]:
        return "관련 자격증 없음"
    if has_own_company(hobby, me):
        return None
    if me.get("company") == "혼자" and hobby["함께"] == "같이":
        return "혼자 할 수 없음"
    if me.get("company") == "같이" and hobby["함께"] == "혼자":
        return "함께 하기 어려움"
    return None


def guess_style(liked: list[dict], dislikes: dict) -> dict:
    """적어 준 취미에서 스타일을 짐작한다. 두 개 이상이 모두 같을 때만. 일부의 성격을 전체로 넓히지 않고, 싫다고 한 것은 뺀다."""
    guess = {}
    for key in ("energy", "difficulty"):
        top = Counter(h[STYLE[key]] for h in liked).most_common(1)
        if top and top[0][1] >= 2 and top[0][1] == len(liked) and top[0][0] not in dislikes:
            guess[key] = top[0][0]
    return guess


def recommend(me: dict, category: str | None = None, tastes: list[str] | None = None, limit: int = 5) -> dict:
    hobbies = read_csv("hobbies.csv")
    links = read_csv("hobby_links.csv")
    by_name = {h["이름"]: h for h in hobbies}
    current = me.get("hobbies") or []
    # 추천받기만 하고 아직 정하지 않은 취미는 다시 추천할 수 있다.
    my_list = [h["name"] for h in me.get("my_list") or [] if h["status"] != "추천받음"]

    # 의견: 특징 -> 그 의견이 나온 취미. 목록에 없는 취미의 의견도 쓴다.
    likes, dislikes, wants = {}, {}, {}
    for c in current:
        for t in c.get("liked") or []:
            likes.setdefault(t, c["name"])
        for t in c.get("disliked") or []:
            dislikes.setdefault(t, c["name"])
        for t in c.get("wanted") or []:
            wants.setdefault(t, c["name"])
    with_opinion = {c["name"] for c in current if c.get("liked") or c.get("disliked") or c.get("wanted")}
    known = [c for c in current if c["name"] in by_name]
    liked = [by_name[c["name"]] for c in known if c.get("feeling") != "별로"]
    disliked = [by_name[c["name"]] for c in known if c.get("feeling") == "별로"]
    guess = guess_style(liked, dislikes)
    style = guess | {k: me[k] for k in STYLE if me.get(k)}

    excluded, result = {}, []
    for hobby in hobbies:
        if hobby["이름"] in my_list or any(c["name"] == hobby["이름"] for c in known):
            continue
        if category and hobby["대분류"] != category:
            continue
        why = blocked_by(hobby, me)
        if why:
            excluded.setdefault(why, []).append(hobby["이름"])
            continue

        # 2단계. 스타일과 의견에 맞을수록 점수를 준다.
        score, reasons = 0, []
        if hobby["이름"] in (tastes or []):
            score += 10
            reasons.append(WISH)
        hit = shared(tastes or [], [*traits(hobby), hobby["대분류"]])
        if hit:
            score += 2 * len(hit)
            reasons.append("취향: " + ", ".join(hit))
        for key, want in style.items():
            value = hobby[STYLE[key]]
            if want == "상관없음":
                continue
            if value == want:
                score += 2
                reasons.append(f"{STYLE[key]}: {want}" + ("" if me.get(key) else " (기존 취미로 짐작)"))
            elif value not in ("중간", "보통"):
                score -= 2  # 정반대
        case_total, case_reasons = cases_score(hobby, me)
        score += case_total
        reasons += case_reasons
        comfortable = me.get("monthly_budget_comfortable")
        if comfortable is not None and int(hobby["월비용_만원"]) > comfortable:
            score -= 1
            reasons.append("부담 없다고 한 월 예산을 넘음")
        mine = traits(hobby)
        for t, name in likes.items():
            if t in mine:
                score += 2
                reasons.append(f"{name}에서 좋았던 점: {t}")
        for t, name in wants.items():  # 좋아한 것이 아니라 해 보고 싶다고 한 것
            if t in mine and t not in likes:
                score += 2
                reasons.append(f"{name} 이야기에서 바라는 점: {t}")
        for t, name in dislikes.items():
            if t in mine:
                score -= 3
                reasons.append(f"{name}에서 싫었던 점: {t}")

        # 3단계. 이미 하는 취미를 활용한다. 의견을 적은 취미는 의견만 쓴다.
        if me.get("direction") == "새로운것":
            if liked and all(x["대분류"] != hobby["대분류"] for x in liked):
                score += 2
                reasons.append("지금 하는 취미와 다른 분야")
        else:
            liked_names = [x["이름"] for x in liked]
            link = next((l for l in links if l["이어지는취미"] == hobby["이름"] and l["취미"] in liked_names), None)
            if link and not (hobby["대분류"] == "창작" and "손으로만들기" in dislikes):  # 만들기는 싫다고 했으면 보던 것에서 만드는 것으로 잇지 않는다
                score += 3
                reasons.append(f"{link['취미']}에서 이어짐: {link['이유']}")
            near = [(x["이름"], shared(tags(x), tags(hobby))) for x in liked if x["이름"] not in with_opinion]
            name, same = max(near, key=lambda n: len(n[1]), default=("", []))
            if same:
                score += min(len(same), 2)
                reasons.append(f"{name}와(과) 비슷한 점: {', '.join(same)}")
        for x in disliked:
            if x["이름"] not in with_opinion and x["대분류"] == hobby["대분류"] and len(shared(tags(x), tags(hobby))) >= 2:
                score -= 2
                reasons.append(f"별로였던 {x['이름']}와(과) 비슷해 감점")
                break

        result.append(card(hobby) | {"점수": score, "이유": reasons, "할_수_있는_때": possible_days(hobby, me)})
    result.sort(key=lambda r: -r["점수"])
    return {"추천": result[:limit], "조건에_맞는_취미_수": len(result), "제외": excluded, "짐작한_스타일": guess}


def answered(me: dict, tastes: list[str] | None = None) -> str:
    """무엇을 답했는가. 취향을 말했으면 "취향", 예산이나 거리 같은 조건만 골랐으면 "조건", 아무것도 없으면 "없음"."""
    said = [me.get(k) for k in ("energy", "difficulty", "popularity")]
    if tastes or me.get("hobbies") or me.get("cases") or me.get("direction") == "새로운것" or any(x not in (None, "상관없음") for x in said):
        return "취향"
    limits = [me.get(k) for k in ("monthly_budget_comfortable", "monthly_budget_max", "starting_budget_max", "place_range", "life_pattern", "can_take_long_leave")]
    chosen = [me.get(k) for k in ("indoor", "company", "certificate")]
    return "조건" if me.get("free_slots") or any(x is not None for x in limits) or any(x not in (None, "상관없음") for x in chosen) else "없음"


def pick_best(hobbies: list[dict], size: int) -> list[dict]:
    """점수가 높은 것부터 뽑는다. 점수가 같을 때만 아직 안 나온 분야를 먼저 뽑고, 그래도 같으면 놓인 차례(INDEX 순서)를 따른다."""
    left, chosen = list(hobbies), []
    while left and len(chosen) < size:
        seen = {h["대분류"] for h in chosen}
        best = min(left, key=lambda h: (-h["점수"], h["대분류"] in seen))
        left.remove(best)
        chosen.append(best)
    return chosen


def recommend_groups(me: dict, size: int = 3, tastes: list[str] | None = None) -> dict:
    """추천을 성격이 다른 묶음으로 나눈다. 사용자가 비교해서 고를 수 있게 한다."""
    names = [h["name"] for h in me.get("hobbies") or [] if h.get("feeling") != "별로"]
    fields = {h["대분류"] for h in read_csv("hobbies.csv") if h["이름"] in names}
    want = me.get("direction") or "둘다"
    close = recommend(me | {"direction": "이어지는것"}, tastes=tastes, limit=999)
    fresh = recommend(me | {"direction": "새로운것"}, tastes=tastes, limit=999)

    signs = ("이어짐", "비슷한 점", "좋았던 점", "바라는 점")
    similar = [h for h in close["추천"] if any(sign in why for why in h["이유"] for sign in signs)]
    different = [h for h in fresh["추천"] if h["대분류"] not in fields]
    rest = different if want == "새로운것" else close["추천"]
    easy = [h for h in rest if h["난이도"] == "쉬움" and h["시작비용_만원"] <= 3 and h["1회최소시간_분"] <= 60]

    kind = answered(me, tastes)
    if kind == "없음":  # 취향을 모르니 INDEX 순서로 늘 같은 것을 주지 않고, 가볍게 시작할 것 중에서 이번에 한 번 뽑는다
        random.shuffle(easy)

    plans = [("해 보고 싶다고 하신 취미", [h for h in close["추천"] if WISH in h["이유"]])]
    if names and want != "새로운것":
        plans.append(("지금 취미와 이어지는 것", similar))
    if names and want != "이어지는것":
        plans.append(("새로운 분야에 도전하는 것", different))
    if not names:
        plans.append(("가볍게 시작하는 취미", easy) if kind == "없음" else ("내 조건에 잘 맞는 것", close["추천"]))
    plans.append(("부담 없이 바로 시작할 수 있는 것", easy))
    # "정적인 건 혼자, 동적인 건 같이"처럼 답했는데 한쪽이 위 묶음에 하나도 없으면 따로 보여 준다.
    for case in me.get("cases") or []:
        energy = case["when"].removesuffix("일때")
        if energy in ("정적", "동적") and me.get("energy") in (None, "상관없음", energy):
            how = "차분하게" if energy == "정적" else "움직이며"
            title = f"{how} {case.get('company', '')} 할 수 있는 것".replace("  ", " ")
            plans.append((title, [h for h in rest if h["정적동적"] == energy]))

    groups, used, shown = [], set(), set()
    for title, hobbies in plans:
        if title.startswith(("차분하게", "움직이며")) and hobbies and hobbies[0]["정적동적"] in shown:
            continue
        # 점수가 0보다 낮은 것은 권하지 않는다
        chosen = pick_best([h for h in hobbies if h["이름"] not in used and h["점수"] >= 0], size)
        used |= {h["이름"] for h in chosen}
        shown |= {h["정적동적"] for h in chosen}
        if chosen:
            groups.append({"제목": title, "추천": chosen})
    return {"묶음": groups, "응답": kind} | {k: close[k] for k in ("조건에_맞는_취미_수", "제외", "짐작한_스타일")}


def check_wishes(me: dict) -> list[dict]:
    """해 보고 싶다고 한 취미가 지금 조건에 맞는지 본다. 안 맞아도 빼지 않고 걸리는 점을 알려 준다."""
    table = {h["이름"]: h for h in read_csv("hobbies.csv")}
    result = []
    for wish in me.get("my_list") or []:
        if wish["status"] == "해보고싶음":
            hobby = table.get(wish["name"])
            state = "데이터에 없어 확인 못 함" if hobby is None else blocked_by(hobby, me) or "조건에 맞음"
            result.append({"이름": wish["name"], "조건": state})
    return result


def summarize_current(me: dict) -> list[dict]:
    """좋아하는 취미가 어떤 성격인지 정리한다. 성향을 물을 때 '이런 걸 좋아하시나요?' 하고 짐작하는 데 쓴다."""
    table = {h["이름"]: h for h in read_csv("hobbies.csv")}
    result = []
    for mine in me.get("hobbies") or []:
        if mine.get("feeling") == "별로" or mine["name"] not in table:
            continue
        h = table[mine["name"]]
        result.append({"취미": h["이름"], "정적동적": h["정적동적"], "함께": h["함께"], "특징": tags(h)})
    return result
