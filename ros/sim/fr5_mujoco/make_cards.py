"""과일 꼬치 카드를 만든다. 실물 카드 한 장에는 꼬챙이 2줄(줄마다 과일 5개, 10종이 한 번씩)이 있지만,
카드를 반으로 잘라 한 줄씩 보여 주고 꼬챙이도 하나만 설치하므로, 반쪽 카드 40장(card_NN_l, card_NN_r)을 만든다. 아래가 손잡이, 아래에서 위 순서로 꿴다.

사용법: python3 make_cards.py [PNG 폴더 또는 zip]   (기본 fruit_cutouts/)
  -> cards/card_01_l.png, card_01_r.png ... card_20_r.png, cards/contact_sheet.png   (카메라가 인식할 카드 그림)
  -> cards.json   (반쪽 카드 이름 → 한 줄의 과일 순서, 아래→위)  ※ 이미 있으면 덮어쓴다. 실제 카드 디자인을 따로 정했다면 그 파일을 직접 고칠 것

- 카드 한 장에 10종이 모두 한 번씩 나온다 (실물 카드 사진이 그렇다). 20장의 배치가 모두 다르다.
- REAL_CARDS 의 카드는 사용자가 준 실물 카드 사진에서 읽은 순서다. 나머지는 사진이 없어 임의로 섞은 임시 카드다.
- 카드 오른쪽 아래 번호는 카드 번호이고, 카메라는 그림(과일 순서)으로 카드를 구분해야 한다.
- 과일 그림은 모형을 만든 컷아웃(fruit_cutouts/)을 그대로 쓴다. make_pieces.py 와 같은 사진이다.
"""
import glob
import io
import json
import math
import os
import random
import sys
import zipfile

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = {n: f"{n}.png" for n in ["starfruit", "blueberry", "pineapple", "strawberry", "lemon", "grape", "pink_strawberry", "kiwi", "cracker", "orange"]}
N_CARDS, N_FRUIT = 20, 5
# 실물 카드 사진에서 읽은 카드 (번호: [왼쪽 줄, 오른쪽 줄], 아래→위)
REAL_CARDS = {
    1: [["lemon", "blueberry", "pineapple", "grape", "strawberry"],
        ["starfruit", "cracker", "pink_strawberry", "orange", "kiwi"]],
    6: [["strawberry", "pineapple", "blueberry", "starfruit", "lemon"],
        ["orange", "cracker", "kiwi", "pink_strawberry", "grape"]],
}
W, H = 600, 900                       # 카드 크기(px)
CARD_BG, PAGE_BG = (255, 255, 255, 255), (238, 238, 238, 255)
WOOD = (243, 225, 200, 255)
FONT_CANDIDATES = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                   "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"]


def load_cutouts(src):
    out = {}
    src = src or os.path.join(HERE, "fruit_cutouts")        # extract_cutouts.py 가 만든 실물 과일 컷아웃
    if os.path.isdir(src):
        read = lambda n: Image.open(os.path.join(src, n))
    else:
        z = zipfile.ZipFile(src)
        read = lambda n: Image.open(io.BytesIO(z.read(n)))
    for name, f in SRC.items():
        im = read(f).convert("RGBA")
        out[name] = im.crop(im.getchannel("A").getbbox())          # 투명 여백 제거
    return out


def pick_sequences(seed=7):
    """카드 20장: 10종을 섞어 5개씩 두 줄로 나눈다. 실물 카드(REAL_CARDS)는 그대로 넣는다. 서로 같은 카드는 없다."""
    rng, names, cards = random.Random(seed), list(SRC), []
    for no in range(1, N_CARDS + 1):
        if no in REAL_CARDS:
            cards.append(REAL_CARDS[no])
            continue
        while True:
            p = rng.sample(names, len(names))
            c = [p[:N_FRUIT], p[N_FRUIT:]]
            if c not in cards and c[::-1] not in cards:
                cards.append(c)
                break
    return cards


