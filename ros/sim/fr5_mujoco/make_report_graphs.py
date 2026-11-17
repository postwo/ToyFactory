"""트러블슈팅 문서용 전/후 비교 그래프(PNG)를 만든다. 수치는 이 작업 중 직접 잰 값(시뮬레이션, 규칙 기반 전문가 또는 BC 정책)이다.

사용법: python3 make_report_graphs.py [저장 폴더=../../../docs/troubleshooting/images]
  -> ba_lying_support.png, ba_contact_setting.png, ba_noise_and_card_reader.png
matplotlib 없이 PIL 만 쓴다. 색: 전 = 주황, 후 = 파랑 (색각 이상 구분 검증을 통과한 쌍), 막대 위에 값을 직접 적는다.
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "..", "..", "docs", "troubleshooting", "images"))
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
FONT_B = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
SURFACE, INK, INK2, GRID = (252, 252, 251), (11, 11, 11), (82, 81, 78), (226, 225, 220)
BEFORE, AFTER = (235, 104, 52), (42, 120, 214)
S = 2                                              # 선명하게 2배로 그린 뒤 줄인다


def font(size, bold=False):
    return ImageFont.truetype(FONT_B if bold else FONT, size * S)


def bar_chart(path, title, subtitle, groups, before_label, after_label, note=None, W=960, H=590):
    """groups = [(이름, (전 성공, 전 전체), (후 성공, 후 전체)), ...]  막대는 성공률(%)."""
    img = Image.new("RGB", (W * S, H * S), SURFACE)
    d = ImageDraw.Draw(img)
    X0, X1, Y0, Y1 = 90 * S, (W - 40) * S, 150 * S, (H - 112) * S      # 그림 영역
    d.text((40 * S, 28 * S), title, font=font(26, True), fill=INK)
    d.text((40 * S, 66 * S), subtitle, font=font(16), fill=INK2)
    lx = 40 * S                                                        # 범례
    for label, col in ((before_label, BEFORE), (after_label, AFTER)):
        d.rounded_rectangle((lx, 108 * S, lx + 16 * S, 124 * S), radius=3 * S, fill=col)
        d.text((lx + 24 * S, 104 * S), label, font=font(16), fill=INK)
        lx += 24 * S + int(font(16).getlength(label)) + 32 * S
    for p in (0, 25, 50, 75, 100):                                     # 눈금선
        y = Y1 - (Y1 - Y0) * p / 100
        d.line((X0, y, X1, y), fill=GRID, width=S)
        d.text((X0 - 12 * S, y), f"{p}%", font=font(14), fill=INK2, anchor="rm")
    n = len(groups)
    gw = (X1 - X0) / n
    bw = min(120 * S, gw * 0.28)
    for gi, (name, bef, aft) in enumerate(groups):
        cx = X0 + gw * (gi + 0.5)
        for k, ((ok, tot), col) in enumerate(((bef, BEFORE), (aft, AFTER))):
            x = cx - bw - 2 * S + k * (bw + 4 * S)
            h = (Y1 - Y0) * (ok / tot)
            d.rounded_rectangle((x, Y1 - h, x + bw, Y1 + 8 * S), radius=5 * S, fill=col)
            d.rectangle((x, Y1, x + bw, Y1 + 8 * S), fill=SURFACE)      # 바닥은 직선으로 (끝만 둥글게)
            d.text((x + bw / 2, Y1 - h - 8 * S), f"{ok / tot:.0%}", font=font(20, True), fill=INK, anchor="mb")
            d.text((x + bw / 2, Y1 - h - 34 * S), f"{ok}/{tot}", font=font(14), fill=INK2, anchor="mb")
        for li, line in enumerate(name.split("\n")):
            d.text((cx, Y1 + (18 + 22 * li) * S), line, font=font(16), fill=INK, anchor="mt")
    d.line((X0, Y1, X1, Y1), fill=INK2, width=2 * S)
    if note:
        d.text((40 * S, (H - 34) * S), note, font=font(13), fill=INK2)
    img = img.resize((W, H), Image.LANCZOS)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path)
    print("저장:", path)


bar_chart(os.path.join(OUT, "ba_lying_support.png"), "쓰러진 과일 꿰기 성공률: 지원 전 / 후",
          "규칙 기반 전문가, 시뮬레이션, 정답 위치·방향 사용 (같은 과일 10종, 방향 무작위)",
          [("쓰러진 과일", (3, 20), (53, 60))], "전: 쓰러진 과일 미지원 (서 있는 과일용 동작만)", "후: 손목을 90° 굴려 구멍을 세우는 동작 추가",
          note="전 = 이전 환경 20판 중 3판 성공 (TS-SIM-08). 후 = 2026-11-11, 60판 중 53판. 서 있는 과일은 58/60 (97%).")
bar_chart(os.path.join(OUT, "ba_contact_setting.png"), "손가락-과일 접촉을 단단하게 한 효과 (쓰러진 과일)",
          "규칙 기반 전문가, 시뮬레이션, 같은 48판 (납작한 과일은 그중 레몬·과자·별과일·키위·주황·파인애플)",
          [("쓰러진 과일 전체", (29, 48), (43, 48)), ("그중 납작한 과일", (9, 28), (23, 28))],
          "전: 접촉 시간상수 0.02 (물렁함, 5mm 넘게 파고듦)", "후: 접촉 시간상수 0.005 (단단함)",
          note="물렁한 접촉에서는 손목을 굴릴 때 과일이 손가락 끝으로 밀려 빠졌다. 시뮬레이션 안정화용 값이며 실물 값이 아니다.")
bar_chart(os.path.join(OUT, "ba_noise_and_card_reader.png"), "인식 오차 노이즈 학습 / 카드 인식 기준 완화 효과",
          "시뮬레이션, 반쪽 카드 (꼬치 한 줄) 기준",
          [("BC로 반쪽 카드 40장 꿰기\n(인식 오차 조건)", (34, 40), (35, 40)), ("카드 인식 (가짜 영상 160장)", (127, 160), (140, 160))],
          "전: 노이즈 없이 학습 / 이전 인식 기준", "후: 노이즈로 학습 / 완화한 인식 기준",
          note="두 항목 모두 표본이 작아 차이가 작다. 카드 인식은 틀리게 확신한 경우가 전 1건, 후 0건이다.")


bar_chart(os.path.join(OUT, "ba_multiview.png"), "쓰러진 과일 방향 10° 이내 비율: 위에서만 / 옆 3방향 확인 후",
          "가상 카메라, 과일당 24개 (옆 위쪽 3방향으로 방향 후보를 가려냄)",
          [("키위", (11, 24), (14, 24)), ("레몬", (6, 24), (12, 24)), ("별과일", (8, 24), (9, 24)), ("빨간 딸기", (13, 24), (22, 24))],
          "전: 위에서 본 영상만", "후: 옆 위쪽 3방향 확인 추가",
          note="키위·딸기는 방향 후보를 잘 가렸고, 별과일(5각 대칭)은 거의 그대로다. 가상 카메라가 과일을 정확히 가운데로 보는 쉬운 조건이다.")


bar_chart(os.path.join(OUT, "ba_improvement_cases.png"), "개선 사례별 성공률: 수정 전 / 후",
          "시뮬레이션, 규칙 기반 전문가(카드 인식만 합성 영상), 각 사례는 같은 조건에서 전과 후를 비교",
          [("그리퍼 회전\n명령 누적 수정", (17, 100), (95, 100)), ("납작한 과일\n두께 보강", (31, 40), (39, 40)),
           ("쓰러진 과일\n지원 추가", (3, 20), (59, 60)), ("접촉을 단단하게\n(납작·쓰러짐)", (9, 28), (23, 28)),
           ("성공 판정 수정\n(뒤집힌 과일)", (31, 72), (72, 72)), ("카드 인식\n기준 완화", (127, 160), (140, 160)),
           ("판정 수정 후\n재학습한 BC\n(카드 40장)", (9, 40), (32, 40))],
          "전", "후",
          note="전/후는 사례마다 같은 시험. 쓰러진 과일 지원은 이전 환경 20판(3판 성공)과 2026-11-11 60판 비교. 판정 수정은 쓰러진 파인애플·주황·키위 72판. 마지막은 인식 오차 포함 BC.",
          W=1400, H=640)


def summary_table(path, W=1280):
    """포트폴리오용 한 장짜리 성공률 표. 수치는 모두 시뮬레이션에서 직접 잰 값이다."""
    rows = [
        ("sec", "① 로봇 동작 — 과일 하나 꿰기", "규칙 기반 전문가, 정답 위치·방향, 무작위 배치·방향"),
        ("row", "서 있는 과일", "60판", "58/60", 58 / 60),
        ("row", "쓰러진 과일 (손목 90° 굴려 구멍 세우기)", "60판", "59/60", 59 / 60),
        ("row", "서 있는 것 + 쓰러진 것 반반", "120판", "120/120", 1.0),
        ("sec", "② 카메라 인식", "가상 카메라·합성 영상 (실제 카메라 아님)"),
        ("row", "카드 인식 (반쪽 카드 40장, 틀리게 확신 0건)", "영상 160장", "140/160", 140 / 160),
        ("row", "과일 종류 인식", "과일 300개", "300/300", 1.0),
        ("row", "서 있음 / 쓰러짐 자세 구분", "과일 300개", "298/300", 298 / 300),
        ("row", "쓰러진 과일 방향 10° 이내 (위에서 + 옆 3방향 확인)", "과일 240개", "약 84%", 0.84),
        ("kv", "위치 오차 평균 1.5mm", "서 있는 과일 방향 오차 중앙값 0.2°"),
        ("sec", "③ 통합 — 모방학습(BC) 정책, 인식 오차 노이즈 포함", "강화학습(PPO) 미세조정 전의 결과 (PPO는 사용자가 이어서 진행)"),
        ("row", "서 있는 과일 하나 꿰기", "60판", "59/60", 59 / 60),
        ("row", "쓰러진 과일 하나 꿰기", "60판", "53/60", 53 / 60),
        ("row", "반쪽 카드 40장 (5개 연속, 서 있는+쓰러진 섞임)", "카드 40장", "32/40", 32 / 40),
        ("row", "(참고) 성공 판정 수정·재학습 전 같은 시험", "카드 40장", "9/40", 9 / 40),
    ]
    H = 250 + sum(70 if r[0] == "sec" else 62 for r in rows) + 150
    img = Image.new("RGB", (W * S, H * S), SURFACE)
    d = ImageDraw.Draw(img)
    X0, X1 = 48 * S, (W - 48) * S
    d.text((X0, 36 * S), "FR5 과일 꼬치 꿰기 — 시뮬레이션 성공률 요약", font=font(34, True), fill=INK)
    d.text((X0, 90 * S), "카드를 인식하고, 과일 종류·구멍 위치를 확인한 뒤, 매니퓰레이터가 서 있거나 쓰러진 과일을 집어 꼬챙이에 꿰기", font=font(18), fill=INK2)
    d.rounded_rectangle((X0, 134 * S, X1, 176 * S), radius=8 * S, fill=(255, 244, 232))
    d.text((X0 + 18 * S, 143 * S), "모든 수치는 MuJoCo 시뮬레이션 결과입니다. 실물 로봇·실제 카메라로는 시험하지 못했습니다.", font=font(17, True), fill=(150, 62, 18))
    cx = (X0 + 40 * S, X0 + 700 * S, X0 + 860 * S, X0 + 1010 * S)          # 열 위치: 항목 / 조건 / 결과 / 막대
    y = 206 * S
    for i, t in enumerate(("항목", "시험 규모", "결과", "성공률")):
        d.text((cx[i], y), t, font=font(15, True), fill=INK2)
    y += 34 * S
    d.line((X0, y, X1, y), fill=INK2, width=2 * S)
    y += 8 * S
    bar_w = X1 - cx[3] - 80 * S
    for r in rows:
        if r[0] == "sec":
            y += 14 * S
            d.text((X0, y), r[1], font=font(21, True), fill=INK)
            d.text((X0, y + 30 * S), r[2], font=font(14), fill=INK2)
            y += 62 * S
            continue
        if r[0] == "kv":
            d.text((cx[0], y + 14 * S), r[1] + "   ·   " + r[2], font=font(17), fill=INK)
            y += 62 * S
            d.line((X0, y - 4 * S, X1, y - 4 * S), fill=GRID, width=S)
            continue
        _, name, scale, res, rate = r
        d.text((cx[0], y + 14 * S), name, font=font(18), fill=INK)
        d.text((cx[1], y + 16 * S), scale, font=font(16), fill=INK2)
        d.text((cx[2], y + 12 * S), res, font=font(20, True), fill=INK)
        d.rounded_rectangle((cx[3], y + 18 * S, cx[3] + bar_w, y + 38 * S), radius=5 * S, fill=GRID)
        d.rounded_rectangle((cx[3], y + 18 * S, cx[3] + max(bar_w * rate, 10 * S), y + 38 * S), radius=5 * S, fill=AFTER)
        d.text((cx[3] + bar_w + 14 * S, y + 28 * S), f"{rate:.0%}", font=font(18, True), fill=INK, anchor="lm")
        y += 62 * S
        d.line((X0, y - 4 * S, X1, y - 4 * S), fill=GRID, width=S)
    y += 20 * S
    notes = ["· ①은 정답 위치·방향을 준 조건입니다. 인식값을 주면 낮아집니다 (이전 환경에서 정답 20/20 → 인식값 17/20).",
             "· ③은 모방학습만 한 정책입니다. 카드 한 장은 5개를 연속으로 성공해야 해서 과일당 성공률이 낮아지면 카드 성공률이 크게 낮아집니다.",
             "· 별과일·레몬은 쓰러진 자세에서 그림이 대칭이라 방향 확인이 약합니다 (옆 3방향 확인 후에도 별과일 38%)."]
    for n in notes:
        d.text((X0, y), n, font=font(15), fill=INK2)
        y += 28 * S
    img = img.crop((0, 0, W * S, y + 24 * S)).resize((W, (y + 24 * S) // S), Image.LANCZOS)
    img.save(path)
    print("저장:", path)


summary_table(os.path.join(OUT, "portfolio_success_table.png"))


def _wrap(d, text, f, width):
    """픽셀 너비에 맞춰 줄바꿈 (한글은 글자 단위, 영문은 단어 경계 우선)."""
    lines, cur = [], ""
    for ch in text:
        if ch == "\n":
            lines.append(cur); cur = ""; continue
        if d.textlength(cur + ch, font=f) > width and cur:
            if ch != " " and " " in cur and not cur.endswith(" ") and ord(ch) < 128:
                head, _, tail = cur.rpartition(" ")
                lines.append(head); cur = tail + ch
            else:
                lines.append(cur); cur = ch.lstrip()
        else:
            cur += ch
    lines.append(cur)
    return lines


def table_image(path, title, subtitle, headers, widths, rows, W=1420, note=None, hl_col=None):
    """일반 표 이미지. rows = [[셀 문자열, ...], ...], 셀은 줄바꿈 자동. hl_col 열은 굵게."""
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    fb, fn = font(16, True), font(16)
    pad = 14 * S
    xs = [48 * S]
    for w in widths:
        xs.append(xs[-1] + w * S)
    heights = []
    for r in rows:
        hh = max(len(_wrap(probe, c, fb if i == hl_col else fn, (widths[i] - 24) * S)) for i, c in enumerate(r))
        heights.append(hh * 24 * S + 2 * pad)
    H = 190 + sum(h // S for h in heights) + 90
    img = Image.new("RGB", (W * S, H * S), SURFACE)
    d = ImageDraw.Draw(img)
    d.text((48 * S, 34 * S), title, font=font(30, True), fill=INK)
    d.text((48 * S, 82 * S), subtitle, font=font(17), fill=INK2)
    y = 128 * S
    d.rounded_rectangle((48 * S, y, xs[-1], y + 40 * S), radius=6 * S, fill=(236, 235, 230))
    for i, h in enumerate(headers):
        d.text((xs[i] + 12 * S, y + 9 * S), h, font=font(15, True), fill=INK2)
    y += 46 * S
    for r, hh in zip(rows, heights):
        for i, c in enumerate(r):
            f = fb if i == hl_col else fn
            for li, line in enumerate(_wrap(d, c, f, (widths[i] - 24) * S)):
                d.text((xs[i] + 12 * S, y + pad + li * 24 * S), line, font=f, fill=(INK if i != hl_col else AFTER))
        y += hh
        d.line((48 * S, y, xs[-1], y), fill=GRID, width=S)
    if note:
        d.text((48 * S, y + 22 * S), note, font=font(14), fill=INK2)
        y += 30 * S
    img = img.crop((0, 0, W * S, y + 36 * S)).resize((W, (y + 36 * S) // S), Image.LANCZOS)
    img.save(path)
    print("저장:", path)


table_image(os.path.join(OUT, "portfolio_problem_table.png"), "문제 해결 사례 요약",
            "시뮬레이션 안에서 원인을 찾아 고친 사례. 전/후는 같은 시험으로 쟀다 (규칙 기반 전문가 또는 학습 지표)",
            ["문제", "원인 (측정으로 확인)", "수정", "전 → 후"],
            [320, 390, 330, 270],
            [["PPO 미세조정이 정책을 깎고 크리틱이 학습 안 됨", "성공 보너스 약 3,500 대 일반 보상 약 12라서 가치 목표가 너무 큼. 탐색 노이즈 4.4mm가 허용 오차 4mm보다 큼", "보상 0.01배, 탐색 노이즈 0.22 → 0.05, 학습률 1e-4 → 3e-5", "크리틱 설명력 0 → 0.996, 에피소드 길이 86 → 38스텝"],
             ["그리퍼 회전 추가 후 전문가 17/100", "회전 명령을 매 스텝 누적해서 실제 각도보다 앞서 나감 (적분 포화)", "현재 실제 각도에서 출발해 변화량만 더함", "17/100 → 95/100"],
             ["납작한 과일(과자)이 집어 올릴 때 빠짐", "구멍 옆 벽이 1.5mm뿐이라 접촉이 불안정", "두께 7mm → 9.5mm", "31/40 → 39/40"],
             ["쓰러진 과일을 꽂지 못함", "환경이 과일을 늘 세워 놓았고 구멍 방향 입력과 세우는 동작이 없었음", "폭 방향으로 쥐어 들어 올린 뒤 손목을 90° 굴려 구멍을 세움", "3/20 → 59/60"],
             ["손목을 굴릴 때 납작한 과일이 빠짐", "손가락-과일 접촉이 5mm 넘게 파고들 만큼 물렁함 (마찰·악력 변경은 효과 없음)", "접촉 시간상수 0.02 → 0.005", "9/28 → 23/28"],
             ["쓰러진 과일(파인애플·주황·키위)이 약해 보임", "뒤집혀 앉은 과일의 구멍 높이를 잘못 계산해 성공을 실패로 판정. 오차(17·10·22mm)가 구멍 편차와 정확히 일치", "뒤집힘을 반영해 안착 높이 계산", "31/72 → 72/72"],
             ["쓰러진 과일의 구멍 방향을 위에서 못 구함 (별과일·레몬·키위)", "그림이 회전 대칭이고 구멍 입구는 옆면이라 위에서 안 보임", "옆 위쪽 3방향으로 보고 방향 후보를 가림", "키위 46 → 58%, 딸기 54 → 92%, 별과일 33 → 38% (한계)"]],
            note="모든 수치는 시뮬레이션이며 실물로는 시험하지 못했다. 쓰러진 과일 사례의 '전'은 이전 환경 20판, '후'는 2026-11-11 60판.", hl_col=3)

table_image(os.path.join(OUT, "portfolio_fruit_table.png"), "과일 모형 10종: 실물 크기표 대 만든 모형",
            "크기표(가로×높이)에 맞춰 사진에서 오려 3D 모형으로 만들었다. 두께는 크기표에 없어 추정값이다",
            ["과일", "목표 (mm)", "만든 크기 (mm)", "반두께 (mm, 추정)", "모양"],
            [210, 220, 260, 260, 320],
            [["분홍 딸기", "34 × 32", "33.6 × 32.4", "15.0", "구슬형"], ["빨간 딸기", "33 × 32", "33.3 × 31.7", "15.5", "구슬형"],
             ["블루베리", "32 × 27", "32.6 × 26.5", "15.0", "구슬형"], ["포도", "34 × 33", "32.9 × 34.2", "15.0", "구슬형"],
             ["과자", "30 × 30", "29.8 × 30.2", "9.5", "정사각 판"], ["레몬", "32 × 32", "32.0 × 32.0", "10.0", "원판 (3갈래 무늬)"],
             ["주황", "36 × 22", "35.7 × 22.2", "9.0", "반원 판"], ["파인애플", "34 × 25", "34.3 × 24.8", "9.0", "사다리꼴 판"],
             ["키위", "33 × 30", "34.0 × 29.2", "9.0", "삼각형 판"], ["별과일", "35 × 35", "35.5 × 34.5", "9.0", "별 모양 판 (5각)"]],
            note="구멍은 11mm 사각, 막대는 지름 8mm (손잡이 위 20cm). 두께와 구멍 위치는 실측이 필요하다.")


def pipeline_image(path, W=1500, H=700):
    """작업 흐름 그림: 카드 인식 → 과일 인식 → 구멍 위치 → 집기·꿰기(서 있음/쓰러짐) → 5개 반복. 각 단계 아래에 측정한 수치."""
    img = Image.new("RGB", (W * S, H * S), SURFACE)
    d = ImageDraw.Draw(img)
    d.text((48 * S, 30 * S), "작업 흐름과 단계별 시뮬레이션 성능", font=font(30, True), fill=INK)
    d.text((48 * S, 78 * S), "카드 한 장(꼬치 한 줄, 과일 5개)을 인식해서 과일을 순서대로 꼬챙이에 꿴다. 수치는 모두 시뮬레이션 측정값이다", font=font(17), fill=INK2)

    def box(x, y, w, h, title, sub, col=AFTER, fill=(236, 243, 252)):
        d.rounded_rectangle((x * S, y * S, (x + w) * S, (y + h) * S), radius=12 * S, fill=fill, outline=col, width=2 * S)
        d.text(((x + w / 2) * S, (y + 22) * S), title, font=font(20, True), fill=INK, anchor="mt")
        for i, line in enumerate(sub.split("\n")):
            d.text(((x + w / 2) * S, (y + 58 + i * 24) * S), line, font=font(15), fill=INK2, anchor="mt")

    def arrow(x0, y0, x1, y1):
        d.line((x0 * S, y0 * S, x1 * S, y1 * S), fill=INK2, width=3 * S)
        import math
        a = math.atan2(y1 - y0, x1 - x0)
        for da in (2.6, -2.6):
            d.line((x1 * S, y1 * S, (x1 + 12 * math.cos(a + da)) * S, (y1 + 12 * math.sin(a + da)) * S), fill=INK2, width=3 * S)

    box(48, 150, 250, 130, "① 카드 인식", "반쪽 카드 40장 (SIFT)\n합성 영상 140/160 (88%)\n틀리게 확신 0건")
    box(358, 150, 290, 130, "② 과일 인식", "종류 300/300, 위치 1.5mm\n서 있음/쓰러짐 298/300\n방향 10° 이내 약 84%(쓰러짐)")
    box(708, 150, 260, 130, "③ 구멍 위치 계산", "과일 3D 모양 정보로 계산\n쓰러진 과일은 방향 후보를\n옆 3방향 확인으로 가림")
    arrow(298, 215, 358, 215); arrow(648, 215, 708, 215)
    box(1060, 130, 392, 120, "④-a 서 있는 과일", "도구를 아래로 집기 → 막대 위로 운반\n→ 꿰어 놓기   전문가 58/60 (97%)", col=(80, 140, 90), fill=(237, 246, 238))
    box(1060, 290, 392, 120, "④-b 쓰러진 과일", "폭 방향으로 집기 → 손목 90° 굴려 구멍 세우기\n→ 꿰어 놓기   전문가 59/60 (98%)", col=(235, 104, 52), fill=(253, 240, 232))
    arrow(968, 215, 1060, 190); arrow(968, 215, 1060, 350)
    box(48, 470, 1404, 130, "⑤ 한 줄 5개를 순서대로 반복해서 꽂기", "서 있는 것과 쓰러진 것이 섞인 한 판: 전문가 120/120 (정답 위치) · 모방학습 정책, 인식 오차 포함 카드 40장 중 32장 (80%)\n(PPO 미세조정 전 — 성공 판정 수정·재학습 전에는 9장)", col=INK2, fill=(244, 243, 239))
    arrow(1256, 410, 1256, 470)
    d.text((48 * S, 636 * S), "실물 로봇·실제 카메라로는 시험하지 못했다. 별과일·레몬은 쓰러진 자세에서 방향 인식이 약하다 (옆 3방향 확인 후에도 별과일 38%).", font=font(14), fill=INK2)
    img = img.resize((W, H), Image.LANCZOS)
    img.save(path)
    print("저장:", path)


pipeline_image(os.path.join(OUT, "portfolio_pipeline.png"))
