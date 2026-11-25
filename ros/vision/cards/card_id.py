"""카메라 영상(또는 사진) 한 장에서 카드가 40면 중 어느 면인지 알아내고, 꼬치 두 줄의 재료 순서를 돌려준다.

방법
  refs/card_NN_x.jpg (핸드폰으로 찍어 정면으로 편 카드 40면) 의 SIFT 특징점을 영상의 특징점과 맞춰 보고,
  호모그래피(RANSAC)로 기하학적으로 맞는 점(inlier)이 가장 많은 면을 고른다.
  모든 카드가 같은 과일 그림 10종을 순서만 바꿔 쓰므로, 그림 하나하나는 여러 카드에서 맞는다.
  하지만 과일 10개의 배치 전체가 한 호모그래피로 맞는 카드는 하나뿐이라 inlier 수로 가려진다.
  크기·회전(거꾸로 놓인 카드 포함)·기울기·밝기 변화에는 강하고, 기준 그림에 없는 카드는 "모름"으로 거절한다.

  2단계 (색 대조): 비스듬한 D435 영상에서는 SIFT inlier 가 15~25 로 확정 기준에 모자랄 때가 많다.
  그래도 inlier 가 몇 개만 있으면 카드 위치(호모그래피)는 거의 맞는다. 그래서 SIFT 상위 후보들의 위치로
  영상을 정면 카드로 펴고, 40면 기준 그림과 칸별 색(Lab)을 비교해 색 배치(= 과일 순서)가 가장 비슷한 면을 고른다.
  1등 색 거리가 COLOR_MAX_DIST 이하이고 2등보다 COLOR_MIN_RATIO 배 이상 가까울 때만 확정한다.

  결과의 first = 카드 오른쪽 아래 번호 옆 꼬치 (사이클 1), second = 다른 꼬치 (사이클 2).
  각 줄은 막대기 → 꼬치 끝 순서다. 인덱스 0 이 막대기 쪽 재료이고 0 부터 꼬치에 꽂는다
  (card_orders.json, glr_interfaces/CardOrder.fruits 와 같은 규칙). 키트박스 칸에는 순서 없이 넣는다.

사용법
  python3 card_id.py 사진.jpg [사진2.jpg ...]   # 사진마다 인식 결과 출력
  python3 card_id.py 사진.jpg --show            # 찾은 카드 테두리를 그려 화면에 띄움
  python3 card_id.py --selftest                 # 기준 그림을 돌리고·줄이고·기울이고·흐리게 한 가짜 영상으로 인식률 점검
  python3 card_id.py --camera 4 --save d435_test/run1   # D435 컬러(/dev/video4)에서 바로 인식 (3프레임 일치하면 확정)
  python3 card_id.py --camera 4 --live          # 화면에 인식 결과를 실시간으로 겹쳐 봄 (q 종료, s 프레임 저장, p 처리 전/후 전환)

다른 코드에서 쓸 때
  from card_id import CardIdentifier
  r = CardIdentifier().identify(frame_bgr)
  if r.confident: print(r.card, r.first, r.second)

한계 (중요)
  - 기준 그림은 핸드폰 사진이다. D435 로 찍은 실제 카드 영상으로는 아직 시험하지 않았다.
    D435 영상에서 카드가 작게 찍히면 특징점이 모자라 거절될 수 있다 → card 자세에서 찍은 영상으로 확인할 것.
  - 영상 속 카드 세로가 MIN_CARD_PX(300px) 보다 작으면 "모름"이 많아진다 (틀리게 답하지는 않음).
  - 영상에 카드가 한 장만 있다고 가정한다.
  - 한 장 인식에 약 0.5초 걸린다 (40면과 모두 맞춰 봄).
  - D435 컬러의 기본 설정(선명도 50, 대비 50, 감마 300)은 영상이 뿌옇다. 카메라 설정은 바꾸지 않는다
    (설정이 카메라에 남아 팀의 YOLO 인식에 영향을 줄 수 있고, 실제 운영에서는 realsense 노드가 카메라를 잡는다).
    대신 인식 직전에 enhance() 로 밝기 범위를 늘리고 선명하게 한다
    (2026-11-25 card_20_b 기본 설정 영상 3장: 처리 전 inlier 0 → 처리 후 3장 모두 정답, SIFT 25~26 또는 색 대조 비율 1.72).
  - 색 대조 기준값(COLOR_*)은 card_20_b 한 장의 D435 영상으로만 정했다. 다른 카드로 더 시험할 것.
"""
import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
REF_DIR = HERE / "refs"
ORDERS_PATH = HERE / "card_orders.json"

