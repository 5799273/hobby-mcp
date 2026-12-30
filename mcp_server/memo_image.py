"""메모 글을 INDEX : HOBBY 자판기 그림(jpg)으로 그린다.

그림은 남에게 보여 주기 쉬워서 취미 이름만 넣는다. 적은 이유, 시간, 예산은 글 파일에만 있다.
"""

from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont

from recommend import read_csv

OBJECTS = Path(__file__).resolve().parent / "objects"  # 취미마다의 오브제 그림. 이름은 INDEX 번호

ZOOM = 2  # 두 배로 크게 그린 뒤 줄여서 선을 매끄럽게 한다
WIDTH, SIDE = 1080, 64
IVORY, PAPER, INK, SOFT, POINT = "#f3efe6", "#fbf9f4", "#232526", "#5d6062", "#6e1f30"
# Windows, Mac, Linux에 있는 한글 글꼴. 앞은 보통, 뒤는 굵은 글꼴이다.
FONTS = [
    ("C:/Windows/Fonts/malgun.ttf", "C:/Windows/Fonts/malgunbd.ttf"),
    ("/System/Library/Fonts/AppleSDGothicNeo.ttc", "/System/Library/Fonts/AppleSDGothicNeo.ttc"),
    ("/usr/share/fonts/truetype/nanum/NanumGothic.ttf", "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf"),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
]
TITLE_FONTS = ["C:/Windows/Fonts/arialbd.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"]
SLOGAN_FONTS = ["C:/Windows/Fonts/MTCORSVA.TTF", "C:/Windows/Fonts/georgiai.ttf", "/System/Library/Fonts/Supplemental/Georgia Italic.ttf"]
SECTIONS = ["하고 있는 취미", "해 보고 싶은 취미", "좋아한다고 한 취미", "추천받아 관심 있는 취미"]
COLUMNS = 3


def read_memo(memo: str) -> dict[str, list[str]]:
    """메모 글을 제목마다 나눈다. 예: {"하고 있는 취미": ["산책: 여유로워서"]}"""
    parts, now = {}, ""
    for line in memo.splitlines():
        if line.startswith("- "):
            parts.setdefault(now, []).append(line[2:])
        elif line and not line.startswith("─"):
            now = line.strip("[]")
    return parts


def draw_memo(memo: str, target) -> None:
    """target은 저장할 파일 위치나 메모리 버퍼"""
    pair = next((p for p in FONTS if Path(p[0]).exists() and Path(p[1]).exists()), None)
    if not pair:
        raise OSError("한글 글꼴을 찾지 못했다")
    title_font = next((p for p in TITLE_FONTS if Path(p).exists()), pair[1])
    slogan_font = next((p for p in SLOGAN_FONTS if Path(p).exists()), pair[0])

    parts = read_memo(memo)
    lists = [(title, [x.split(": ")[0] for x in parts.get(title, [])]) for title in SECTIONS]
    lists = [part for part in lists if part[1]]
    if not lists:  # 모은 취미가 없으면 추천을 진열한다
        ideas = [n for x in parts.get("지금 정보로 추천하는 취미", []) for n in x.split(": ", 1)[-1].split(", ")]
        lists = [("추천 취미", ideas[:8])] if ideas else []
    table = {h["이름"]: h for h in read_csv("hobbies.csv")}

    # 종이 길이를 먼저 잰다
    top, head, row = 480, 70, 366
    inside = sum(head + row * -(-len(names) // COLUMNS) for _, names in lists) or 160
    height = top + 28 + inside + 28 + 162 + 64
    image = Image.new("RGB", (WIDTH * ZOOM, height * ZOOM), IVORY)
    pen = ImageDraw.Draw(image)

    def zoom(*values):
        return [round(v * ZOOM) for v in values]

    def write(text, x, y, size, color=INK, path=pair[1], room=WIDTH, anchor="lm"):
        """칸보다 길면 글자를 줄이고, 그래도 길면 끝을 줄임표로 바꾼다."""
        while size > 20 and ImageFont.truetype(path, size * ZOOM).getlength(text) > room * ZOOM:
            size -= 1
        face = ImageFont.truetype(path, size * ZOOM)
        while len(text) > 1 and face.getlength(text) > room * ZOOM:
            text = text[:-2] + "…"
        pen.text(zoom(x, y), text, font=face, fill=color, anchor=anchor)

    def fade(size, colors):
        """위에서 아래로 색이 변하는 판"""
        strip = Image.new("RGB", (1, len(colors)))
        strip.putdata([ImageColor.getrgb(c) for c in colors])
        return strip.resize(size, Image.BICUBIC)

    def niche(x, y, size, picture):
        """따뜻한 조명이 켜진 정사각형 진열 칸"""
        n = size * ZOOM
        tile = fade((n, n), ["#fff6ea", "#fdecd7", "#f6e0c8", "#f0d5bb", "#ebccb0"])
        floor = round(n * 0.21)
        tile.paste(fade((n, floor), ["#e9cfb4", "#f8e6d2"]), (0, n - floor))
        if picture.exists():
            thing = Image.open(picture).convert("RGBA").resize((n, n), Image.LANCZOS)
            tile.paste(thing, (0, 0), thing)
        image.paste(tile, tuple(zoom(x, y)))
        pen.rectangle(zoom(x, y, x + size, y + size), outline="#e3d3c0", width=ZOOM)

    # 제목과 슬로건
    write("INDEX :", SIDE - 8, 128, 150, path=title_font)
    write("HOBBY", SIDE - 8, 268, 150, path=title_font)
    write("An index of things you might love.", SIDE, 376, 50, POINT, path=slogan_font)
    write("당신이 좋아하게 될지도 모르는 것들.", SIDE, 426, 27, SOFT, pair[0])
    write(memo.splitlines()[1], WIDTH - SIDE, 426, 24, SOFT, pair[0], anchor="rm")

    # 매트한 흰 진열장. 위에는 와인색 띠를 얹는다
    left, right, y = SIDE + 32, WIDTH - SIDE - 32, top + 28
    pen.rectangle(zoom(SIDE, top, WIDTH - SIDE, height - 64), fill="#faf8f3", outline="#ddd7cb", width=2 * ZOOM)
    pen.rectangle(zoom(SIDE, top, WIDTH - SIDE, top + 12), fill=POINT)
    gap = 22
    size = (right - left - gap * (COLUMNS - 1)) // COLUMNS
    for title, names in lists:
        write(title, left, y + 36, 28)
        y += head
        for start in range(0, len(names), COLUMNS):
            for n, name in enumerate(names[start:start + COLUMNS]):
                x, hobby = left + (size + gap) * n, table.get(name)
                niche(x, y, size, OBJECTS / f"{hobby['번호'] if hobby else 'none'}.webp")
                if hobby:
                    write(f"INDEX {hobby['번호']}", x, y + size + 22, 18, POINT, title_font)
                write(name, x, y + size + (50 if hobby else 26), 25, room=size)
            y += row
    if not lists:
        write("아직 비어 있습니다.", WIDTH / 2, y + 80, 30, SOFT, pair[0], anchor="mm")

    # 나오는 곳
    y = top + 28 + inside + 28
    image.paste(fade(tuple(zoom(right - left, 130)), ["#d9b797", "#f0d8c0", "#f8e6d2"]), tuple(zoom(left, y)))
    image.resize((WIDTH, height), Image.LANCZOS).save(target, "JPEG", quality=93)
