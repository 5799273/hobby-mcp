"""추천 결과를 A4 가로 JPG 한 장(3508×2480, 300dpi)으로 그린다. 서버에 저장하지 않고 그 자리에서 만들어 돌려준다.

포스터와 같은 제목과 글꼴을 쓴다. 자리 숫자는 1754×1240을 기준으로 적는다. 빠진 취미와 예산은 넣지 않는다.
"""

import io
from functools import cache

from PIL import Image, ImageChops, ImageDraw

from .poster import INK, PAPER, PLACES, POINT, SANS, SERIF, SITE, SOFT, Z, cut_out, font, grain, tags, types, words

WIDE, HIGH, SIDE, LEFT, GAP = 1754, 1240, 80, 560, 28  # LEFT: 추천이 시작되는 자리
MOST = 12


def stamp(sheet: Image.Image, place: tuple[int, ...], wide: float, x: float, y: float, color: str) -> None:
    """포스터의 글자 그림을 원하는 폭으로 줄여 찍는다"""
    ink = types().crop(place)
    ink = ink.crop((0, 0, ink.getbbox()[2], ink.height))
    ink = ink.resize((round(wide * Z), round(ink.height * wide * Z / ink.width)), Image.Resampling.LANCZOS)
    sheet.paste(color, (round(x * Z), round(y * Z)), ink)


def wrap(text: str, size: float, room: float, most: int) -> list[str]:
    """낱말 사이에서 줄을 바꾼다. 넘치면 끝을 줄임표로 바꾼다."""
    face, lines = font(SANS, size), [""]
    for part in text.split():
        longer = f"{lines[-1]} {part}".strip()
        if lines[-1] and face.getlength(longer) > room * Z:
            lines.append(part)
        else:
            lines[-1] = longer
    if len(lines) > most:
        lines = lines[:most]
        lines[-1] += "…"
    for n, line in enumerate(lines):
        while len(line) > 1 and face.getlength(line) > room * Z:
            line = line[:-2] + "…"
        lines[n] = line
    return lines


def fitted(path, text: str, size: int, room: float):
    """칸에 들어가는 가장 큰 글자"""
    while size > 12 and font(path, size).getlength(text) > room * Z:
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


def draw_result(items: list[dict]) -> bytes:
    """items: 번호, 이름, 묶음, 이유. 많아도 12개까지 그린다."""
    items = items[:MOST]
    sheet = Image.new("RGB", (WIDE * Z, HIGH * Z), PAPER)
    draw = ImageDraw.Draw(sheet)
    stamp(sheet, PLACES["title"], 390, SIDE, SIDE, INK)
    stamp(sheet, PLACES["slogan"], 330, SIDE, 296, POINT)
    draw.text((SIDE * Z, (HIGH - SIDE) * Z), SITE["주소"].split("://")[-1], font=font(SANS, 19), fill=SOFT, anchor="ls")

    count = len(items)
    across = count if count <= 3 else 2 if count == 4 else 3 if count <= 9 else 4
    rows = -(-count // across)
    wide = (WIDE - SIDE - LEFT - GAP * (across - 1)) / across
    high = (HIGH - 2 * SIDE - GAP * (rows - 1)) / rows
    big = rows == 1
    name_size, small, lead, most = (38, 22, 34, 4) if big else (28, 19, 28, 2)
    reasons = [wrap(item["이유"], small, wide, most) for item in items]
    most = max(map(len, reasons))
    head, below = 44, (112 if big else 74) + lead * most + (0 if big else 4)
    top = SIDE
    if big and count > 1:  # 진열칸이 너무 길쭉해지지 않게 줄이고 아래로 맞춘다
        high = min(high, head + wide * 1.4 + below)
        top = HIGH - SIDE - high
    for n, item in enumerate(items):
        row, col = divmod(n, across)
        x, y = LEFT + col * (wide + GAP), top + row * (high + GAP)
        if not col or items[n - 1]["묶음"] != item["묶음"]:  # 같은 묶음끼리 제목과 선을 함께 쓴다
            run = 1
            while col + run < across and n + run < count and items[n + run]["묶음"] == item["묶음"]:
                run += 1
            end = x + run * wide + (run - 1) * GAP
            draw.text((x * Z, (y + 22) * Z), item["묶음"], font=fitted(SERIF, item["묶음"], 24, end - x), fill=INK, anchor="ls")
            draw.line([x * Z, (y + 34) * Z, end * Z, (y + 34) * Z], fill=INK, width=2)
        box = (round(wide * Z), round((high - head - below) * Z))
        spot = (round(x * Z), round((y + head) * Z))
        sheet.paste(niche(*box), spot)
        thing = cut_out(item["번호"])[0]
        k = min(box[0] * 0.84 / thing.width, box[1] * 0.8 / thing.height)
        thing = thing.resize((round(thing.width * k), round(thing.height * k)), Image.Resampling.LANCZOS)
        sheet.paste(thing, (spot[0] + (box[0] - thing.width) // 2, spot[1] + round(box[1] * 0.93) - thing.height), thing)

        at = y + high - below
        number = tags(list(words()).index(item["번호"]))[1]
        stamp(sheet, number, 118 if big else 92, x, at + (20 if big else 13), POINT)
        base = at + (88 if big else 62)
        draw.text((x * Z, base * Z), item["이름"], font=fitted(SERIF, item["이름"], name_size, wide), fill=INK, anchor="ls")
        for k, line in enumerate(reasons[n]):
            draw.text((x * Z, (base + lead + 4 + k * lead) * Z), line, font=font(SANS, small), fill=SOFT, anchor="ls")
    out = io.BytesIO()
    ImageChops.add(sheet, grain().resize(sheet.size), 1, -128).save(out, "JPEG", quality=88, dpi=(300, 300), optimize=True)
    return out.getvalue()
