"""취향 포스터를 2160×2700 JPG로 그린다. 취미의 번호, 이름, 문구, 그림만 넣고 사용자가 적은 것은 넣지 않는다.

서버에서 그리기 때문에 휴대폰마다 글꼴이 달라지거나 한글이 깨지지 않고, 진짜 그림 주소가 있어서
카카오톡 안에서도 길게 눌러 저장할 수 있다. 아래의 자리 숫자는 모두 1080×1350을 기준으로 적는다.
문구는 mcp_server/poster_words.csv에 있다. AI를 부르지 않는다.
"""

import csv
import io
import json
from functools import cache, lru_cache
from pathlib import Path
from random import Random
from statistics import NormalDist

from PIL import Image, ImageChops, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SITE = json.loads((HERE / "site.json").read_text(encoding="utf-8"))
SERIF, SANS = ROOT / "magazine" / "fonts" / "NotoSerifKR-Medium.ttf", ROOT / "mcp_server" / "fonts" / "NotoSansKR-Regular.ttf"
BOLD = SANS.with_name("NotoSansKR-Bold.ttf")
Z = 2  # 두 배 크기로 그린다
WIDE, HIGH, SIDE = 1080, 1350, 60
PAPER, INK, SOFT, POINT, WHITE, EDGE = "#f3efe6", "#232526", "#655f58", "#6e1f30", "#fbf9f4", "#c9c5bb"
FLOOR, LINE = 1158, 1172  # 그림이 놓이는 자리, 문구 위의 가는 선
RANKS = ("#762f40", "#a54c35", "#926619", "#596c42", "#356477", "#725373")  # 추천 순위 NO.1에서 NO.6까지의 색
TAB, BAND, FILM = 208, 65, 83  # 순위 탭의 너비, 색 띠와 투명 필름의 높이. 제목의 콜론(오른쪽 끝 795)에 닿지 않는 크기다

# 영문 글자 그림(poster_type.png)의 자리. 그림 안의 픽셀로 적는다. make_type.py와 함께 쓴다.
WORD, NUMBER, CAP = 40, 32, 38  # 이름표 글자 크기 둘, 이름표 칸 위에서 첫 줄 기준선까지
TYPE_SIZE = (2640, 6700)
PLACES = {"title": (0, 0, 1700, 780), "slogan": (0, 780, 1700, 1180),
          "logo": (1740, 0, 2640, 150), "motto": (1740, 170, 2640, 300), "brand": (1740, 320, 2640, 400)}  # 뒤의 셋은 추천 결과에 쓰는 한 줄짜리


def tags(n: int) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """n번째 취미의 영문 이름과 INDEX 번호가 있는 자리"""
    x, y, a, b = n % 4 * 660, 1200 + n // 4 * 180, n % 8 * 330, 5760 + n // 8 * 70
    return (x, y, x + 660, y + 180), (a, b, a + 330, b + 70)


@cache
def words() -> dict[str, dict]:
    with open(ROOT / "mcp_server" / "poster_words.csv", encoding="utf-8-sig", newline="") as file:
        return {row["번호"]: row for row in csv.DictReader(file)}


@cache
def types() -> Image.Image:
    return Image.open(HERE / "poster_type.png").convert("L")


@cache
def font(path: Path, size: float) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), round(size * Z))


@cache
def paper() -> Image.Image:
    """취미가 달라도 같은 부분: 종이, 제목, 슬로건, 선, 주소"""
    sheet = Image.new("RGB", (WIDE * Z, HIGH * Z), PAPER)
    sheet.paste(INK, (SIDE * Z, 62 * Z), types().crop(PLACES["title"]))
    sheet.paste(POINT, (SIDE * Z, 469 * Z), types().crop(PLACES["slogan"]))
    draw = ImageDraw.Draw(sheet)
    draw.line([SIDE * Z, LINE * Z, (WIDE - SIDE) * Z, LINE * Z], fill=INK, width=3)
    draw.text(((WIDE - SIDE) * Z, 1292 * Z), SITE["주소"].split("://")[-1], font=font(SANS, 19), fill=SOFT, anchor="rs")
    return sheet


