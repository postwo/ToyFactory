"""YOLO 박스 색 검증: 박스 안 과일의 색(Lab)을 종류별 기준 색과 비교해 YOLO 결과가 맞는지 확인한다.

구성 (모두 ROS·카메라 없이 단독으로 쓸 수 있다):
  FruitCatalog      종류 목록과 한글 이름 <-> 영어 ID 변환
  PrototypeFitter   라벨 사진의 색 표본에서 클래스별 기준 색(1~2개)을 만든다
  FruitColorVerifier 박스 색 측정, 기준 색과의 거리, YOLO 종류 확인(ColorVerdict)
  ColorPolicy       YOLO 신뢰도와 색 확인을 합쳐 최종 종류·상태(Decision)를 정한다
기존 코드 호환을 위해 같은 이름의 함수(box_color, verify_class, combine …)도 남겨 두었다 (아래쪽, 기본 객체에 위임).

색은 조명이 달라지면 틀릴 수 있어서 단독 결정권을 주지 않는다:
  YOLO 신뢰도 높음 + 색 일치  -> ok        (그대로 채택)
  YOLO 신뢰도 높음 + 색 불일치 -> warn      (YOLO 를 유지하고 경고만. 조명 변화 의심)
  YOLO 신뢰도 낮음 + 색 일치  -> ok
  YOLO 신뢰도 낮음 + 색 불일치 -> 색이 뚜렷하게 앞서면 corrected(색 종류로 바꿈), 아니면 uncertain(다시 확인)
임곗값은 아직 데이터로 맞추지 않은 초기값이다.
"""
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

import cv2
import numpy as np
import yaml

from glr_camera_server.imaging import BASE_WIDTH, odd

Lab = Tuple[float, float, float]            # OpenCV 8비트 Lab (채널 0~255, 중립 a=b=128)
Box = Tuple[float, float, float, float]     # (x0, y0, x1, y1) 픽셀

class FruitCatalog:
    """YOLO 가 내는 한글 클래스 이름과 서버 전체에서 쓰는 영어 ID (system.yaml workflow.fruits, 주문 API, 상태 머신)."""
    CLASSES = ("분홍딸기", "수박", "블루베리", "용과", "레몬", "포도", "오렌지", "파인애플", "키위", "스타프루트")
    ID: Dict[str, str] = {
        "분홍딸기": "strawberry", "수박": "watermelon", "블루베리": "blueberry", "용과": "dragonfruit", "레몬": "lemon",
        "포도": "grape", "오렌지": "orange", "파인애플": "pineapple", "키위": "kiwi", "스타프루트": "starfruit",
    }

    @classmethod
    def ids(cls) -> Tuple[str, ...]:
        return tuple(cls.ID[n] for n in cls.CLASSES)

    @classmethod
    def name_ko(cls, fruit_id: str) -> str:
        return {v: k for k, v in cls.ID.items()}[fruit_id]


FRUIT_CLASSES = FruitCatalog.CLASSES
FRUIT_ID: Dict[str, str] = dict(FruitCatalog.ID)
FRUIT_NAME_KO: Dict[str, str] = {v: k for k, v in FRUIT_ID.items()}
FRUIT_IDS = FruitCatalog.ids()


