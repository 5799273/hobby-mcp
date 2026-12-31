"""방문, 추천, 다운로드, 공유, 신청이 몇 번 있었는지와 어느 광고에서 왔는지만 센다.

쿠키, 인터넷 주소, 적은 답변은 저장하지 않는다. 세지 못해도 화면은 그대로 쓸 수 있다.
"""

import re
from datetime import datetime, timedelta, timezone

from .db import Database

EVENTS = {"visit": "방문", "start": "추천 시작", "done": "추천 완료", "download": "포스터 다운로드", "share": "공유 누름", "signup": "이메일 신청"}
MANY = 200  # 하루에 나눠 셀 수 있는 광고 이름의 수. 넘으면 '기타'로 모은다
seen: set[tuple] = set()


def today() -> str:
    return datetime.now(timezone(timedelta(hours=9))).date().isoformat()


def clean(word) -> str:
    return re.sub(r"[^0-9a-z가-힣_.\-]", "", str(word or "").lower())[:40]


def count(db: Database, body: dict) -> bool:
    what = body.get("what")
    if not isinstance(what, str) or what not in EVENTS:
        return False
    day, where = today(), tuple(clean(body.get(key)) for key in ("source", "medium", "campaign"))
    if any(where) and (day, *where) not in seen:
        seen.difference_update([s for s in seen if s[0] != day])
        if len(seen) >= MANY:
            where = ("기타", "", "")
        else:
            seen.add((day, *where))
    db.run(("insert into counts values (?,?,?,?,?,1) on conflict (day, what, source, medium, campaign) do update set n=counts.n+1", (day, what, *where)))
    return True