QUERY_MAX = 1600     # 영상의 긴 변을 이 크기 이하로 줄여서 찾는다 (속도). 작은 영상은 그대로 둔다.
RATIO = 0.75         # Lowe 비율 시험: 가장 가까운 짝이 두 번째 짝보다 이 비율 이상 가까워야 쓴다
RANSAC_PX = 5.0      # 호모그래피 inlier 로 칠 재투영 오차 [기준 그림 px]
MIN_INLIERS = 25     # 이보다 적으면 "모름"
MIN_MARGIN = 1.5     # 1등 inlier 가 2등의 이 배수 이상이어야 확정 (비슷한 카드끼리 헷갈림 방지)
# 영상 속 카드 세로 길이가 이 정도는 되어야 한다 [px]. 가짜 영상 시험(2026-11-24)에서 360px 이상은 10/10,
# 250px 은 9/10, 180px 은 4/10 이었다 (못 맞힌 것은 모두 "모름"으로 거절, 오인식 0).
# D435 컬러 1920x1080 에서 카드(세로 약 9cm)가 이만큼 찍히려면 카메라와 카드 거리가 약 40cm 이하여야 한다.
MIN_CARD_PX = 300

# 2단계 색 대조
COLOR_CANDIDATES = 6     # SIFT inlier 상위 몇 개 후보의 위치로 카드를 펴 볼지
COLOR_MIN_GEOM = 8       # 위치를 믿으려면 후보의 inlier 가 이 이상이어야 한다
COLOR_GRID = (21, 40)    # 편 카드(420x800)를 이 칸 수(가로, 세로)로 줄여 칸별 색을 비교한다
COLOR_CHROMA = 12        # Lab 채도가 이보다 크면 그림(과일) 칸으로 본다. 흰 바탕 칸은 비교에서 뺀다
COLOR_L_WEIGHT = 0.3     # 밝기(L) 차이는 조명 영향이 커서 색(a, b) 차이보다 덜 친다
# card_20_b D435 영상(2026-11-25): 정답 거리 15~19, 2등과 비율 1.4~1.7. 흐린 영상은 비율 1.1~1.26 → 거절.
COLOR_MAX_DIST = 25.0
COLOR_MIN_RATIO = 1.3

# 인식 전 영상 처리 (enhance). D435 기본 설정 영상은 뿌옇다 (선명도 지표 6 → 처리 후 128).
STRETCH_PCT = (1, 99)    # 밝기 하위 1% 를 검정, 상위 1% 를 흰색으로 늘린다 (뿌연 회색 막 제거)
SHARPEN_SIGMA = 2.0      # 언샤프 마스크: 이 크기로 흐린 영상을 빼서 윤곽을 강조한다 [px]
SHARPEN_AMOUNT = 1.5


def enhance(bgr: np.ndarray) -> np.ndarray:
    """인식용 영상 처리: 밝기 범위 늘리기 + 선명하게 (언샤프 마스크). 원본은 바꾸지 않고 새 영상을 돌려준다."""
    sample = bgr[::4, ::4]  # 백분위는 줄인 영상으로 구해도 같다 (속도)
    lo, hi = np.percentile(sample, STRETCH_PCT)
    out = np.clip((bgr.astype(np.float32) - lo) * (255.0 / max(hi - lo, 1.0)), 0, 255).astype(np.uint8)
    blur = cv2.GaussianBlur(out, (0, 0), SHARPEN_SIGMA)
    return cv2.addWeighted(out, 1 + SHARPEN_AMOUNT, blur, -SHARPEN_AMOUNT, 0)