class FruitColorConfig:
    """fruit_colors.yaml (기준 색 + 임곗값)을 읽고 쓰는 객체. 값은 코드가 아니라 이 파일이 단일 출처다.

    파일 위치: 환경 변수 GLR_FRUIT_COLORS -> 패키지 설치 위치(share/glr_camera_server/config) -> 소스 트리 config/ 순서.
    """
    FILE_NAME = "fruit_colors.yaml"
    ENV_NAME = "GLR_FRUIT_COLORS"
    THRESHOLD_KEYS = ("l_weight", "inner", "dark_percentile", "max_dist", "yolo_high_conf", "min_margin")

    def __init__(self, refs: Mapping[str, Sequence[Lab]], thresholds: Mapping[str, float],
                 measured: Optional[Mapping[str, str]] = None, path: Optional[str] = None) -> None:
        missing = [k for k in self.THRESHOLD_KEYS if k not in thresholds]
        if missing:
            raise ValueError("임곗값이 없다: %s" % missing)
        unknown = [n for n in refs if n not in FRUIT_CLASSES]
        absent = [n for n in FRUIT_CLASSES if n not in refs]
        if unknown or absent:
            raise ValueError("기준 색 종류가 FruitCatalog 와 다르다 (모르는 종류 %s, 빠진 종류 %s)" % (unknown, absent))
        self.refs: Dict[str, List[Lab]] = {n: [tuple(float(v) for v in r) for r in as_list(refs[n])] for n in FRUIT_CLASSES}
        for n, rs in self.refs.items():
            if not rs or any(len(r) != 3 for r in rs):
                raise ValueError("기준 색은 (L, a, b) 목록이어야 한다: %s" % n)
        self.thresholds = {k: float(thresholds[k]) for k in self.THRESHOLD_KEYS}
        self.measured = dict(measured or {})
        self.path = path

    @classmethod
    def find_path(cls, environ: Optional[Mapping[str, str]] = None) -> Optional[str]:
        env = os.environ if environ is None else environ
        if env.get(cls.ENV_NAME):
            return env[cls.ENV_NAME]
        try:
            from ament_index_python.packages import get_package_share_directory
            cand = Path(get_package_share_directory("glr_camera_server")) / "config" / cls.FILE_NAME
            if cand.is_file():
                return str(cand)
        except Exception:  # 설치 안 된 소스 트리 실행 등
            pass
        for parent in Path(__file__).resolve().parents:
            cand = parent / "config" / cls.FILE_NAME
            if cand.is_file():
                return str(cand)
        return None

    @classmethod
    def load(cls, path: Optional[str] = None, environ: Optional[Mapping[str, str]] = None) -> "FruitColorConfig":
        path = path or cls.find_path(environ)
        if not path or not Path(path).is_file():
            raise FileNotFoundError("%s 를 못 찾았다 (환경 변수 %s 로 위치를 준다)" % (cls.FILE_NAME, cls.ENV_NAME))
        with open(path, encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
        for key in ("refs", "thresholds"):
            if key not in raw:
                raise ValueError("%s 에 '%s' 항목이 없다" % (path, key))
        return cls(raw["refs"], raw["thresholds"], raw.get("measured"), path)

    def with_refs(self, refs: Mapping[str, Sequence[Lab]], measured: Optional[Mapping[str, str]] = None) -> "FruitColorConfig":
        """기준 색만 바꾼 새 설정 (임곗값은 유지)."""
        return FruitColorConfig(refs, self.thresholds, measured if measured is not None else self.measured, self.path)

    def dump(self, path: Optional[str] = None) -> str:
        """파일로 쓴다. 주석은 보존하지 않으니, 설명 주석은 README 와 이 클래스의 docstring 을 본다."""
        path = path or self.path
        if not path:
            raise ValueError("쓸 경로가 없다")
        data = {"measured": self.measured, "thresholds": self.thresholds,
                "refs": {n: [[round(v) for v in r] for r in rs] for n, rs in self.refs.items()}}
        with open(path, "w", encoding="utf-8") as f:
            yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False, default_flow_style=None)
        return path

    def verifier(self) -> "FruitColorVerifier":
        t = self.thresholds
        return FruitColorVerifier(self.refs, t["l_weight"], t["inner"], t["dark_percentile"], t["max_dist"])

    def policy(self) -> "ColorPolicy":
        return ColorPolicy(self.thresholds["yolo_high_conf"], self.thresholds["min_margin"])


@dataclass
class ColorVerdict:
    color_class: str       # 색으로 본 가장 가까운 종류
    distance: float        # 그 종류와의 색 거리
    yolo_class: str        # YOLO 가 말한 종류
    yolo_distance: float   # YOLO 종류와의 색 거리
    agrees: bool           # 색으로 본 종류가 YOLO 와 같은가
    plausible: bool        # 색이 어느 종류의 기준 색과든 max_dist 안에 드는가 (아니면 조명·새 과일 의심)
    ranking: List[Tuple[str, float]]   # (종류, 거리) 가까운 순


@dataclass
class Decision:
    fruit: Optional[str]   # 최종 종류(YOLO 한글 이름). uncertain 이면 None
    status: str            # ok | warn | corrected | uncertain
    reason: str


def as_list(ref) -> List[Lab]:
    """기준 색 하나 (L, a, b) 또는 그 목록 -> 목록."""
    return [ref] if len(ref) == 3 and not hasattr(ref[0], "__len__") else list(ref)


