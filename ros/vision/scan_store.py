"""스캔 한 장(컬러 PNG + 깊이 NPY)과 거기서 나온 결과 파일을 results 폴더에 저장·읽는다.

파일 이름 규칙(<태그>_color.png, <태그>_depth.npy, <태그>_<종류>.json|png)을 여기 한 곳에만 둔다.
"""
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np


@dataclass
class Scan:
    tag: str
    color: np.ndarray                   # BGR
    depth: Optional[np.ndarray] = None  # uint16 mm, 컬러에 정렬


class ScanStore:
    def __init__(self, results_dir: Path) -> None:
        self.dir = Path(results_dir)

    def path(self, tag: str, suffix: str) -> Path:
        return self.dir / f"{tag}_{suffix}"

    def save(self, tag: str, color: np.ndarray, depth: np.ndarray) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(self.path(tag, "color.png")), color)
        np.save(self.path(tag, "depth.npy"), depth)

    def load(self, tag: str, require_depth: bool = True) -> Scan:
        color_path = self.path(tag, "color.png")
        color = cv2.imread(str(color_path))
        if color is None:
            raise FileNotFoundError(f"사진이 없습니다: {color_path}")
        depth_path = self.path(tag, "depth.npy")
        if depth_path.exists():
            depth = np.load(depth_path)
        elif require_depth:
            raise FileNotFoundError(f"깊이 파일이 없습니다: {depth_path}")
        else:
            depth = None
        return Scan(tag, color, depth)

    def write_json(self, tag: str, suffix: str, data: Any) -> Path:
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self.path(tag, suffix)
        path.write_text(json.dumps(data, indent=1))
        return path

    def write_image(self, tag: str, suffix: str, image: np.ndarray) -> Path:
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self.path(tag, suffix)
        cv2.imwrite(str(path), image)
        return path