@dataclass
class CardResult:
    card: str | None                  # 예: "card_10_b" (확정 못 하면 None)
    confident: bool
    inliers: int
    runner_up: str | None = None
    runner_up_inliers: int = 0
    first: list[str] = field(default_factory=list)    # 번호 옆 꼬치 (사이클 1)
    second: list[str] = field(default_factory=list)   # 다른 꼬치 (사이클 2)
    corners: np.ndarray | None = None  # 영상 속 카드 네 꼭짓점 (왼쪽 위부터 시계 방향, 카드를 바로 세운 기준) [px]
    reason: str = ""
    method: str = ""                   # 확정한 방법: "sift" 또는 "color"
    color_dist: float = 0.0            # color: 1등 색 거리
    color_ratio: float = 0.0           # color: 2등 색 거리 / 1등 색 거리

    def summary(self) -> str:
        if not self.confident:
            return (f"모름 ({self.reason}) — 1등 {self.runner_up if self.card is None else self.card} "
                    f"inlier {self.inliers}, 2등 inlier {self.runner_up_inliers}"
                    + (f", 색 거리 {self.color_dist:.1f} 비율 {self.color_ratio:.2f}" if self.color_dist else ""))
        how = (f"색 대조, 거리 {self.color_dist:.1f}, 2등 {self.runner_up} 와 비율 {self.color_ratio:.2f}"
               if self.method == "color" else f"inlier {self.inliers}, 2등 {self.runner_up} {self.runner_up_inliers}")
        return (f"{self.card} ({how})\n"
                f"  사이클 1 (번호 옆, 막대기 → 끝): {' → '.join(self.first)}\n"
                f"  사이클 2 (다른 줄, 막대기 → 끝): {' → '.join(self.second)}")