class PrototypeFitter:
    """한 클래스의 색 표본들에서 기준 색을 만든다. 표본이 뚜렷하게 둘로 갈리면(두 중앙값 거리 min_sep 이상,
    각 min_cluster 개 이상) 2개, 아니면 중앙값 1개. 갈리는 과일(블루베리 꼭지/하늘색 등)을 하나로 뭉개지 않으려는 것이다."""

    def __init__(self, max_protos: int = 2, min_sep: float = 12.0, min_cluster: int = 2, l_weight: float = 0.3) -> None:
        self.max_protos, self.min_sep, self.min_cluster = max_protos, min_sep, min_cluster
        self._w = np.array([l_weight ** 0.5, 1.0, 1.0])

    def fit(self, labs: Sequence[Lab]) -> List[Lab]:
        a = np.array(labs, float)
        med = tuple(float(v) for v in np.median(a, axis=0))
        if self.max_protos < 2 or len(a) < 2 * self.min_cluster:
            return [med]
        x = a * self._w
        d = np.linalg.norm(x[:, None] - x[None], axis=2)
        i, j = np.unravel_index(np.argmax(d), d.shape)          # 가장 먼 두 표본에서 시작하는 2-평균
        c = np.stack([x[i], x[j]])
        for _ in range(20):
            lab_ = np.argmin(np.linalg.norm(x[:, None] - c[None], axis=2), axis=1)
            if len(set(lab_)) < 2:
                return [med]
            c = np.stack([x[lab_ == k].mean(axis=0) for k in (0, 1)])
        if min((lab_ == k).sum() for k in (0, 1)) < self.min_cluster:
            return [med]
        groups = [(int((lab_ == k).sum()), tuple(float(v) for v in np.median(a[lab_ == k], axis=0))) for k in (0, 1)]
        if np.linalg.norm((np.array(groups[0][1]) - np.array(groups[1][1])) * self._w) < self.min_sep:
            return [med]
        return [m for _, m in sorted(groups, key=lambda g: -g[0])]   # 표본이 많은 모습이 앞


