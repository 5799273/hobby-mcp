"""메일 쓰기와 보내기. RESEND_API_KEY와 MAIL_FROM이 없으면 아무것도 보내지 않는다.

확인 메일은 신청한 사람에게 바로 보내고, 안내 메일은 운영자가 관리 화면(admin.py)에서 보낸다.
"""

import html
import json
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from hashlib import sha256

from mcp_client.poster import SITE

from .db import Database, Refused, now
from .settings import value

BRAND = "INDEX : HOBBY"
KINDS = {"launch": "매거진 출시 및 할인 혜택 안내", "news": "새로운 서비스와 콘텐츠 소식"}
AT_ONCE = 50


class NotSent(Exception):
    """메일 회사가 받지 않았다. 다시 보내도 된다."""


class Unsure(Exception):
    """보냈는지 알 수 없다. 두 번 갈 수 있으니 저절로 다시 보내지 않는다."""


class Resend:
    """https://resend.com/docs/api-reference/emails/send-batch-emails"""

    url = "https://api.resend.com/emails/batch"

    def __init__(self, key: str, sender: str):
        self.key, self.sender = key, sender

    def send(self, letters: list[dict], once: str) -> None:
        """once가 같으면 다시 불러도 하루 안에는 한 번만 나간다."""
        body = [{"from": f'"{BRAND}" <{self.sender}>', **letter} for letter in letters]
        ask = urllib.request.Request(self.url, json.dumps(body).encode(), {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json", "Idempotency-Key": once, "User-Agent": "index-hobby/1.0"})
        try:
            with urllib.request.urlopen(ask, timeout=15) as answer:
                answer.read()
        except urllib.error.HTTPError as error:
            raise (NotSent if error.code < 500 else Unsure)(f"메일 회사의 답 {error.code}") from None
        except (OSError, ValueError) as error:
            raise Unsure(type(error).__name__) from None


def mailer() -> Resend | None:
    return Resend(value("RESEND_API_KEY"), value("MAIL_FROM")) if value("RESEND_API_KEY") and value("MAIL_FROM") else None


def today() -> str:
    day = datetime.now(timezone(timedelta(hours=9)))
    return f"{day.year}년 {day.month}월 {day.day}일"


def stop_link(code: str) -> str:
    return f"{SITE['주소']}/stop?code={code}"


def letter(to: str, subject: str, text: str, code: str) -> dict:
    link = stop_link(code)
    page = html.escape(text).replace(html.escape(link), f'<a href="{html.escape(link)}" style="color:#6e1f30">{html.escape(link)}</a>')
    return {"to": [to], "subject": subject, "text": text,
            "html": f'<div style="max-width:560px;margin:0 auto;padding:24px;color:#232526;font:16px/1.7 sans-serif;white-space:pre-line;word-break:keep-all">{page}</div>',
            "headers": {"List-Unsubscribe": f"<{link}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}}


def confirm_letter(to: str, code: str, launch: bool, news: bool) -> dict:
    """신청과 동의를 처리한 결과. 광고를 넣지 않는다."""
    agreed = "\n".join(f"· {name}" for name, yes in zip(KINDS.values(), (launch, news)) if yes)
    return letter(to, f"[{BRAND}] 출시 알림 신청을 처리했어요",
                  f"{BRAND}\n\n{today()}에 아래 광고성 정보 수신 동의를 처리했어요.\n{agreed}\n\n신청하신 적이 없거나 그만 받고 싶으시면 아래 주소에서 취소해 주세요. 로그인은 필요 없어요.\n{stop_link(code)}\n\n"
                  f"보내는 사람: {BRAND} ({value('OPERATOR_NAME')})\n문의: {value('OPERATOR_EMAIL')}", code)


def ad_letter(to: str, code: str, subject: str, text: str) -> dict:
    """안내 메일. 정보통신망법에 따라 제목의 (광고), 보내는 사람의 연락처, 로그인 없는 수신거부가 저절로 들어간다."""
    if not (value("OPERATOR_PHONE") and value("OPERATOR_ADDRESS") and value("OPERATOR_NAME") and value("OPERATOR_EMAIL")):
        raise Refused("안내 메일에는 보내는 사람의 이름, 이메일, 전화번호, 주소가 모두 있어야 해요. .env 파일을 확인해 주세요.")
    return letter(to, f"(광고) {subject}",
                  f"{text.strip()}\n\n\n{BRAND} ({value('OPERATOR_NAME')})\n이메일 {value('OPERATOR_EMAIL')} · 전화 {value('OPERATOR_PHONE')}\n주소 {value('OPERATOR_ADDRESS')}\n\n"
                  f"이 메일은 광고성 정보 수신에 동의하신 분께 보내요.\n수신거부 (Unsubscribe): {stop_link(code)}", code)


def confirm(signups, post, email: str, code: str) -> None:
    """확인 메일을 보내지 못해도 신청은 그대로다. 관리 화면에서 다시 보낼 수 있다."""
    found = signups.who(code)
    if not post or not found:
        return
    try:
        post.send([confirm_letter(email, code, bool(found[1]), bool(found[2]))], f"confirm-{sha256(f'{code}{found[1]}{found[2]}'.encode()).hexdigest()[:40]}")
        signups.told(code)
    except (NotSent, Unsure, Refused) as error:
        print("확인 메일 오류:", type(error).__name__, error if isinstance(error, NotSent) else "")


def letter_id(kind: str, subject: str, text: str) -> str:
    return sha256("\n".join((kind, subject.strip(), text.strip())).encode()).hexdigest()[:16]


WAITING = "from signups where {kind}_agreed is not null and code not in (select code from sends where letter=?)"


def left(db: Database, kind: str, subject: str, text: str) -> int:
    """이 편지를 아직 받지 않은 사람 수"""
    return db.run(("select count(*) " + WAITING.format(kind=kind), (letter_id(kind, subject, text),)))[0][0]


def send_all(db: Database, post, kind: str, subject: str, text: str, limit: int) -> dict:
    """동의한 사람에게만, 같은 편지는 한 번만 보낸다. 보내기 직전에 동의를 다시 확인한다."""
    if kind not in KINDS or not subject.strip() or not text.strip():
        raise Refused("받을 사람, 제목, 내용을 모두 채워 주세요.")
    name, sent = letter_id(kind, subject, text), 0
    while sent < limit:
        people = db.run(("select code, email " + WAITING.format(kind=kind) + " order by applied, email limit ?", (name, min(AT_ONCE, limit - sent))))
        if not people:
            break
        letters = [ad_letter(email, code, subject.strip(), text) for code, email in people]
        # 보내는 도중에 꺼져도 두 번 가지 않게 먼저 적어 둔다
        db.run(*[("insert into sends values (?,?,'확인필요',?)", (name, code, now())) for code, _ in people])
        try:
            post.send(letters, f"{name}-{sha256(''.join(code for code, _ in people).encode()).hexdigest()[:40]}")
        except NotSent as error:
            db.run(*[("delete from sends where letter=? and code=?", (name, code)) for code, _ in people])
            return {"sent": sent, "stopped": f"{error}. 보내지 않았으니 까닭을 고친 뒤 다시 보내면 돼요."}
        except Unsure as error:
            return {"sent": sent, "stopped": f"{len(people)}명은 보냈는지 확실하지 않아요({error}). 두 번 가지 않도록 다시 보내지 않아요. Resend 화면에서 확인해 주세요."}
        db.run(*[("update sends set state='보냄' where letter=? and code=?", (name, code)) for code, _ in people])
        sent += len(people)
    return {"sent": sent, "stopped": ""}