class CardIdentifier:
    def __init__(self, ref_dir: Path = REF_DIR, orders_path: Path = ORDERS_PATH):
        self.sift = cv2.SIFT_create()
        self.matcher = cv2.FlannBasedMatcher({"algorithm": 1, "trees": 5}, {"checks": 64})
        self.orders = json.loads(orders_path.read_text(encoding="utf-8"))["cards"]
        self.refs = {}  # 이름 → (특징점 좌표 Nx2, 기술자, 그림 크기 (w, h))
        for p in sorted(ref_dir.glob("card_*.jpg")):
            gray = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
            kps, desc = self.sift.detectAndCompute(gray, None)
            pts = np.float32([k.pt for k in kps])
            self.refs[p.stem] = (pts, desc, (gray.shape[1], gray.shape[0]))
        self.ref_colors = {p.stem: color_grid(cv2.imread(str(p))) for p in sorted(ref_dir.glob("card_*.jpg"))}
        self.ref_size = next(iter(self.refs.values()))[2]
        missing = set(self.orders) - set(self.refs)
        if missing:
            raise FileNotFoundError(f"기준 그림이 없는 카드: {sorted(missing)} (make_refs.py 를 먼저 돌릴 것)")

    def _match(self, ref, q_pts, q_desc):
        """기준 그림 하나와 영상을 맞춰 (inlier 수, 기준→영상 호모그래피) 를 돌려준다."""
        r_pts, r_desc, (w, h) = ref
        knn = self.matcher.knnMatch(r_desc, q_desc, k=2)
        good = [m for m, n in (p for p in knn if len(p) == 2) if m.distance < RATIO * n.distance]
        if len(good) < 8:
            return len(good) // 2, None
        src = r_pts[[m.queryIdx for m in good]]
        dst = q_pts[[m.trainIdx for m in good]]
        H, mask = cv2.findHomography(src, dst, cv2.RANSAC, RANSAC_PX)
        if H is None:
            return 0, None
        # 카드가 뒤집히거나 찌그러진 엉뚱한 호모그래피는 버린다 (볼록 사각형이어야 함)
        quad = cv2.perspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]).reshape(-1, 1, 2), H)
        if not cv2.isContourConvex(quad.astype(np.float32)):
            return 0, None
        return int(mask.sum()), quad.reshape(4, 2)

    def identify(self, bgr: np.ndarray) -> CardResult:
        bgr = enhance(bgr)
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if bgr.ndim == 3 else bgr
        scale = min(1.0, QUERY_MAX / max(gray.shape[:2]))
        if scale < 1.0:
            gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        kps, desc = self.sift.detectAndCompute(gray, None)
        if desc is None or len(kps) < 8:
            return CardResult(None, False, 0, reason="영상에 특징점이 거의 없음")
        q_pts = np.float32([k.pt for k in kps])
        scores = []
        for name, ref in self.refs.items():
            n, quad = self._match(ref, q_pts, desc)
            scores.append((n, name, quad))
        scores.sort(key=lambda s: s[0], reverse=True)
        (best_n, best, quad), (second_n, second, _) = scores[0], scores[1]
        res = CardResult(best, False, best_n, second, second_n)
        if best_n < MIN_INLIERS:
            res.card, res.runner_up, res.reason = None, best, f"inlier {best_n} < {MIN_INLIERS}"
            return self._identify_by_color(bgr, scores, scale, res)
        if best_n < MIN_MARGIN * max(second_n, 1):
            res.card, res.runner_up, res.reason = None, best, f"2등과 차이가 작음 (×{best_n / max(second_n, 1):.2f})"
            return self._identify_by_color(bgr, scores, scale, res)
        res.confident = True
        res.method = "sift"
        res.first = list(self.orders[best]["first"])
        res.second = list(self.orders[best]["second"])
        res.corners = quad / scale
        return res

    def _identify_by_color(self, bgr, scores, scale, res: CardResult) -> CardResult:
        """SIFT 로 확정 못 했을 때: 상위 후보들의 위치로 카드를 펴고 40면과 칸별 색을 비교한다.

        res 는 SIFT 단계의 "모름" 결과. 색으로도 못 정하면 이유를 덧붙여 그대로 돌려준다.
        """
        if bgr.ndim != 3:
            return res
        w, h = self.ref_size
        ref_quad = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
        best: dict[str, tuple[float, np.ndarray]] = {}  # 기준 면 → (가장 작은 색 거리, 그때 카드 꼭짓점)
        for n, _, quad in scores[:COLOR_CANDIDATES]:
            if quad is None or n < COLOR_MIN_GEOM:
                continue
            corners = (quad / scale).astype(np.float32)
            rect = cv2.warpPerspective(bgr, cv2.getPerspectiveTransform(corners, ref_quad), (w, h))
            grid = color_grid(rect)
            for name, ref_grid in self.ref_colors.items():
                d = color_distance(grid, ref_grid)
                if d < best.get(name, (np.inf,))[0]:
                    best[name] = (d, corners)
        if len(best) < 2:
            res.reason += f", 색 대조할 카드 위치 없음 (inlier {COLOR_MIN_GEOM} 이상 후보 없음)"
            return res
        (c1, (d1, corners)), (c2, (d2, _)) = sorted(best.items(), key=lambda kv: kv[1][0])[:2]
        res.color_dist, res.color_ratio = d1, d2 / max(d1, 1e-6)
        if d1 > COLOR_MAX_DIST:
            res.reason += f", 색 거리 {d1:.1f} > {COLOR_MAX_DIST}"
            return res
        if res.color_ratio < COLOR_MIN_RATIO:
            res.reason += f", 색 2등({c2})과 차이가 작음 (×{res.color_ratio:.2f})"
            return res
        res.card, res.runner_up, res.confident, res.method, res.reason = c1, c2, True, "color", ""
        res.first = list(self.orders[c1]["first"])
        res.second = list(self.orders[c1]["second"])
        res.corners = corners
        return res


