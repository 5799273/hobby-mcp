"""추천 결과 포스터를 A4 가로 JPG 한 장(3508×2480, 300dpi)으로 그린다. 서버에 저장하지 않고 그 자리에서 만들어 돌려준다.

취향 타이틀과 해석은 taste.py가 고른 정해 둔 문구이고, 취미 소개는 mcp_server/hobby_notes.csv에 있다.
자리 숫자는 1754×1240을 기준으로 적는다. 사용자가 적은 글과 예산은 넣지 않는다.
"""

import io
from functools import cache

from PIL import Image, ImageChops, ImageDraw

from . import taste
from .poster import INK, PAPER, PLACES, POINT, SANS, SERIF, SITE, SOFT, Z, cut_out, font, grain, tags, types, words

WIDE, HIGH, SIDE, GAP = 1754, 1240, 116, 48
ASK = "당신의 취향은"
TITLE, STORY, NAME, NOTE = 70, 28, 35, 27  # 타이틀, 해석, 취미명, 취미 소개의 글자 크기
FULL = 0.82  # 타이틀은 가로폭의 이만큼까지만 쓴다
TOP, TALL = 588, 268  # 진열칸의 위쪽 자리와 높이


def stamp(sheet: Image.Image, place: tuple[int, ...], x: float, base: float, color: str, wide: float = 0) -> None:
    """글자 그림을 찍는다. 글자의 아래쪽이 base에 온다."""
    ink = types().crop(place)
    ink = ink.crop(ink.getbbox())
    if wide:
        ink = ink.resize((round(wide * Z), round(ink.height * wide * Z / ink.width)), Image.Resampling.LANCZOS)
    sheet.paste(color, (round(x * Z), round(base * Z) - ink.height), ink)


def lines_of(text: str, path, size: float, room: float) -> list[str]:
    """낱말 사이에서만 줄을 바꾼다. 가장 적은 줄 수 안에서 줄 길이를 고르게 나눠, 끝줄에 한두 글자만 남지 않게 한다. 되도록 쉼표에서 바꾸고, "나중의"처럼 뒷말을 꾸미는 말에서는 피한다."""
    parts, face = text.split(), font(path, size)

    @cache
    def best(start: int) -> tuple[int, float, tuple[str, ...]]:
        if start == len(parts):
            return 0, 0.0, ()
        found = []
        for end in range(start + 1, len(parts) + 1):
            line = " ".join(parts[start:end])
            empty = room * Z - face.getlength(line)
            if empty < 0 and end > start + 1:
                break
            count, rough, rest = best(end)
            found.append((count + 1 + (parts[end - 1] in ("한", "몇", "내")), rough + (empty / Z) ** 2 + 12000 * (line[-1] not in ",.") + 6000 * (line[-1] in "의한운"), (line, *rest)))
        return min(found)

    return list(best(0)[2])


def fitted(path, text: str, size: int, room: float, least: int = 24):
    """칸에 들어가는 가장 큰 글자"""
    while size > least and font(path, size).getlength(text) > room * Z:
        size -= 1
    return font(path, size)