class FruitColorVerifier:
    def __init__(self, refs: Mapping[str, object], l_weight: float = 0.3, inner: float = 0.6,
                 dark_percentile: float = 20, max_dist: float = 18.0) -> None:
        self.refs = refs
        self.l_weight = l_weight            # 밝기는 조명에 크게 흔들려서 색(a, b)보다 덜 믿는다
        self.inner = inner                  # 박스 가운데 이 비율만 본다 (틀 벽·배경 제외)
        self.dark_percentile = dark_percentile   # 박스 안에서 가장 어두운 하위 이 %(구멍)는 뺀다
        self.max_dist = max_dist            # 이 거리 넘게 먼 과일은 '색이 어느 종류와도 안 맞음'

    def box_color(self, bgr: np.ndarray, box: Box) -> Lab:
        """박스 안 과일의 대표 색 (L, a, b). 밝기 하위는 구멍으로 보고 뺀다."""
        x0, y0, x1, y1 = [int(v) for v in box]
        w, h = x1 - x0, y1 - y0
        m = (1 - self.inner) / 2
        roi = bgr[max(0, int(y0 + m * h)):int(y1 - m * h), max(0, int(x0 + m * w)):int(x1 - m * w)]
        if roi.size == 0:
            raise ValueError("박스가 비어 있다: %s" % (box,))
        roi = cv2.GaussianBlur(roi, (odd(5 * (bgr.shape[1] / BASE_WIDTH) / 2),) * 2, 0)
        lab = cv2.cvtColor(roi, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(float)
        lab = lab[lab[:, 0] >= np.percentile(lab[:, 0], self.dark_percentile)]
        return tuple(float(v) for v in np.median(lab, axis=0))

    def distance(self, lab: Lab, ref) -> float:
        """ref 는 기준 색 하나 또는 목록. 목록이면 가장 가까운 것과의 거리."""
        return min(float(np.sqrt(self.l_weight * (lab[0] - r[0]) ** 2 + (lab[1] - r[1]) ** 2 + (lab[2] - r[2]) ** 2))
                   for r in as_list(ref))

    def verify(self, bgr: np.ndarray, box: Box, yolo_class: str) -> ColorVerdict:
        if yolo_class not in self.refs:
            raise KeyError("알 수 없는 종류: %s" % yolo_class)
        lab = self.box_color(bgr, box)
        ranking = sorted(((n, self.distance(lab, r)) for n, r in self.refs.items()), key=lambda t: t[1])
        best_name, best_d = ranking[0]
        return ColorVerdict(best_name, best_d, yolo_class, dict(ranking)[yolo_class], best_name == yolo_class,
                            best_d <= self.max_dist, ranking)


class ColorPolicy:
    def __init__(self, high_conf: float = 0.8, min_margin: float = 5.0) -> None:
        self.high_conf = high_conf          # 이 신뢰도 이상이면 색이 달라도 YOLO 를 유지한다
        self.min_margin = min_margin        # 색으로 바꾸려면 1등과 2등 거리 차가 이만큼은 돼야 한다

    def decide(self, yolo_class: str, yolo_conf: float, verdict: ColorVerdict) -> Decision:
        if verdict.yolo_class != yolo_class:
            raise ValueError("verdict 가 다른 종류에 대한 것이다: %s != %s" % (verdict.yolo_class, yolo_class))
        if verdict.agrees:
            return Decision(yolo_class, "ok", "YOLO 와 색이 일치")
        if yolo_conf >= self.high_conf:
            return Decision(yolo_class, "warn", "YOLO %s(%.2f) 유지, 색은 %s 에 더 가깝다(거리 %.1f, YOLO 종류 %.1f)"
                            % (yolo_class, yolo_conf, verdict.color_class, verdict.distance, verdict.yolo_distance))
        margin = verdict.ranking[1][1] - verdict.ranking[0][1] if len(verdict.ranking) > 1 else 0.0
        if verdict.plausible and margin >= self.min_margin:
            return Decision(verdict.color_class, "corrected", "YOLO %s(%.2f) 가 낮고 색이 %s 로 뚜렷하다(여유 %.1f)"
                            % (yolo_class, yolo_conf, verdict.color_class, margin))
        return Decision(None, "uncertain", "YOLO %s(%.2f) 와 색 %s 이 갈리고 색도 뚜렷하지 않다(여유 %.1f)"
                        % (yolo_class, yolo_conf, verdict.color_class, margin))


# --- 기존 함수 이름 호환 (설정 파일에서 만든 기본 객체에 위임) ------------------------------------
_defaults: Dict[str, object] = {}


def default_config() -> FruitColorConfig:
    if "config" not in _defaults:
        _defaults["config"] = FruitColorConfig.load()
    return _defaults["config"]            # type: ignore[return-value]


def reset_default_config() -> None:
    """환경 변수나 파일을 바꾼 뒤 기본 객체를 다시 만들게 한다 (시험용)."""
    _defaults.clear()


def _verifier() -> FruitColorVerifier:
    if "verifier" not in _defaults:
        _defaults["verifier"] = default_config().verifier()
    return _defaults["verifier"]          # type: ignore[return-value]


def box_color(bgr: np.ndarray, box: Box) -> Lab:
    return _verifier().box_color(bgr, box)


def color_distance(lab: Lab, ref) -> float:
    return _verifier().distance(lab, ref)


def fit_prototypes(labs: Sequence[Lab], max_protos: int = 2, min_sep: float = 12.0, min_cluster: int = 2) -> List[Lab]:
    return PrototypeFitter(max_protos, min_sep, min_cluster).fit(labs)


def verify_class(bgr: np.ndarray, box: Box, yolo_class: str, refs: Optional[Mapping[str, object]] = None) -> ColorVerdict:
    verifier = FruitColorVerifier(refs, **_verifier_kwargs()) if refs is not None else _verifier()
    return verifier.verify(bgr, box, yolo_class)


def _verifier_kwargs() -> Dict[str, float]:
    t = default_config().thresholds
    return {"l_weight": t["l_weight"], "inner": t["inner"], "dark_percentile": t["dark_percentile"], "max_dist": t["max_dist"]}


def combine(yolo_class: str, yolo_conf: float, verdict: ColorVerdict, high_conf: Optional[float] = None,
            min_margin: Optional[float] = None) -> Decision:
    t = default_config().thresholds
    return ColorPolicy(t["yolo_high_conf"] if high_conf is None else high_conf,
                       t["min_margin"] if min_margin is None else min_margin).decide(yolo_class, yolo_conf, verdict)