@cache
def grain() -> Image.Image:
    """인쇄한 종이 같은 아주 옅은 결. 언제 그려도 같아서 미리보기와 저장한 그림이 똑같다."""
    bell = [round(128 + 4 * NormalDist().inv_cdf((n + 0.5) / 256)) for n in range(256)]
    dots = Image.frombytes("L", (WIDE, HIGH), Random(98).randbytes(WIDE * HIGH)).point(bell)
    dots = dots.resize((WIDE * Z, HIGH * Z), Image.Resampling.BILINEAR)
    return Image.merge("RGB", (dots, dots, dots))


def label(place: tuple[int, ...], bottom: int, tall: int) -> tuple[float, ...]:
    """자판기 진열칸의 이름표 자리. 왼쪽 끝을 맞추고 글자 길이에 맞춰 늘어난다."""
    return SIDE, bottom - tall, SIDE + types().crop(place).getbbox()[2] / Z + 52, bottom


def put_label(sheet: Image.Image, box: tuple[float, ...], place: tuple[int, ...], down: int, color: str) -> None:
    ImageDraw.Draw(sheet).rectangle([round(k * Z) for k in box], fill=WHITE, outline=EDGE, width=3)
    sheet.paste(color, ((SIDE + 26) * Z, round((box[1] + down) * Z)), types().crop(place))


@lru_cache(maxsize=8)
def soft_edge(size: tuple[int, int]) -> Image.Image:
    """가장자리로 갈수록 옅어지는 틀. 그림 끝에서 잘린 그림자가 네모나게 보이지 않게 한다."""
    wide, high = size
    across, down = Image.new("L", (wide, 1)), Image.new("L", (1, high))
    for line, long in ((across, wide), (down, high)):
        line.putdata([round(255 * (1 - (1 - min(1, n / 110, (long - 1 - n) / 110)) ** 2)) for n in range(long)])
    return ImageChops.multiply(across.resize(size), down.resize(size))


def cut_out(number: str) -> tuple[Image.Image, Image.Image]:
    """오브제 그림과, 그림자를 뺀 부분"""
    thing = Image.open(ROOT / "magazine" / "objects" / f"{number}.webp").convert("RGBA")
    thing = thing.crop(thing.getbbox())
    alpha = thing.getchannel("A")
    solid = alpha.point(lambda a: 255 * (a > 200))
    thing.putalpha(Image.composite(alpha, ImageChops.multiply(alpha, soft_edge(thing.size)), solid))
    return thing, solid


def put_thing(sheet: Image.Image, number: str, clear: list[tuple[int, ...]]) -> tuple[float, ...]:
    """오브제를 오른쪽 아래에 가장 크게 놓는다. 이름표가 그림을 가리면 가리지 않을 때까지 조금씩 줄인다."""
    thing, solid = cut_out(number)  # 옅은 그림자는 이름표에 닿아도 된다
    k = min(800 / thing.width, 446 / thing.height)
    for _ in range(12):
        left, top = WIDE - 34 - thing.width * k, FLOOR - thing.height * k
        if not any(solid.crop([round(v / k) for v in (a - left - 6, b - top - 6, c - left + 6, d - top + 6)]).getbbox() for a, b, c, d in clear):
            break
        k *= 0.96
    thing = thing.resize((round(thing.width * k * Z), round(thing.height * k * Z)), Image.Resampling.LANCZOS)
    spot = (WIDE - 34) * Z - thing.width, FLOOR * Z - thing.height
    sheet.paste(thing, spot, thing)
    return spot[0] / Z, spot[1] / Z, WIDE - 34, FLOOR