def color_grid(card_bgr: np.ndarray) -> np.ndarray:
    """정면으로 편 카드 그림을 COLOR_GRID 칸으로 줄인 Lab 색 (float32, 세로 x 가로 x 3).

    카드 흰 바탕(밝고 채도 낮은 곳)이 회색 220 이 되도록 색을 맞춘다 (핸드폰 사진과 D435 의 색감 차이 보정).
    """
    img = cv2.GaussianBlur(card_bgr, (0, 0), 3).astype(np.float32)
    hsv = cv2.cvtColor(card_bgr, cv2.COLOR_BGR2HSV)
    bg = (hsv[..., 1] < 40) & (hsv[..., 2] > np.percentile(hsv[..., 2], 50))
    if bg.sum() > 100:
        img = img / np.maximum(np.median(img[bg], axis=0), 1) * 220
    small = cv2.resize(np.clip(img, 0, 255).astype(np.uint8), COLOR_GRID, interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(small, cv2.COLOR_BGR2LAB).astype(np.float32)


def color_distance(a: np.ndarray, b: np.ndarray) -> float:
    """두 color_grid 의 그림 칸(어느 한쪽이라도 채도가 있는 칸) 평균 색 거리. 흰 바탕 칸은 뺀다."""
    chroma = lambda g: np.hypot(g[..., 1] - 128, g[..., 2] - 128) > COLOR_CHROMA
    mask = chroma(a) | chroma(b)
    if not mask.any():
        return float("inf")
    d = np.sqrt(((a[..., 1:] - b[..., 1:]) ** 2).sum(-1) + COLOR_L_WEIGHT * (a[..., 0] - b[..., 0]) ** 2)
    return float(d[mask].mean())


def open_camera(device: int):
    """D435 컬러(/dev/video<device>)를 1920x1080 으로 연다. 카메라 설정은 바꾸지 않는다. 못 열면 None."""
    cap = cv2.VideoCapture(device, cv2.CAP_V4L2)
    if not cap.isOpened():
        print(f"카메라 /dev/video{device} 를 열 수 없음")
        return None
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
    return cap


def selftest(ident: CardIdentifier, trials: int, seed: int, verbose: bool = False) -> int:
    """기준 그림을 무작위로 변형해 책상 비슷한 배경에 놓고 맞게 인식하는지 센다."""
    rng = np.random.default_rng(seed)
    total = ok = wrong = 0
    margins = []
    for name in ident.refs:
        ref = cv2.imread(str(REF_DIR / f"{name}.jpg"))
        h, w = ref.shape[:2]
        for _ in range(trials):
            W, H = 1280, 720  # D435 컬러와 비슷한 크기
            card_h = rng.uniform(MIN_CARD_PX, 0.9 * H)    # 영상 속 카드 세로 길이 [px]
            s = card_h / h
            ang = rng.uniform(0, 360)
            c = np.array([rng.uniform(0.35, 0.65) * W, rng.uniform(0.35, 0.65) * H])
            src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
            R = np.array([[np.cos(np.deg2rad(ang)), -np.sin(np.deg2rad(ang))],
                          [np.sin(np.deg2rad(ang)), np.cos(np.deg2rad(ang))]])
            dst = (src - [w / 2, h / 2]) * s @ R.T + c
            dst += rng.normal(0, 0.02 * card_h, dst.shape)  # 원근 기울기 흉내 (카메라가 카드를 비스듬히 볼 때, 꼭짓점마다 약 2%)
            M = cv2.getPerspectiveTransform(src, dst.astype(np.float32))
            bg = np.full((H, W, 3), rng.uniform(170, 230), np.float32)
            bg += rng.normal(0, 6, bg.shape)
            img = cv2.warpPerspective(ref, M, (W, H), dst=bg.astype(np.uint8), borderMode=cv2.BORDER_TRANSPARENT)
            blur = rng.uniform(0.3, 1.5)
            img = cv2.GaussianBlur(img, (0, 0), blur)
            img = np.clip(img.astype(np.float32) * rng.uniform(0.7, 1.2) + rng.normal(0, 4, img.shape), 0, 255)
            r = ident.identify(img.astype(np.uint8))
            total += 1
            if r.confident and r.card == name:
                ok += 1
                margins.append(r.inliers / max(r.runner_up_inliers, 1))
            elif r.confident:
                wrong += 1
                print(f"  오인식: {name} → {r.card} (inlier {r.inliers}, 2등 {r.runner_up_inliers})")
            elif verbose:
                print(f"  모름: {name} 카드 {card_h:.0f}px 흐림 {blur:.1f} — {r.reason} (1등 {r.runner_up})")
    print(f"가짜 영상 {total}장: 맞음 {ok}, 틀림 {wrong}, 모름 {total - ok - wrong}")
    if margins:
        print(f"  맞은 경우 1등/2등 inlier 비율: 최소 {min(margins):.1f}, 중앙값 {np.median(margins):.1f}")
    return 0 if wrong == 0 else 1


def read_from_camera(ident: CardIdentifier, device: int, frames: int, need: int, save_dir: Path | None,
                     warmup: int = 90) -> CardResult | None:
    """V4L2 카메라(D435 컬러 = /dev/video<device>)에서 프레임을 받아 인식한다.

    같은 카드가 need 번 확정되면 그 결과를 돌려준다. frames 장 안에 못 정하면 None.
    처음 warmup 장은 버린다 (D435 는 켠 직후 화이트밸런스가 맞지 않아 초록빛이다, 약 3초).
    save_dir 을 주면 인식에 쓴 프레임을 저장한다 (나중에 다시 돌려 보기용).
    """
    cap = open_camera(device)
    if cap is None:
        return None
    try:
        for _ in range(warmup):
            cap.read()
        votes: dict[str, int] = {}
        for i in range(frames):
            for _ in range(5):  # 쌓인 프레임을 버리고 최신 프레임을 쓴다 (인식이 0.5초 걸려서)
                cap.grab()
            ok, frame = cap.read()
            if not ok:
                print("프레임 읽기 실패")
                return None
            r = ident.identify(frame)
            print(f"  [{i + 1}/{frames}] {r.card if r.confident else '모름'} "
                  f"({r.method or '-'}, inlier {r.inliers}, 2등 {r.runner_up_inliers}"
                  f"{f', 색 거리 {r.color_dist:.1f} 비율 {r.color_ratio:.2f}' if r.color_dist else ''})"
                  f"{'' if r.confident else ' — ' + r.reason}")
            if save_dir is not None:
                save_dir.mkdir(parents=True, exist_ok=True)
                cv2.imwrite(str(save_dir / f"cam_{len(list(save_dir.glob('cam_*.jpg'))):03d}.jpg"), frame)
            if r.confident:
                votes[r.card] = votes.get(r.card, 0) + 1
                if votes[r.card] >= need:
                    if len(votes) > 1:
                        print(f"  주의: 다른 카드로도 인식된 프레임이 있었음 {votes}")
                    return r
        return None
    finally:
        cap.release()


def live_view(ident: CardIdentifier, device: int, save_dir: Path) -> int:
    """카메라 화면을 띄우고 인식 결과(카드 테두리, 카드 이름, 사이클 1 순서)를 실시간으로 겹쳐 보여 준다.

    인식은 한 번에 약 0.5초 걸려서 화면이 끊기지 않도록 별도 스레드에서 가장 최근 프레임만 인식한다.
    키: q 종료, s 지금 프레임을 save_dir 에 저장 (live_NNN.jpg 원본 + live_NNN_view.jpg 결과 글자가 겹친 화면),
        p 화면을 처리 전(원본) / 처리 후(enhance, 인식에 실제로 쓰는 영상) 로 전환. 인식은 어느 쪽이든 처리 후 영상으로 한다.
    """
    import threading
    cap = open_camera(device)
    if cap is None:
        return 1
    show_enhanced = False
    lock = threading.Lock()
    state = {"frame": None, "result": None, "stop": False}

    def worker():
        while not state["stop"]:
            with lock:
                frame = None if state["frame"] is None else state["frame"].copy()
            if frame is None:
                threading.Event().wait(0.05)
                continue
            r = ident.identify(frame)
            with lock:
                state["result"] = r

    th = threading.Thread(target=worker, daemon=True)
    th.start()
    win = "card_id live (q: quit, s: save, p: original/processed)"
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                print("프레임 읽기 실패")
                return 1
            with lock:
                state["frame"] = frame
                r = state["result"]
            view = enhance(frame) if show_enhanced else frame.copy()
            if r is not None and r.confident and r.corners is not None:
                cv2.polylines(view, [r.corners.astype(np.int32)], True, (0, 0, 255), 5)
                cv2.circle(view, tuple(r.corners[2].astype(int)), 18, (0, 255, 0), -1)  # 번호 쪽 꼭짓점
                how = (f"color d {r.color_dist:.1f} x{r.color_ratio:.2f}" if r.method == "color"
                       else f"sift inlier {r.inliers} / 2nd {r.runner_up_inliers}")
                lines = [f"{r.card}  {how}",
                         "1 (stick>tip): " + " > ".join(r.first), "2 (stick>tip): " + " > ".join(r.second)]
                color = (0, 160, 0)
            elif r is not None:
                lines = [f"unknown: inlier {r.inliers} / 2nd {r.runner_up_inliers}"
                         + (f", color d {r.color_dist:.1f} x{r.color_ratio:.2f}" if r.color_dist else "")]
                color = (0, 0, 220)
            else:
                lines, color = ["..."], (128, 128, 128)
            lines.append("view: PROCESSED (p)" if show_enhanced else "view: ORIGINAL (p)")
            for i, t in enumerate(lines):
                y = 60 + 55 * i
                cv2.putText(view, t, (20, y), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (255, 255, 255), 8)
                cv2.putText(view, t, (20, y), cv2.FONT_HERSHEY_SIMPLEX, 1.4, color, 3)
            cv2.imshow(win, cv2.resize(view, (960, 540)))
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                return 0
            if key == ord("p"):
                show_enhanced = not show_enhanced
            if key == ord("s"):
                save_dir.mkdir(parents=True, exist_ok=True)
                path = save_dir / f"live_{len(list(save_dir.glob('live_[0-9][0-9][0-9].jpg'))):03d}.jpg"
                cv2.imwrite(str(path), frame)  # 원본 (나중에 사진 인식으로 다시 돌려 보기용)
                cv2.imwrite(str(path.with_name(path.stem + "_view.jpg")), view)  # 화면 그대로 (결과 글자 포함)
                print(f"저장: {path} (+ _view.jpg)" + (f"  ({r.card if r.confident else '모름'})" if r is not None else ""))
    finally:
        state["stop"] = True
        th.join(timeout=2)
        cap.release()
        cv2.destroyAllWindows()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("images", nargs="*")
    ap.add_argument("--show", action="store_true", help="찾은 카드 테두리를 그려 띄움")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--trials", type=int, default=3, help="selftest: 카드 면마다 만들 가짜 영상 수")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--verbose", action="store_true", help="selftest: 모름으로 거절한 경우의 이유도 출력")
    ap.add_argument("--camera", type=int, help="V4L2 카메라 번호에서 직접 인식 (D435 컬러는 보통 4 → /dev/video4)")
    ap.add_argument("--frames", type=int, default=10, help="camera: 최대 프레임 수")
    ap.add_argument("--need", type=int, default=3, help="camera: 같은 카드가 이만큼 확정되면 결과로 씀")
    ap.add_argument("--save", type=Path, help="camera: 인식에 쓴 프레임을 저장할 폴더 (live: s 키로 저장하는 폴더)")
    ap.add_argument("--live", action="store_true", help="camera: 화면을 띄우고 인식 결과를 실시간으로 겹쳐 보여 줌")
    args = ap.parse_args()
    ident = CardIdentifier()
    if args.selftest:
        return selftest(ident, args.trials, args.seed, args.verbose)
    if args.camera is not None and args.live:
        return live_view(ident, args.camera, args.save or HERE / "d435_test" / "live")
    if args.camera is not None:
        r = read_from_camera(ident, args.camera, args.frames, args.need, args.save)
        if r is None:
            print("카드를 확정하지 못함")
            return 1
        print(r.summary())
        return 0
    if not args.images:
        ap.error("사진을 주거나 --selftest 또는 --camera 를 쓸 것")
    code = 0
    for path in args.images:
        img = cv2.imread(path)
        if img is None:
            print(f"{path}: 읽기 실패")
            code = 1
            continue
        r = ident.identify(img)
        print(f"{path}: {r.summary()}")
        if not r.confident:
            code = 1
        if args.show and r.corners is not None:
            cv2.polylines(img, [r.corners.astype(np.int32)], True, (0, 0, 255), 4)
            cv2.circle(img, tuple(r.corners[2].astype(int)), 15, (0, 255, 0), -1)  # 번호 쪽 (오른쪽 아래) 꼭짓점
            cv2.imshow(r.card or "unknown", cv2.resize(img, None, fx=0.5, fy=0.5))
            cv2.waitKey(0)
    return code


if __name__ == "__main__":
    sys.exit(main())
