"""카메라 도구 설정. 토픽 이름, 출력 경로, 측정 값을 환경 변수에서 읽는다.

CONVENTIONS.md 5.2절에 따라 장비마다 다른 값(토픽, 경로)은 소스에 박지 않고 환경 변수로 뺀다.
환경 변수를 지정하지 않으면 아래 기본값을 쓴다. 목록은 `.env.example` 에도 있다.

  FR5_COLOR_TOPIC          컬러 영상 토픽
  FR5_DEPTH_TOPIC          컬러에 정렬된 깊이 영상 토픽
  FR5_VISION_RESULTS_DIR   측정 CSV와 사진을 저장하는 폴더
  FR5_ROI_SIZE             거리·노이즈를 재는 정사각형 ROI 한 변 [px]
  FR5_MEASURE_FRAMES       한 번 측정에 모으는 프레임 수
  FR5_GRAB_TIMEOUT_S       프레임을 기다리는 최대 시간 [초]
  FR5_DEPTH_VIEW_DIVISOR   깊이(mm)를 색으로 보여 줄 때 나누는 값 (클수록 먼 거리까지 색이 구분됨)
"""
import os
from dataclasses import dataclass
from pathlib import Path

_HERE = Path(__file__).resolve().parent


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError as e:
        raise ValueError(f"환경 변수 {name} 는 정수여야 합니다: '{raw}'") from e


@dataclass(frozen=True)
class VisionSettings:
    color_topic: str = "/camera/camera/color/image_raw"
    depth_topic: str = "/camera/camera/aligned_depth_to_color/image_raw"
    results_dir: Path = _HERE / "results"
    roi_size: int = 160
    measure_frames: int = 60
    grab_timeout_s: int = 20
    depth_view_divisor: int = 4

    @classmethod
    def from_env(cls) -> "VisionSettings":
        d = cls()
        return cls(
            color_topic=os.environ.get("FR5_COLOR_TOPIC") or d.color_topic,
            depth_topic=os.environ.get("FR5_DEPTH_TOPIC") or d.depth_topic,
            results_dir=Path(os.environ.get("FR5_VISION_RESULTS_DIR") or d.results_dir),
            roi_size=_env_int("FR5_ROI_SIZE", d.roi_size),
            measure_frames=_env_int("FR5_MEASURE_FRAMES", d.measure_frames),
            grab_timeout_s=_env_int("FR5_GRAB_TIMEOUT_S", d.grab_timeout_s),
            depth_view_divisor=_env_int("FR5_DEPTH_VIEW_DIVISOR", d.depth_view_divisor),
        )

    @property
    def noise_csv(self) -> Path:
        return self.results_dir / "depth_noise.csv"
