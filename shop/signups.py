"""매거진 출시 알림 신청과 구독 취소. 이메일과 동의한 때만 저장한다."""

import secrets
from datetime import datetime, timedelta, timezone

from . import settings
from .db import Database, Refused, now
from .guard import hidden

FAILED = "지금은 저장하지 못했어요. 신청되지 않았으니 잠시 뒤 다시 눌러 주세요."
FAILED_STOP = "지금은 처리하지 못했어요. 아직 취소되지 않았으니 잠시 뒤 다시 눌러 주세요."
OFTEN = "같은 곳에서 신청이 너무 많이 들어왔어요. 한 시간 뒤에 다시 눌러 주세요."
EACH_HOUR = 30  # 한 인터넷 주소에서 한 시간에. 휴대폰은 여럿이 한 주소를 함께 쓰기도 한다


def expired() -> list[tuple]:
    """보관 기간이 지난 신청과, 이미 지난 시간의 반복 신청 기록을 지운다. 신청이 올 때마다, 그리고 하루 한 번(vercel.json) 한다."""
    old = (datetime.now(timezone.utc) - timedelta(days=settings.KEEP_DAYS)).isoformat(timespec="seconds")
    return [("delete from signups where applied<?", (old,)), ("delete from tries where hour<?", (now()[:13],))]


class Signups:
    def __init__(self, db: Database):
        self.db, self.test = db, db.test

    def run(self, failed: str, *steps) -> list[tuple]:
        """오류 글에는 주소가 섞일 수 있어서 종류만 기록한다."""
        try:
            return self.db.run(*steps)
        except Exception as error:
            print("신청 저장 오류:", type(error).__name__)
            raise Refused(failed) from None

    def knock(self, who: str, failed: str) -> None:
        """한곳에서 되풀이해 신청하는 것을 막는다. 저장하기 전에 먼저 센다."""
        hour = now()[:13]
        [(n,)] = self.run(failed, *expired(),
                          ("insert into tries values (?,?,1) on conflict (who, hour) do update set n=tries.n+1 returning n", (hidden(who, str(self.db.place), hour), hour)))
        if n > EACH_HOUR:
            raise Refused(OFTEN)

    def add(self, email: str, news: bool) -> str | None:
        """같은 주소는 한 줄만 있다. 다시 신청해도 처음 신청한 때와 먼저 한 동의는 그대로 둔다.
        확인 메일을 새로 보내야 하면 그 사람의 code를 돌려준다."""
        at = now()
        rows = self.run(FAILED, *expired(),
            ("""insert into signups values (?,?,?,?,?,?,?,null,?,null,1,null,?) on conflict (email) do update set
            told=case when signups.launch_agreed is null or (signups.news_agreed is null and excluded.news_agreed is not null) then null else signups.told end,
            notice=excluded.notice, privacy_agreed=excluded.privacy_agreed, transfer_agreed=excluded.transfer_agreed, changed=excluded.changed, discount=1,
            launch_agreed=coalesce(signups.launch_agreed, excluded.launch_agreed), launch_stopped=null,
            news_agreed=coalesce(signups.news_agreed, excluded.news_agreed),
            news_stopped=case when excluded.news_agreed is null then signups.news_stopped end
            returning code, told""", (email, secrets.token_urlsafe(24), at, settings.NOTICE_VERSION, at, at, at, at if news else None, at)))
        return rows[0][0] if rows[0][1] is None else None

    def told(self, code: str) -> None:
        self.run(FAILED, ("update signups set told=? where code=?", (now(), code)))

    def who(self, code: str) -> tuple | None:
        """메일 속 주소로 온 사람이 지금 받는 안내 (이메일, 출시, 소식)"""
        rows = self.run(FAILED_STOP, ("select email, launch_agreed, news_agreed from signups where code=?", (code,)))
        return rows[0] if rows else None

    def stop(self, launch: bool, news: bool, *, email: str = "", code: str = "") -> None:
        """고른 안내만 멈춘다. 받을 안내가 하나도 없으면 주소까지 지운다."""
        at, key, value = now(), "code" if code else "email", code or email
        steps = []
        if launch:
            steps.append((f"update signups set launch_agreed=null, launch_stopped=?, discount=0, changed=? where {key}=? and launch_agreed is not null", (at, at, value)))
        if news:
            steps.append((f"update signups set news_agreed=null, news_stopped=?, changed=? where {key}=? and news_agreed is not null", (at, at, value)))
        steps.append((f"delete from signups where {key}=? and launch_agreed is null and news_agreed is null", (value,)))
        self.run(FAILED_STOP, *steps)
