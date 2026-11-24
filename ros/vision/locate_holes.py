#!/usr/bin/env python3
"""구멍이 위를 향한 과일의 구멍 중심을 로봇 좌표(작업 좌표계 0, mm)로 바꾸고, 과일 중심 대비 어긋남을 구한다. 계산은 FruitLocator.

과일을 중심(x, y)에서 집으면 그리퍼 끝(TCP)이 과일 중심에 온다. 구멍 중심이 거기서 얼마나 떨어져 있는지
(dx, dy)를 알면, 구멍을 꼬치 축에 맞추려고 TCP 를 얼마나 옮겨야 하는지 알 수 있다.
그리퍼 방향(rz)이 고정이라 작업 좌표계 x, y 로 나타낸 어긋남이 곧 TCP 기준 어긋남이다.

구멍 안은 깊이가 안 나오거나 구멍 바닥(더 깊은 값)이라, 구멍 둘레 고리의 깊이로 윗면 높이를 잡는다.
고리가 과일 밖(바닥)에 걸치면 바닥은 더 멀어서, 가까운 쪽 25 % 값을 쓴다.

사용 (팔이 name 자세에서 찍은 사진, 사진 파일 이름이 다르면 tag 를 준다):
  PYTHONNOUSERSITE=1 python3 locate_holes.py scan_top [tag]
결과: 터미널과 results/<tag>_holes.json. 빨강은 구멍을 못 찾으므로 제외한다.
"""
import sys

from fruit_locator import FruitLocator
from settings import VisionSettings

ORDER = ("orange", "lime", "white", "blue")


def describe(fruit: str, e: dict) -> str:
    if not e["hole_up"]:
        return f"{fruit:7s} 구멍이 위에서 안 보임 (옆을 향하거나 눕혀짐)"
    if "error" in e:
        return f"{fruit:7s} {e['error']}"
    h, f, o = e["hole_center"], e["fruit_center"], e["offset_xy_mm"]
    warn = f"  [경고] {e['warning']}" if "warning" in e else ""
    return (f"{fruit:7s} 구멍 x {h[0]:8.1f} y {h[1]:8.1f} z {h[2]:7.1f} | 과일 중심 x {f[0]:8.1f} y {f[1]:8.1f}"
            f" | 어긋남 dx {o[0]:6.1f} dy {o[1]:6.1f} mm | 구멍/과일 넓이 {e['hole_ratio']:.2f}{warn}")


def main() -> None:
    pose = sys.argv[1] if len(sys.argv) > 1 else "scan_top"
    tag = sys.argv[2] if len(sys.argv) > 2 else pose
    locator = FruitLocator(VisionSettings.from_env())
    try:
        found = locator.locate_holes(pose, tag)
    except (KeyError, FileNotFoundError) as e:
        raise SystemExit(str(e.args[0]))
    print(f"== {tag} (자세 {pose})")
    for fruit in ORDER:
        print(describe(fruit, found[fruit]) if fruit in found else f"{fruit:7s} 못 찾음")
    locator.store.write_json(tag, "holes.json", found)


if __name__ == "__main__":
    main()