def draw_skewer(img, card, cut, base_xy, angle_deg):
    """한 줄을 그린다: base_xy(손잡이 아래 끝)에서 angle_deg 만큼 기울어진 방향으로 손잡이와 막대를 그리고 과일을 아래→위로 쌓는다."""
    d = ImageDraw.Draw(img)
    ux, uy = math.sin(math.radians(angle_deg)), -math.cos(math.radians(angle_deg))   # 위쪽 방향 (화면 좌표)
    bx, by = base_xy
    L = 600
    # 손잡이(아래 150px)와 막대
    hx, hy = bx + ux * 150, by + uy * 150
    d.line((bx, by, hx, hy), fill=WOOD, width=54)
    d.ellipse((bx - 27, by - 27, bx + 27, by + 27), fill=WOOD)
    d.line((hx, hy, bx + ux * L, by + uy * L), fill=WOOD, width=14)
    # 과일 중심을 막대 위에 놓는다
    t = 150 + 40
    for name in card:
        im = cut[name]
        scale = min(120 / im.width, 100 / im.height)
        im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.LANCZOS)
        t += im.height / 2
        cx, cy = bx + ux * t, by + uy * t
        img.alpha_composite(im, (int(cx - im.width / 2), int(cy - im.height / 2)))
        t += im.height / 2 - 4



def draw_half(line, number, side, cut, font):
    """카드를 반으로 자른 한 장: 꼬챙이 한 줄(과일 5개)과 카드 번호. side = "L"(왼쪽 반) 또는 "R"(오른쪽 반)."""
    w = W // 2 + 20
    card = Image.new("RGBA", (w, H), PAGE_BG)
    d = ImageDraw.Draw(card)
    d.rounded_rectangle((8, 8, w - 8, H - 8), radius=34, fill=CARD_BG)
    draw_skewer(card, line, cut, (w // 2 - 6, 850), 8)
    d = ImageDraw.Draw(card)
    bx, by, r = (50, H - 56, 26) if side == "L" else (w - 50, H - 56, 26)       # 번호는 원래 카드의 오른쪽 아래 → 오른쪽 반에만 있는 것이 자연스럽지만, 둘 다 넣어 둔다
    d.ellipse((bx - r, by - r, bx + r, by + r), fill=(205, 205, 205, 255))
    t = str(number)
    tb = d.textbbox((0, 0), t, font=font)
    d.text((bx - (tb[2] - tb[0]) / 2 - tb[0], by - (tb[3] - tb[1]) / 2 - tb[1]), t, font=font, fill=(60, 60, 60, 255))
    return card


def main():
    cut = load_cutouts(sys.argv[1] if len(sys.argv) > 1 else None)
    font_path = next((p for p in FONT_CANDIDATES if os.path.exists(p)), None)
    font = ImageFont.truetype(font_path, 26) if font_path else ImageFont.load_default()
    seqs = pick_sequences()
    out_dir = os.path.join(HERE, "cards")
    os.makedirs(out_dir, exist_ok=True)
    for f in glob.glob(os.path.join(out_dir, "card_*.png")):                # 옛 카드 그림은 지운다 (인식기가 섞어 읽지 않도록)
        os.remove(f)
    cards, names = {}, []
    for i, (left, right) in enumerate(seqs, 1):
        for side, line in (("L", left), ("R", right)):
            name = f"card_{i:02d}_{side.lower()}"           # 파일명 소문자 (CONVENTIONS.md 2절)
            draw_half(line, i, side, cut, font).convert("RGB").save(os.path.join(out_dir, name + ".png"))
            cards[name] = line
            names.append(name)
    cw = W // 2 + 20
    sheet = Image.new("RGB", (10 * (cw // 2) + 20, 4 * 450 + 20), (238, 238, 238))
    for k, name in enumerate(names):
        im = Image.open(os.path.join(out_dir, name + ".png")).resize((cw // 2, 450), Image.LANCZOS)
        sheet.paste(im, (10 + (k % 10) * (cw // 2), 10 + (k // 10) * 450))
    sheet.save(os.path.join(out_dir, "contact_sheet.png"))
    json.dump({"_설명": "반으로 자른 카드 40장 → 꼬챙이 한 줄의 과일 순서 (아래→위, 즉 꿰는 순서). card_NN_l = 원래 카드의 왼쪽 줄, card_NN_r = 오른쪽 줄. "
                        "원래 카드 20장 중 card_01, card_06 은 실물 카드 사진에서 읽은 것이고 나머지는 임시. "
                        "실제 카드 그림에 맞춰 이 파일을 고치면 된다. make_cards.py 를 다시 실행하면 덮어쓴다.",
               "cards": cards}, open(os.path.join(HERE, "cards.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"반쪽 카드 {len(cards)}장 생성 → cards/ (실물 사진 기반: 카드 {sorted(REAL_CARDS)}번, 나머지 임시)")


if __name__ == "__main__":
    main()