@cache
def niche(wide: int, high: int) -> Image.Image:
    """위에서 빛이 내려오는 진열칸"""
    glow = Image.radial_gradient("L").resize((wide * 2, high * 2), Image.Resampling.BICUBIC).crop((wide // 2, high, wide // 2 + wide, high * 2))
    box = Image.composite(Image.new("RGB", (wide, high), "#f0cfb0"), Image.new("RGB", (wide, high), "#fff4e6"), glow)
    floor = Image.linear_gradient("L").resize((wide, high - round(high * 0.79)))
    box.paste(Image.composite(Image.new("RGB", floor.size, "#fdeedd"), Image.new("RGB", floor.size, "#f0d3b6"), floor), (0, round(high * 0.79)))
    return box


def put_thing(sheet: Image.Image, number: str, x: float, y: float, wide: float, high: float) -> tuple[float, ...]:
    """오브제를 진열칸 가운데에 놓는다. 그림자를 뺀 몸체의 넓이를 맞춰 세 그림이 비슷한 크기로 보이게 한다."""
    thing, solid = cut_out(number)
    left, top, right, bottom = solid.getbbox()
    body, tall = right - left, bottom - top
    k = min(wide * 0.86 / body, high * 0.86 / tall, (0.40 * wide * high / (body * tall)) ** 0.5)
    at_x, at_y = x + wide / 2 - (left + right) / 2 * k, y + high * 0.93 - bottom * k
    thing = thing.resize((round(thing.width * k * Z), round(thing.height * k * Z)), Image.Resampling.LANCZOS)
    layer = Image.new("RGBA", (round(wide * Z), round(high * Z)))  # 그림자가 진열칸 밖으로 나가지 않게 한다
    layer.paste(thing, (round((at_x - x) * Z), round((at_y - y) * Z)))
    sheet.paste(layer, (round(x * Z), round(y * Z)), layer)
    return at_x + left * k, at_y + top * k, at_x + right * k, at_y + bottom * k


def compose(numbers: list[str], title: str = "", tag: str = "", kind: str = "취향") -> tuple[Image.Image, dict]:
    """포스터 그림과, 시험할 때 보는 자리들"""
    sheet = Image.new("RGB", (WIDE * Z, HIGH * Z), PAPER)
    draw, room = ImageDraw.Draw(sheet), WIDE - 2 * SIDE

    def write(x, base, text, path, size, color, anchor="ls"):
        face = size if hasattr(size, "getlength") else font(path, size)
        draw.text((x * Z, base * Z), text, font=face, fill=color, anchor=anchor)
        return face.getlength(text) / Z

    stamp(sheet, PLACES["logo"], SIDE, 130, INK, 300)
    stamp(sheet, PLACES["motto"], SIDE, 178, POINT, 318)

    page = taste.story(title, tag, numbers, kind)
    head = page["타이틀"]
    if page["질문"]:
        write(SIDE, 262, ASK, SERIF, 26, SOFT)
    face = fitted(SERIF, head, TITLE, room * FULL, 52)
    head_wide = write(SIDE - 3, 350, head, SERIF, face, INK)
    lines = []
    for sentence in page["해석"]:  # 두 줄까지만. 앞 문장이 길어 두 줄이 되면 덧붙이는 뒷말은 뺀다
        more = lines_of(sentence, SERIF, STORY, room)
        if len(lines) + len(more) <= 2:
            lines += more
    for n, line in enumerate(lines):
        write(SIDE, 416 + n * 44, line, SERIF, STORY, INK)
    write(SIDE, TOP - 26, page["목록"], SERIF, 27, POINT)

    # 하나뿐이면 그림을 왼쪽에 크게, 글을 오른쪽에 두어 빈 진열칸이 길게 늘어지지 않게 한다
    alone, items = len(numbers) == 1, []
    wide = (room - GAP) / 2 if alone else (room - (len(numbers) - 1) * GAP) / len(numbers)
    tall = 420 if alone else TALL
    for n, number in enumerate(numbers):
        x, name, note = SIDE + n * (wide + GAP), taste.hobbies()[number]["이름"], lines_of(taste.notes()[number], SANS, NOTE, wide)
        sheet.paste(niche(round(wide * Z), tall * Z), (round(x * Z), TOP * Z))
        thing = put_thing(sheet, number, x, TOP, wide, tall)
        cell = (x, TOP, x + wide, TOP + tall)
        x, under = (x + wide + GAP, TOP + 118) if alone else (x, TOP + TALL)
        stamp(sheet, tags(list(words()).index(number))[1], x, under + 44, POINT, 112)
        size = fitted(SERIF, name, NAME, wide)
        write(x - 1, under + 94, name, SERIF, size, INK)
        for k, line in enumerate(note):
            write(x, under + 141 + k * 38, line, SANS, NOTE, INK)
        items.append({"그림": thing, "칸": cell, "끝": under + 141 + (len(note) - 1) * 38, "이름": size.size / Z, "이름 폭": size.getlength(name) / Z, "소개": note, "소개 폭": [font(SANS, NOTE).getlength(line) / Z for line in note]})

    stamp(sheet, PLACES["brand"], SIDE, HIGH - 64, INK)
    write(WIDE - SIDE, HIGH - 64, SITE["주소"].split("://")[-1], SANS, 25, INK, "rs")
    where = {"타이틀": head, "타이틀 크기": face.size / Z, "타이틀 폭": head_wide, "해석": lines, "해석 폭": [font(SERIF, STORY).getlength(line) / Z for line in lines], "폭": room, "칸 폭": wide, "취미": items}
    return ImageChops.add(sheet, grain().resize(sheet.size), 1, -128), where


def draw_result(numbers: list[str], title: str = "", tag: str = "", kind: str = "취향") -> bytes:
    """numbers: 취미 번호 한 개에서 세 개. title, tag, kind는 taste.choose가 고른 것. 없으면 단정하지 않는 문구를 쓴다."""
    out = io.BytesIO()
    compose(numbers, title, tag, kind)[0].save(out, "JPEG", quality=88, dpi=(300, 300), optimize=True)
    return out.getvalue()
