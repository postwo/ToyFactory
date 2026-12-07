"""조명(시간대)에 따라 달라지는 보정값을 한곳에 둔다. 아래 DEFAULT 한 줄을 바꾸면 다음 실행부터 적용된다.

  "morning"  아침·낮 (자연광, 창 쪽 역광). 2026-12-04 아침에 쓴 값
  "night"    밤 (실내등만). 2026-12-04 아침 수정 전의 값
한 번만 다르게 돌릴 때는 환경 변수 FR5_LIGHT_PROFILE=night 처럼 준다.
"""
import os

DEFAULT = "night"

PROFILES = {
    "morning": {
        # 키트박스 칸별 놓기 보정 (dx, dy) [mm]. 11-28~12-03 오전에 맞춘 값. 근거는 kitting/run_kitting.py 의 주석
        "place_offsets": {1: (-14.0, -12.5), 2: (-10.0, -12.5), 3: (-10.0, -12.5), 4: (-16.0, -15.5), 5: (-19.0, -12.6)},
        "place_shift": (3.0, 2.0),      # 12-04 아침 사용자 요청: 모든 칸에 +x 3 mm, +y 2 mm 더함
        # 칸별 추가 보정. 12-04 낮 사용자 요청: 1번 칸 +x 2 mm. 12-05 저녁 사용자 요청: 4번 칸 +x 0.3 cm(3 mm)
        "slot_shift": {1: (2.0, 0.0), 4: (3.0, 0.0)},
        "white_face_min": 145,          # 흰 과일(용과) 구멍 둘레의 밝기 하한. 아침 역광에서 면이 157 이었다
        # 꼬챙이: 사진 맞춤 뒤 꽂기 직전에 과일별로 더하는 (x, y) [mm].
        # 파인애플: 12-04 09:03 재시험에서 168 에서 막대가 (+4, -2) px 밀려 x +0.5, y +0.5 로 고쳐 꽂혔다 (성공 1회 기준)
        "insert_shift": {"pineapple": (0.5, 0.5)},
    },
    "night": {
        "place_offsets": {1: (-1.0, -12.5), 2: (-1.1, -12.5), 3: (-1.1, -12.5), 4: (-1.1, -15.5), 5: (-1.1, -12.6)},
        "place_shift": (0.0, 0.0),
        "slot_shift": {4: (-4.0, 5.0), 5: (-4.0, 5.0)},     # 12-06 사용자 요청: 4·5번 칸 -x 0.4 cm, +y 0.5 cm
        "white_face_min": 160,
        "insert_shift": {},
    },
}


def name() -> str:
    chosen = os.environ.get("FR5_LIGHT_PROFILE") or DEFAULT
    if chosen not in PROFILES:
        raise ValueError(f"FR5_LIGHT_PROFILE='{chosen}' 는 없습니다. {', '.join(PROFILES)} 중에서 고르세요")
    return chosen


def get(key: str):
    return PROFILES[name()][key]