@cache
def rank_tab(rank: int) -> Image.Image:
    """종이 위쪽에 붙이는 순위 탭. 위는 색 띠, 아래는 종이가 비치는 필름이다. 네 배로 그린 뒤 줄여 가장자리를 매끄럽게 한다."""
    k = 4 * Z
    wide, band, high = TAB * k, BAND * k, (BAND + FILM) * k
    shape = Image.new("L", (wide, high))
    ImageDraw.Draw(shape).rounded_rectangle([0, 0, wide - 1, high - 1], 11 * k, fill=255)
    # 필름: 거의 투명한 흰색. 왼쪽 위에서 오른쪽 아래로 갈수록 광택이 옅어진다
    shine = Image.linear_gradient("L").rotate(45, expand=True).crop((90, 90, 272, 272)).resize((wide, high), Image.Resampling.BICUBIC)
    tab = Image.merge("RGBA", (*Image.new("RGB", (wide, high), "#ffffff").split(), shine.point([round(96 - 72 * v / 255) for v in range(256)])))
    draw = ImageDraw.Draw(tab)
    draw.rounded_rectangle([0, 0, wide - 1, high - 1], 11 * k, outline=(120, 112, 100, 92), width=k)  # 필름의 얇은 경계
    draw.rounded_rectangle([k, k, wide - 1 - k, high - 1 - k], 10 * k, outline=(255, 255, 255, 150), width=k)
    draw.rectangle([0, 0, wide, band - 1], fill=RANKS[rank - 1])
    face = font(BOLD, 37 * 4)
    left, top, right, bottom = draw.textbbox((0, 0), f"NO.{rank}", font=face)
    draw.text(((wide - left - right) / 2, (band - top - bottom) / 2), f"NO.{rank}", font=face, fill="#ffffff")
    tab.putalpha(ImageChops.multiply(tab.getchannel("A"), shape))
    return tab.resize((TAB * Z, (BAND + FILM) * Z), Image.Resampling.LANCZOS)


def compose(number: str, name: str, rank: int = 0) -> tuple[Image.Image, dict]:
    """포스터 그림과, 시험할 때 보는 자리들. rank는 추천 순위(1에서 6). 0이면 탭을 붙이지 않는다."""
    sheet, row = paper().copy(), words()[number]
    word, index = tags(list(words()).index(number))
    small, big = label(index, 1062, 62), label(word, 990, 130 if "/" in row["영문"] else 84)
    thing = put_thing(sheet, number, [small, big])
    put_label(sheet, small, index, 16, INK)
    put_label(sheet, big, word, 57 - CAP, POINT)

    draw, lines = ImageDraw.Draw(sheet), row["카피"].split("/")
    for n, line in enumerate(lines):
        draw.text((SIDE * Z, (1230 + n * 62) * Z), line, font=font(SERIF, 46), fill=INK, anchor="ls")
    room, size = (WIDE - 2 * SIDE - 44) * Z - font(SERIF, 46).getlength(lines[0]), 38
    while size > 20 and font(SERIF, size).getlength(name) > room:
        size -= 1
    draw.text(((WIDE - SIDE) * Z, 1230 * Z), name, font=font(SERIF, size), fill=POINT, anchor="rs")
    if rank:
        sheet.paste(rank_tab(rank), ((WIDE - SIDE - TAB) * Z, 0), rank_tab(rank))
    copy = [font(SERIF, 46).getlength(line) / Z for line in lines]
    return ImageChops.add(sheet, grain(), 1, -128), {"그림": thing, "이름표": big, "번호": small, "카피": copy, "이름": size, "남은 폭": room - font(SERIF, size).getlength(name)}


@lru_cache(maxsize=128)  # 취미와 순위마다 한 번만 그린다
def draw_poster(number: str, name: str, rank: int = 0) -> bytes:
    out = io.BytesIO()
    compose(number, name, rank)[0].save(out, "JPEG", quality=88, optimize=True)
    return out.getvalue()
