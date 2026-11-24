"""카메라 영상(또는 사진) 한 장에서 카드가 40면 중 어느 면인지 알아내고, 꼬치 두 줄의 재료 순서를 돌려준다.

방법
  refs/card_NN_x.jpg (핸드폰으로 찍어 정면으로 편 카드 40면) 의 SIFT 특징점을 영상의 특징점과 맞춰 보고,
  호모그래피(RANSAC)로 기하학적으로 맞는 점(inlier)이 가장 많은 면을 고른다.
  모든 카드가 같은 과일 그림 10종을 순서만 바꿔 쓰므로, 그림 하나하나는 여러 카드에서 맞는다.
  하지만 과일 10개의 배치 전체가 한 호모그래피로 맞는 카드는 하나뿐이라 inlier 수로 가려진다.
  크기·회전(거꾸로 놓인 카드 포함)·기울기·밝기 변화에는 강하고, 기준 그림에 없는 카드는 "모름"으로 거절한다.

  결과의 first = 카드 오른쪽 아래 번호 옆 꼬치 (사이클 1), second = 다른 꼬치 (사이클 2).
  각 줄은 꼬치 끝 → 막대기 순서이고, 키트박스 초록 끝 칸부터 넣는 순서와 같다 (card_orders.json).

사용법
  python3 card_id.py 사진.jpg [사진2.jpg ...]   # 사진마다 인식 결과 출력
  python3 card_id.py 사진.jpg --show            # 찾은 카드 테두리를 그려 화면에 띄움
  python3 card_id.py --selftest                 # 기준 그림을 돌리고·줄이고·기울이고·흐리게 한 가짜 영상으로 인식률 점검
  python3 card_id.py --camera 4 --save d435_test/run1   # D435 컬러(/dev/video4)에서 바로 인식 (3프레임 일치하면 확정)
  python3 card_id.py --camera 4 --live          # 화면에 인식 결과를 실시간으로 겹쳐 봄 (q 종료, s 프레임 저장)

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

    def summary(self) -> str:
        if not self.confident:
            return (f"모름 ({self.reason}) — 1등 {self.runner_up if self.card is None else self.card} "
                    f"inlier {self.inliers}, 2등 inlier {self.runner_up_inliers}")
        return (f"{self.card} (inlier {self.inliers}, 2등 {self.runner_up} {self.runner_up_inliers})\n"
                f"  사이클 1 (번호 옆): {' → '.join(self.first)}\n"
                f"  사이클 2 (다른 줄): {' → '.join(self.second)}")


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
            return res
        if best_n < MIN_MARGIN * max(second_n, 1):
            res.card, res.runner_up, res.reason = None, best, f"2등과 차이가 작음 (×{best_n / max(second_n, 1):.2f})"
            return res
        res.confident = True
        res.first = list(self.orders[best]["first"])
        res.second = list(self.orders[best]["second"])
        res.corners = quad / scale
        return res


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
    cap = cv2.VideoCapture(device, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
    if not cap.isOpened():
        print(f"카메라 /dev/video{device} 를 열 수 없음")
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
                  f"(inlier {r.inliers}, 2등 {r.runner_up_inliers}){'' if r.confident else ' — ' + r.reason}")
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
    키: q 종료, s 지금 프레임을 save_dir 에 저장 (나중에 사진 인식으로 다시 돌려 보기용).
    """
    import threading
    cap = cv2.VideoCapture(device, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
    if not cap.isOpened():
        print(f"카메라 /dev/video{device} 를 열 수 없음")
        return 1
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
    win = "card_id live (q: quit, s: save)"
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                print("프레임 읽기 실패")
                return 1
            with lock:
                state["frame"] = frame
                r = state["result"]
            view = frame.copy()
            if r is not None and r.confident and r.corners is not None:
                cv2.polylines(view, [r.corners.astype(np.int32)], True, (0, 0, 255), 5)
                cv2.circle(view, tuple(r.corners[2].astype(int)), 18, (0, 255, 0), -1)  # 번호 쪽 꼭짓점
                lines = [f"{r.card}  inlier {r.inliers} / 2nd {r.runner_up_inliers}",
                         "1: " + " > ".join(r.first), "2: " + " > ".join(r.second)]
                color = (0, 160, 0)
            elif r is not None:
                lines = [f"unknown: inlier {r.inliers} / 2nd {r.runner_up_inliers}"]
                color = (0, 0, 220)
            else:
                lines, color = ["..."], (128, 128, 128)
            for i, t in enumerate(lines):
                y = 60 + 55 * i
                cv2.putText(view, t, (20, y), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (255, 255, 255), 8)
                cv2.putText(view, t, (20, y), cv2.FONT_HERSHEY_SIMPLEX, 1.4, color, 3)
            cv2.imshow(win, cv2.resize(view, (960, 540)))
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                return 0
            if key == ord("s"):
                save_dir.mkdir(parents=True, exist_ok=True)
                path = save_dir / f"live_{len(list(save_dir.glob('live_*.jpg'))):03d}.jpg"
                cv2.imwrite(str(path), frame)
                print(f"저장: {path}" + (f"  ({r.card if r.confident else '모름'})" if r is not None else ""))
    finally:
        state["stop"] = True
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
