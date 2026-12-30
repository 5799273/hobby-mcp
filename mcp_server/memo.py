"""저장된 내 정보를 사람이 읽기 좋은 메모로 정리한다."""

from datetime import date

import recommend as rec

LINE = "─" * 32


def money(value: int) -> str:
    return "0원" if value == 0 else f"{value}만 원"


def write_memo(me: dict) -> str:
    said = {h["name"]: h for h in me.get("hobbies") or []}
    status = {h["name"]: h["status"] for h in me.get("my_list") or []}
    for name, h in said.items():  # 목록에 담지 않고 말만 한 취미
        if name not in status:
            status[name] = "별로" if h["feeling"] == "별로" else "하는중" if h.get("doing") else "좋아함"

    lines = ["나의 취미 메모", date.today().strftime("%Y년 %m월 %d일"), LINE]
    titles = [
        ("하는중", "하고 있는 취미"), ("해보고싶음", "해 보고 싶은 취미"), ("좋아함", "좋아한다고 한 취미"),
        ("추천받음", "추천받아 관심 있는 취미"), ("그만둠", "그만둔 취미"), ("별로", "나와 안 맞는 취미"),
    ]
    for key, title in titles:
        names = [name for name, s in status.items() if s == key]
        if names:
            lines += ["", f"[{title}]"]
        for name in names:
            comment = " ".join(said.get(name, {}).get("comment", "").split())  # 줄바꿈을 없앤다
            lines.append(f"- {name}" + (f": {comment}" if comment else ""))

    about = []
    if me.get("energy") in ("정적", "동적"):
        about.append("차분한 것이 좋음" if me["energy"] == "정적" else "움직이는 것이 좋음")
    elif me.get("energy"):
        about.append("차분한 것과 움직이는 것 모두 좋음")
    when = {"정적일때": "차분한 취미는", "동적일때": "움직이는 취미는", "평일": "평일에는", "주말": "주말에는"}
    how = {"혼자": "혼자", "같이": "여럿이", "정적": "차분하게", "동적": "활발하게", "집": "집에서", "밖": "밖에서"}
    for case in me.get("cases") or []:
        wants = [how[case[k]] for k in ("place", "company", "energy") if case.get(k)]
        about.append(f"{when[case['when']]} {', '.join(wants)}")
    if me.get("company") in ("혼자", "같이"):
        about.append(f"{how[me['company']]} 하는 것이 좋음")
    if me.get("indoor") in ("실내", "실외"):
        about.append(f"{me['indoor']}에서 하는 것이 좋음")
    if me.get("difficulty") in ("쉬움", "어려움"):
        about.append("쉽게 배우는 것이 좋음" if me["difficulty"] == "쉬움" else "오래 익히는 것이 좋음")
    if me.get("popularity") in ("흔함", "드묾"):
        about.append("많이들 하는 것이 좋음" if me["popularity"] == "흔함" else "흔치 않은 것이 좋음")
    if me.get("certificate") == "자격증만":
        about.append("자격증을 딸 수 있는 것을 찾음")
    if about:
        lines += ["", "[내 성향]"] + [f"- {x}" for x in about]

    time = [me["time_note"]] if me.get("time_note") else []
    for slot in me.get("free_slots") or []:
        days = "·".join(slot["days"]) if len(slot["days"]) < 7 else "요일 상관없이"
        when_ = "" if slot["time_of_day"] == "하루종일" and slot["minutes"] < 480 else " " + slot["time_of_day"]
        time.append(days + when_ + (f", 한 번에 {slot['minutes']}분" if slot["minutes"] < 1440 else ""))
    if time:
        lines += ["", "[취미에 쓸 수 있는 시간]"] + [f"- {x}" for x in time]

    budget = [
        f"{label} {money(me[key])}"
        for key, label in (("monthly_budget_comfortable", "한 달에 부담 없는 금액"), ("monthly_budget_max", "한 달 최대"),
                           ("starting_budget_max", "처음 장비 비용 최대"))
        if me.get(key) is not None
    ]
    if budget:
        lines += ["", "[예산]"] + [f"- {x}" for x in budget]

    if len(lines) == 3:
        return "\n".join(lines + ["", "아직 저장된 내용이 없어요."]) + "\n"
    groups = rec.recommend_groups(me)["묶음"]
    if groups:
        lines += ["", LINE, "지금 정보로 추천하는 취미"]
        for group in groups:
            lines.append(f"- {group['제목']}: {', '.join(h['이름'] for h in group['추천'])}")
    return "\n".join(lines) + "\n"
