#!/usr/bin/env python3
"""스캔 자세에서 찍은 사진의 과일을 로봇 좌표(작업 좌표계 0, mm)로 바꿔 출력한다. 계산은 FruitLocator.

사진은 capture_scan.py <이름> 으로 찍는다. 이때 팔이 같은 이름의 저장된 자세(taught_poses.csv)에
있어야 한다. 보정값은 handeye.json (카메라를 손목에서 건드리면 다시 구해야 함).

  PYTHONNOUSERSITE=1 python3 locate_fruits.py scan_top [scan_bottom ...]
결과: results/<이름>_positions.json 에 과일별 x, y, z
"""
import sys

from fruit_locator import FruitLocator
from settings import VisionSettings

ORDER = ("orange", "lime", "white", "blue", "red")


def main() -> None:
    locator = FruitLocator(VisionSettings.from_env())
    for name in sys.argv[1:] or ["scan_top"]:
        try:
            found = locator.locate(name)
        except (KeyError, FileNotFoundError) as e:
            raise SystemExit(str(e.args[0]))
        print(f"== {name}")
        for fruit in ORDER:
            if fruit in found:
                p = found[fruit]
                print(f"{fruit:7s} x {p[0]:8.1f}  y {p[1]:8.1f}  z {p[2]:7.1f}")
        locator.store.write_json(name, "positions.json", {k: v.tolist() for k, v in found.items()})


if __name__ == "__main__":
    main()
