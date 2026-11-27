"""저장된 로봇 자세(taught_poses.csv)에서 TCP 위치·자세를 읽는다. 파일은 C++ pose_tool 이 쓴다 (FR5_POSE_FILE)."""
import csv
from pathlib import Path
from typing import List, Tuple

Xyz = List[float]   # [mm]
Rpy = List[float]   # [deg]


class TaughtPoses:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def tcp(self, name: str) -> Tuple[Xyz, Rpy]:
        """저장된 자세 name 의 (x, y, z), (rx, ry, rz). 없으면 KeyError."""
        with open(self.path) as f:
            for row in csv.DictReader(f):
                if row["name"] == name:
                    return [float(row[c]) for c in ("x", "y", "z")], [float(row[c]) for c in ("rx", "ry", "rz")]
        raise KeyError(f"저장된 자세가 없습니다: {name}")

    def joints(self, name: str) -> List[float]:
        """저장된 자세 name 의 관절 각도 j1~j6 [deg]. 없으면 KeyError."""
        with open(self.path) as f:
            for row in csv.DictReader(f):
                if row["name"] == name:
                    return [float(row[f"j{i}"]) for i in range(1, 7)]
        raise KeyError(f"저장된 자세가 없습니다: {name}")

    def names(self) -> List[str]:
        with open(self.path) as f:
            return [row["name"] for row in csv.DictReader(f)]
