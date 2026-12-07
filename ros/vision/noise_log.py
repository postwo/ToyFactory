"""깊이 노이즈 측정 결과를 CSV에 이어 붙이는 기록기."""
import csv
from pathlib import Path

from depth_analysis import NoiseResult

HEADER = ["label", "dist_mm", "valid", "temporal_mm", "spatial_mm", "roi", "frames"]


class NoiseLog:
    def __init__(self, path: Path):
        self.path = Path(path)

    def append(self, label: str, result: NoiseResult, roi_size: int, frames: int) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        is_new = not self.path.exists()
        with open(self.path, "a", newline="") as f:
            writer = csv.writer(f)
            if is_new:
                writer.writerow(HEADER)
            writer.writerow([label, f"{result.dist_mm:.1f}", f"{result.valid:.3f}",
                             f"{result.temporal_mm:.3f}", f"{result.spatial_mm:.3f}", roi_size, frames])
