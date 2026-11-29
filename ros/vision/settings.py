"""카메라 도구 설정. 토픽 이름, 출력 경로, 측정 값을 환경 변수에서 읽는다.

CONVENTIONS.md 5.2절에 따라 장비마다 다른 값(토픽, 경로)은 소스에 박지 않고 환경 변수로 뺀다.
환경 변수를 지정하지 않으면 아래 기본값을 쓴다. 목록은 `.env.example` 에도 있다.

  FR5_COLOR_TOPIC          컬러 영상 토픽
  FR5_DEPTH_TOPIC          컬러에 정렬된 깊이 영상 토픽
  FR5_COMPRESSED           1 이면 압축 토픽(<토픽>/compressed, /compressedDepth)으로 받는다. 카메라가 다른 PC 에 있을 때 쓴다
  FR5_VISION_RESULTS_DIR   측정 CSV와 사진을 저장하는 폴더
  FR5_COLOR_WIDTH/HEIGHT   컬러 영상 기대 해상도 (기본 1920x1080, 사진 수집 때 다르면 저장 거부)
  FR5_ROI_SIZE             거리·노이즈를 재는 정사각형 ROI 한 변 [px]
  FR5_MEASURE_FRAMES       한 번 측정에 모으는 프레임 수
  FR5_GRAB_TIMEOUT_S       프레임을 기다리는 최대 시간 [초]
  FR5_DEPTH_VIEW_DIVISOR   깊이(mm)를 색으로 보여 줄 때 나누는 값 (클수록 먼 거리까지 색이 구분됨)
  FR5_CAMERA_INFO_TOPIC    컬러 camera_info 토픽 (내부값 읽기)
  FR5_POSE_FILE            저장한 자세 CSV (C++ 도구와 같은 변수)
  GLR_HANDEYE              손-눈 보정 파일 (카메라 서버와 같은 변수)
  FR5_FLOOR_Z              바닥 높이 [mm] (C++ 도구와 같은 변수. 과일 위치 거름망의 기준)
  FR5_MAX_FRUIT_TOP        바닥에서 이만큼보다 높은 곳의 덩어리는 과일이 아니라고 본다 [mm]
  FR5_YOLO_DIR             YOLO 사진·라벨 폴더
  GLR_YOLO_MODEL           YOLO 가중치 파일 (카메라 서버와 같은 변수)
  FR5_YOLO_CONF            YOLO 신뢰도 기준
  FR5_LOCATE_DEPTH_FRAMES  locate_yolo --once 가 중앙값에 쓰는 깊이 장수
  FR5_LOCATE_LIVE_FRAMES   locate_yolo 실시간 화면이 쓰는 깊이 장수
  FR5_BOX_ROI              키트박스 영역 'x,y;x,y;...' (화면 폭·높이 비율). 밖의 검출은 버린다
  FR5_BOX_ROI_POSE         이 영역을 잰 보는 자세 이름. 다른 자세에서는 거르지 않는다
  FR5_CARD_NEED            card_to_skewer: 같은 카드가 이만큼 확정되면 결과로 쓴다
  FR5_CARD_TIMEOUT_S       card_to_skewer: 이 안에 못 정하면 실패 [초]
  FR5_SKEWER_RECIPES       과일별 꼬치 자세 YAML (C++ skewer_tool 과 같은 변수)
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


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except ValueError as e:
        raise ValueError(f"환경 변수 {name} 는 숫자여야 합니다: '{raw}'") from e


@dataclass(frozen=True)
class VisionSettings:
    color_topic: str = "/camera/camera/color/image_raw"
    depth_topic: str = "/camera/camera/aligned_depth_to_color/image_raw"
    compressed: bool = False
    results_dir: Path = _HERE / "results"
    color_width: int = 1920
    color_height: int = 1080
    roi_size: int = 160
    measure_frames: int = 60
    grab_timeout_s: int = 20
    depth_view_divisor: int = 4
    camera_info_topic: str = "/camera/camera/color/camera_info"
    pose_file: Path = _HERE.parent / "manipulator" / "taught_poses.csv"
    handeye_path: Path = _HERE / "handeye.json"
    floor_z: float = -60.0          # 손가락 끝을 바닥에 대 보고 잰 값
    max_fruit_top: float = 70.0
    yolo_dir: Path = _HERE / "yolo_dataset"
    yolo_weights: Path = _HERE / "runs" / "fruit10_v2" / "weights" / "best.pt"
    yolo_conf: float = 0.4
    locate_depth_frames: int = 15
    locate_live_frames: int = 5
    # 11-29 scan_limo 화면에서 잰 값. LIMO 정차 위치나 scan_limo 를 바꾸면 다시 잰다
    box_roi: str = "0.180,0.525;0.699,0.628;0.691,0.833;0.176,0.729"
    box_roi_pose: str = "scan_limo"
    card_need: int = 3
    card_timeout_s: float = 15.0
    skewer_recipes: Path = _HERE.parent / "manipulator" / "config" / "skewer_recipes.yaml"

    @classmethod
    def from_env(cls) -> "VisionSettings":
        d = cls()
        return cls(
            color_topic=os.environ.get("FR5_COLOR_TOPIC") or d.color_topic,
            depth_topic=os.environ.get("FR5_DEPTH_TOPIC") or d.depth_topic,
            compressed=bool(_env_int("FR5_COMPRESSED", int(d.compressed))),
            results_dir=Path(os.environ.get("FR5_VISION_RESULTS_DIR") or d.results_dir),
            color_width=_env_int("FR5_COLOR_WIDTH", d.color_width),
            color_height=_env_int("FR5_COLOR_HEIGHT", d.color_height),
            roi_size=_env_int("FR5_ROI_SIZE", d.roi_size),
            measure_frames=_env_int("FR5_MEASURE_FRAMES", d.measure_frames),
            grab_timeout_s=_env_int("FR5_GRAB_TIMEOUT_S", d.grab_timeout_s),
            depth_view_divisor=_env_int("FR5_DEPTH_VIEW_DIVISOR", d.depth_view_divisor),
            camera_info_topic=os.environ.get("FR5_CAMERA_INFO_TOPIC") or d.camera_info_topic,
            pose_file=Path(os.environ.get("FR5_POSE_FILE") or d.pose_file),
            handeye_path=Path(os.environ.get("GLR_HANDEYE") or d.handeye_path),
            floor_z=_env_float("FR5_FLOOR_Z", d.floor_z),
            max_fruit_top=_env_float("FR5_MAX_FRUIT_TOP", d.max_fruit_top),
            yolo_dir=Path(os.environ.get("FR5_YOLO_DIR") or d.yolo_dir),
            yolo_weights=Path(os.environ.get("GLR_YOLO_MODEL") or d.yolo_weights),
            yolo_conf=_env_float("FR5_YOLO_CONF", d.yolo_conf),
            locate_depth_frames=_env_int("FR5_LOCATE_DEPTH_FRAMES", d.locate_depth_frames),
            locate_live_frames=_env_int("FR5_LOCATE_LIVE_FRAMES", d.locate_live_frames),
            box_roi=os.environ.get("FR5_BOX_ROI") or d.box_roi,
            box_roi_pose=os.environ.get("FR5_BOX_ROI_POSE") or d.box_roi_pose,
            card_need=_env_int("FR5_CARD_NEED", d.card_need),
            card_timeout_s=_env_float("FR5_CARD_TIMEOUT_S", d.card_timeout_s),
            skewer_recipes=Path(os.environ.get("FR5_SKEWER_RECIPES") or d.skewer_recipes),
        )

    @property
    def noise_csv(self) -> Path:
        return self.results_dir / "depth_noise.csv"
