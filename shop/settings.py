"""공개할 버전, 운영자 정보, 개인정보 안내. 사람마다 다른 값은 모두 환경변수로 받아서 저장소에 남지 않는다(.env.example)."""

import os

NOTICE_VERSION = "2026-12-31"  # 아래 안내나 동의 문구를 고치면 함께 바꾼다. 신청마다 어떤 안내에 동의했는지 남는다.
KEEP_DAYS = 365  # 신청한 날부터 이만큼 지나면 주소를 지운다
KEEP = "신청을 취소할 때까지. 취소하지 않아도 신청한 날부터 1년이 지나면 지워요."
NEEDED = {"DATABASE_URL": "저장할 곳", "OPERATOR_NAME": "운영자 이름", "OPERATOR_EMAIL": "문의받을 이메일", "PRIVACY_START": "개인정보처리방침 시행일"}


def value(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def edition() -> str:
    """공개할 버전. 환경변수 INDEX_EDITION으로 고르고, 적지 않으면 가장 조심스러운 free다.

    free      A안. 추천, 포스터, 공유만 있다. 매거진 이야기도 이메일 칸도 없다.
    preorder  B안. 매거진 미리보기와 출시 알림 신청이 더 있다.
    """
    return "preorder" if value("INDEX_EDITION") == "preorder" else "free"


def missing() -> list[str]:
    """신청을 받기 전에 채워야 하는 것. PRIVACY_START는 운영자가 처리방침을 읽고 확인했다는 뜻으로 마지막에 적는다."""
    return [name for name in NEEDED if not value(name)]


def privacy() -> list[list[str]]:
    """개인정보 수집·이용 동의 칸 아래에 그대로 보이는 안내"""
    return [
        ["모으는 목적", "매거진 출시와 할인 혜택 안내, 사전 신청 할인 대상 확인. 선택 동의를 하시면 새로운 서비스와 콘텐츠 소식 안내"],
        ["모으는 정보", "이메일 주소, 신청하고 동의한 때"],
        ["보관 기간", KEEP],
        ["거부할 권리", "동의하지 않으셔도 돼요. 취미 추천과 포스터는 그대로 쓸 수 있고, 출시 알림과 사전 신청 할인만 받을 수 없어요."],
    ]


def transfer() -> list[list[str]]:
    """국외 이전 동의 칸 아래의 안내. 나라와 회사는 각 회사의 공식 문서에서 2026-12-31에 확인했다."""
    return [
        ["받는 곳", "Resend (Plus Five Five, Inc., 미국, support@resend.com)\nSupabase (Supabase Pte. Ltd., 싱가포르, privacy@supabase.com)\nVercel (Vercel Inc., 미국, privacy@vercel.com)"],
        ["옮기는 정보", "이메일 주소, 신청하고 동의한 때. Resend에는 이메일 주소와 메일 내용만"],
        ["때와 방법", "신청하거나 메일을 보낼 때 암호화된 인터넷 통신으로"],
        ["쓰는 목적", "Resend는 메일 발송, Supabase는 신청 내용 보관(서울에 있는 서버), Vercel은 사이트 운영"],
        ["보관 기간", "Resend는 보낸 날부터 30일. Supabase는 위의 보관 기간과 같아요. Vercel에는 신청 내용을 보관하지 않아요."],
        ["거부할 권리", f"동의하지 않으셔도 돼요. 다만 이 회사들을 거치지 않고는 메일을 보낼 수 없어서 신청을 받을 수 없어요. 신청한 뒤에는 취소하거나 {value('OPERATOR_EMAIL') or '운영자'}(으)로 알려 주시면 돼요."],
    ]


def together(rows: list[list[str]]) -> str:
    return "\n".join(f"{name}: {words}" for name, words in rows)


def policy() -> list[tuple[str, str]]:
    """개인정보처리방침. 이메일을 받지 않는 버전에서는 이메일에 대한 내용이 빠진다."""
    who, mail, asks = value("OPERATOR_NAME") or "(운영자 이름)", value("OPERATOR_EMAIL") or "(문의 이메일)", edition() == "preorder"
    parts = [
        ("취미 추천에 적어 주신 답변", "답변은 서버에 저장하지 않고 쓰시는 브라우저에만 남아요. 추천을 계산할 때만 서버로 보내고, 계산이 끝나면 남기지 않아요. 컬렉션 화면의 ‘입력한 정보 모두 지우기’로 지울 수 있어요."),
        ("방문 숫자", "방문, 추천, 다운로드, 공유가 몇 번 있었는지와 어떤 광고 링크로 오셨는지만 세요. 누구인지 알 수 있는 정보나 쿠키는 쓰지 않아요."),
    ]
    if asks:
        parts = [
            ("출시 알림 신청", "법적 근거: 정보주체의 동의 (개인정보 보호법 제15조 제1항 제1호)\n" + together(privacy()) + "\n만 14세 미만은 신청할 수 없어요."),
            *parts,
            ("반복 신청 막기", "짧은 시간에 되풀이해 신청하는 것을 막으려고 인터넷 주소를 알아볼 수 없는 값으로 바꿔 적고, 이틀 안에 지워요."),
            ("지우는 방법", "받을 안내를 모두 취소하시거나 보관 기간이 끝나면 데이터베이스에서 되살릴 수 없게 지워요."),
            ("맡기는 곳", "Vercel Inc.: 사이트 운영\nSupabase Pte. Ltd.: 신청 내용 보관\nPlus Five Five, Inc. (Resend): 메일 발송"),
            ("국외 이전", "법적 근거: 정보주체의 별도 동의 (개인정보 보호법 제28조의8 제1항 제1호)\n" + together(transfer())),
            ("다른 곳에 주는지", "맡기는 곳 말고는 다른 회사나 사람에게 주지 않아요."),
        ]
    ask = "메일 속 ‘수신거부’나 화면 아래의 ‘신청 취소하기’를 쓰거나, " if asks else ""
    return parts + [
        ("요청할 수 있는 것", f"내 정보를 보거나 고치거나 지우거나, 처리를 멈추거나 동의를 거두고 싶으면 {ask}{mail}(으)로 알려 주세요."),
        ("안전하게 지키는 방법", "정보를 주고받을 때 암호화하고, 운영자만 저장된 정보를 볼 수 있게 하고, 본 기록을 남겨요." if asks else "정보를 주고받을 때 암호화해요."),
        ("개인정보 보호책임자", f"{who} · {mail}"),
        ("도움받을 곳", "개인정보침해 신고센터 privacy.kisa.or.kr, 전화 118\n개인정보 분쟁조정위원회 www.kopico.go.kr, 전화 1833-6972"),
        ("시행일", value("PRIVACY_START") or "(아직 시작하지 않음)"),
    ]
