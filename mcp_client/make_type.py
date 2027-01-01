"""포스터의 영문 글자 그림(poster_type.png)을 다시 만든다. mcp_server/poster_words.csv의 영문이나 번호를 고쳤을 때만 실행한다.

첫 화면과 같은 글꼴(Arial Bold, Monotype Corsiva)은 서버에 없고 파일을 나눠 줄 수도 없다.
그래서 두 글꼴이 있는 Windows에서 완성된 글자를 그림으로 만들어 둔다. 실행: python mcp_client/make_type.py
"""

import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

sys.path.append(str(Path(__file__).resolve().parent.parent))
from mcp_client.poster import CAP, HERE, NUMBER, PLACES, TYPE_SIZE, WORD, Z, tags, words  # noqa: E402

BOLD, SCRIPT = "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/MTCORSVA.TTF"


def write(sheet: Image.Image, text: str, path: str, size: float, x: int, base: int, track: float) -> None:
    """글자 사이를 조절해 쓴다. 잉크가 정확히 x에서 시작한다."""
    face, em = ImageFont.truetype(path, round(size * Z)), size * Z
    line = Image.new("L", (round(face.getlength(text) + em * 2), round(em * 2)), 0)
    at = em / 2
    for a, b in zip(text, text[1:] + " "):
        one = Image.new("L", line.size, 0)
        ImageDraw.Draw(one).text((round(at), round(em * 1.3)), a, font=face, fill=255, anchor="ls")
        line = ImageChops.lighter(line, one)
        at += face.getlength(a + b) - face.getlength(b) + track * em
    box = line.getbbox()
    sheet.paste(255, (x, base - (round(em * 1.3) - box[1])), line.crop(box))


sheet = Image.new("L", TYPE_SIZE, 0)
x, y, *_ = PLACES["title"]
write(sheet, "INDEX :", BOLD, 236, x, y + 172 * Z, -0.065)
write(sheet, "YOU", BOLD, 236, x, y + 375 * Z, -0.065)
x, y, *_ = PLACES["slogan"]
write(sheet, "Something", SCRIPT, 96, x, y + 80 * Z, 0)
write(sheet, "you might love.", SCRIPT, 96, x + 118 * Z, y + 166 * Z, 0)
x, y, *_ = PLACES["logo"]
write(sheet, "INDEX : YOU", BOLD, 66, x, y + 58 * Z, -0.045)
x, y, *_ = PLACES["motto"]
write(sheet, "Something you might love.", SCRIPT, 42, x, y + 42 * Z, 0)
x, y, *_ = PLACES["brand"]
write(sheet, "INDEX : HOBBY", BOLD, 26, x, y + 26 * Z, -0.01)
for n, row in enumerate(words().values()):
    word, number = tags(n)
    for k, line in enumerate(row["영문"].split("/")):
        write(sheet, line, BOLD, WORD, word[0], word[1] + (CAP + k * 46) * Z, -0.01)
    write(sheet, f"INDEX {row['번호']}", BOLD, NUMBER, number[0], number[1] + 26 * Z, 0.02)
sheet.save(HERE / "poster_type.png", optimize=True)
print("만들었어요:", sheet.size)
