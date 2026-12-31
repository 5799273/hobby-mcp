"""신청과 숫자를 담는 데이터베이스. 인터넷에서는 Postgres(DATABASE_URL), 내 컴퓨터의 시험에서는 SQLite 파일을 쓴다."""

import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

TABLES = (Path(__file__).resolve().parent / "tables.sql").read_text(encoding="utf-8")
NAMES = ("signups", "tries", "sends", "admin_log", "counts")


class Refused(ValueError):
    """주문이나 신청을 받을 수 없다. 글은 화면에 그대로 보여 준다."""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, place: Path | str):
        self.place, self.test, self.ready = place, isinstance(place, Path), False

    def connect(self):
        if self.test:
            self.place.parent.mkdir(parents=True, exist_ok=True)
            return sqlite3.connect(self.place, timeout=10)
        import psycopg

        return psycopg.connect(self.place, connect_timeout=8, prepare_threshold=None)

    def prepare(self, db) -> None:
        if self.test:
            db.executescript(TABLES)
        else:
            db.execute("select pg_advisory_xact_lock(20261231)")  # 서버 여러 대가 한꺼번에 만들지 않게 줄을 세운다
            db.execute(TABLES)
            for name in NAMES:  # 데이터베이스 회사가 표를 인터넷 주소로 열어 두더라도 읽지 못하게 한다
                db.execute(f"alter table {name} enable row level security")

    def run(self, *steps: tuple[str, tuple]) -> list[tuple]:
        """모두 저장되거나 하나도 저장되지 않는다. 마지막 것이 돌려준 줄을 준다."""
        with closing(self.connect()) as db:
            with db:
                if not self.ready:
                    self.prepare(db)
                for sql, values in steps:
                    cursor = db.execute(sql if self.test else sql.replace("?", "%s"), values)
                rows = cursor.fetchall() if cursor.description else []
        self.ready = True
        return rows
