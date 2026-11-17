"""카메라(또는 사진)에서 과일 꼬치 카드가 몇 번 카드인지 알아낸다.

방법: cards/card_01_l.png ~ card_20_r.png (반으로 자른 카드 40장, 기준 그림) 의 SIFT 특징점을 영상의 특징점과 맞춰 보고,
      호모그래피(RANSAC)로 기하학적으로 일치하는 점(inlier) 수가 가장 많은 카드를 고른다.
      크기·기울기·회전·밝기 변화에는 강하지만, 기준 그림과 다른 카드는 알아보지 못한다 (그 경우 "모르는 카드"로 거절).

사용법
  python3 card_reader.py 사진.png                 # 사진 한 장에서 카드 인식
  python3 card_reader.py --camera 0               # 웹캠 (번호 또는 /dev/video2 같은 경로). 같은 카드가 연속으로 인식되면 확정
  python3 card_reader.py --camera 0 --show        # 화면에 영상과 결과를 띄움 (q 로 종료)
  python3 card_reader.py --selftest               # 기준 그림을 흔들어 만든 가짜 영상으로 인식률 점검 (카메라 필요 없음)
  python3 card_reader.py --selftest 사진.png ...  # 위 점검에 더해, 주어진 사진(다른 카드 등)이 "모르는 카드"로 거절되는지 확인

다른 코드에서 쓸 때
  from card_reader import CardReader, read_card_from_camera
  r = CardReader().identify(frame_bgr)      # r.card = "card_07" 또는 None, r.confident, r.inliers, r.runner_up ...
  card = read_card_from_camera(0)           # 확정된 카드 번호 (못 읽으면 None)
  # skewer_card.py --camera 0 / --image 사진.png 은 이 결과로 바로 로봇 동작까지 이어 준다.

실제 카드를 쓸 때: 실제 카드를 똑바로 찍은 사진 20장으로 cards/card_01.png ... 를 바꾸고 cards.json 의 과일 순서도 맞춰야 한다.
  기준 그림이 카드 한 장이 화면을 꽉 채우는 정면 사진일수록 잘 맞는다. 임계값(min_inliers, margin)은 실제 카메라로 --camera 로 보면서 조정할 것.

한계 (중요)
  - 이 PC 에는 카메라가 없어 실시간 카메라 입력은 시험하지 못했다. 코드 경로(열기·읽기·연속 확인)만 작성했고, --selftest 의 가짜 영상으로만 인식 성능을 쟀다.
  - 가짜 영상은 현실의 반사·그림자·손 가림·초점 흐림을 완전히 흉내 내지 못한다. 실제 환경 인식률은 따로 확인해야 한다.
  - 카드 한 장만 화면에 있다고 가정한다 (여러 장이 겹치면 가장 잘 보이는 한 장을 고르려 한다).
"""
import argparse
import glob
import os
import sys
import time
from dataclasses import dataclass, field

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
MAX_SIDE = 1280          # 영상이 이보다 크면 줄여서 처리 (속도)
RATIO = 0.75             # Lowe ratio test
MIN_GOOD = 8             # 호모그래피를 시도할 최소 좋은 매칭 수


@dataclass
class ReadResult:
    card: str                      # 인식한 카드 이름 (확신 없으면 None)
    confident: bool
    inliers: int                   # 1등 카드의 일치 점 수
    runner_up: str = None          # 2등 카드
    runner_up_inliers: int = 0
    quad: np.ndarray = None        # 영상 속 카드의 네 모서리 (4x2, 1등 카드 기준)
    scores: dict = field(default_factory=dict)


class CardReader:
    def __init__(self, cards_dir=None, min_inliers=10, margin=1.3, contrast=0.02, ratio=RATIO):
        """min_inliers: 이 이상 일치해야 인정. margin: 1등이 2등의 몇 배 이상이어야 확신 (비슷한 카드와 헷갈림 방지).
        contrast: SIFT 특징점 검출 민감도 (낮을수록 밋밋한 곳에서도 점을 더 잡음). ratio: 매칭 엄격도 (낮을수록 엄격)."""
        self.min_inliers, self.margin, self.ratio = min_inliers, margin, ratio
        self.sift = cv2.SIFT_create(nfeatures=2500, contrastThreshold=contrast)
        self.bf = cv2.BFMatcher(cv2.NORM_L2)
        self.templates = {}
        files = sorted(glob.glob(os.path.join(cards_dir or os.path.join(HERE, "cards"), "card_[0-9][0-9]*.png")))
        if not files:
            raise FileNotFoundError("cards/card_XX_l.png 등이 없습니다. python3 make_cards.py 를 먼저 실행하세요.")
        for f in files:
            img = cv2.imread(f)
            kp, desc = self.sift.detectAndCompute(self._prep(img), None)
            self.templates[os.path.splitext(os.path.basename(f))[0]] = (img.shape[:2], kp, desc)

    @staticmethod
    def _prep(img):
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
        return cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)    # 조명 차이 완화

    def _score(self, name, kp_q, desc_q):
        (h, w), kp_t, desc_t = self.templates[name]
        if desc_t is None or desc_q is None or len(kp_q) < MIN_GOOD:
            return 0, None
        good = [m[0] for m in self.bf.knnMatch(desc_t, desc_q, k=2) if len(m) == 2 and m[0].distance < self.ratio * m[1].distance]
        if len(good) < MIN_GOOD:
            return 0, None
        src = np.float32([kp_t[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
        dst = np.float32([kp_q[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
        Hm, mask = cv2.findHomography(src, dst, cv2.RANSAC, 6.0)
        if Hm is None:
            return 0, None
        corners = np.float32([[0, 0], [w, 0], [w, h], [0, h]]).reshape(-1, 1, 2)
        quad = cv2.perspectiveTransform(corners, Hm).reshape(4, 2)
        area = cv2.contourArea(quad.astype(np.float32))
        if not cv2.isContourConvex(quad.astype(np.float32)) or area < 2000:    # 찌그러진/말도 안 되는 변환은 버린다
            return 0, None
        return int(mask.sum()), quad

    def identify(self, image):
        """BGR 영상 한 장에서 카드를 찾는다."""
        h, w = image.shape[:2]
        scale = min(1.0, MAX_SIDE / max(h, w))
        if scale < 1.0:
            image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        kp_q, desc_q = self.sift.detectAndCompute(self._prep(image), None)
        scores, quads = {}, {}
        for name in self.templates:
            scores[name], quads[name] = self._score(name, kp_q, desc_q)
        order = sorted(scores, key=scores.get, reverse=True)
        best, second = order[0], order[1]
        confident = scores[best] >= self.min_inliers and scores[best] >= self.margin * max(scores[second], 1)
        quad = quads[best] / scale if quads[best] is not None else None
        return ReadResult(card=best if confident else None, confident=confident, inliers=scores[best],
                          runner_up=second, runner_up_inliers=scores[second], quad=quad, scores=scores)


def open_camera(device):
    """번호("0") 또는 경로("/dev/video2") 로 연다. 열리지 않으면 None."""
    dev = int(device) if str(device).isdigit() else device
    backend = cv2.CAP_V4L2 if sys.platform.startswith("linux") else cv2.CAP_ANY
    cap = cv2.VideoCapture(dev, backend)
    if not cap.isOpened():
        cap.release()
        return None
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    return cap


def read_card_from_camera(device=0, hold=5, timeout=30.0, show=False, reader=None, log=print):
    """같은 카드가 hold 프레임 연속으로 확신 있게 인식되면 그 카드 이름을 돌려준다. 시간 안에 못 읽으면 None."""
    reader = reader or CardReader()
    cap = open_camera(device)
    if cap is None:
        raise RuntimeError(f"카메라를 열 수 없습니다: {device!r} (장치 번호/경로와 권한을 확인하세요)")
    streak, last, t0 = 0, None, time.monotonic()
    try:
        while time.monotonic() - t0 < timeout:
            ok, frame = cap.read()
            if not ok:
                time.sleep(0.05)
                continue
            r = reader.identify(frame)
            streak = streak + 1 if (r.card and r.card == last) else (1 if r.card else 0)
            last = r.card
            if show:
                vis = frame.copy()
                if r.quad is not None and r.card:
                    cv2.polylines(vis, [r.quad.astype(np.int32)], True, (0, 200, 0), 3)
                cv2.putText(vis, f"{r.card or '?'}  inliers {r.inliers}  ({streak}/{hold})", (20, 40),
                            cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 200, 0) if r.card else (0, 0, 255), 2)
                cv2.imshow("card_reader", vis)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
            if streak >= hold:
                log(f"카드 확정: {r.card} (일치 점 {r.inliers}, 2등 {r.runner_up} {r.runner_up_inliers})")
                return r.card
        return None
    finally:
        cap.release()
        if show:
            cv2.destroyAllWindows()


# ---------------- 자체 점검: 기준 그림을 흔들어 가짜 카메라 영상을 만들어 본다 ----------------
def _background(rng, h=720, w=1280):
    bg = rng.integers(60, 200, (h // 16, w // 16, 3), dtype=np.uint8)               # 알록달록한 책상 느낌
    bg = cv2.GaussianBlur(cv2.resize(bg, (w, h), interpolation=cv2.INTER_CUBIC), (0, 0), 6)
    grad = np.linspace(0.7, 1.15, w, dtype=np.float32)[None, :, None]
    bg = np.clip(bg * grad, 0, 255).astype(np.uint8)
    for _ in range(int(rng.integers(3, 9))):                                          # 잡동사니
        x, y, ww, hh = int(rng.integers(0, w - 80)), int(rng.integers(0, h - 80)), int(rng.integers(30, 160)), int(rng.integers(30, 160))
        cv2.rectangle(bg, (x, y), (x + ww, y + hh), tuple(int(v) for v in rng.integers(0, 255, 3)), -1)
    return bg


def make_fake_view(template, rng, h=720, w=1280):
    th, tw = template.shape[:2]
    s = rng.uniform(0.5, 0.9) * h / th                                                # 카드가 화면 높이의 50~90%
    src = np.float32([[0, 0], [tw, 0], [tw, th], [0, th]])
    ang = np.deg2rad(rng.uniform(-25, 25))
    R = np.array([[np.cos(ang), -np.sin(ang)], [np.sin(ang), np.cos(ang)]], np.float32)
    pts = (src - [tw / 2, th / 2]) * s @ R.T
    pts += rng.uniform(-0.04, 0.04, (4, 2)).astype(np.float32) * [tw * s, th * s]     # 원근(비스듬히 찍음)
    pts += [w / 2 + rng.uniform(-0.1, 0.1) * w, h / 2 + rng.uniform(-0.05, 0.05) * h]
    M = cv2.getPerspectiveTransform(src, pts.astype(np.float32))
    warped = cv2.warpPerspective(template, M, (w, h), flags=cv2.INTER_LINEAR)
    mask = cv2.warpPerspective(np.full((th, tw), 255, np.uint8), M, (w, h))[..., None] / 255.0
    out = _background(rng, h, w) * (1 - mask) + warped * mask
    out = out * rng.uniform(0.7, 1.3) + rng.uniform(-25, 25)                          # 밝기·대비
    out = cv2.GaussianBlur(out.astype(np.float32), (0, 0), rng.uniform(0.0, 1.5))     # 초점 흐림
    out = out + rng.normal(0, rng.uniform(0, 6), out.shape)                           # 센서 노이즈
    return np.clip(out, 0, 255).astype(np.uint8)


def selftest(extra_images=(), views=6, seed=0):
    reader, rng = CardReader(), np.random.default_rng(seed)
    ok = conf = total = wrong_conf = 0
    for name in reader.templates:
        tpl = cv2.imread(os.path.join(HERE, "cards", f"{name}.png"))
        hits = 0
        for _ in range(views):
            r = reader.identify(make_fake_view(tpl, rng))
            total += 1
            conf += r.confident
            if r.confident and r.card == name:
                ok += 1
                hits += 1
            elif r.confident:
                wrong_conf += 1
        print(f"  {name}: {hits}/{views} 정확")
    print(f"가짜 영상 {total}장: 정확히 맞춤 {ok} ({ok / total:.0%}), 확신 있게 틀림 {wrong_conf}, 확신 못 함(거절) {total - conf}")
    blank_fp = sum(reader.identify(_background(rng)).confident for _ in range(10))      # 카드가 없는 빈 배경
    print(f"카드 없는 빈 배경 10장: 카드가 있다고 잘못 확신한 것 {blank_fp}장")
    wrong_conf += blank_fp
    for p in extra_images:
        img = cv2.imread(p)
        if img is None:
            print(f"  {p}: 읽을 수 없음")
            continue
        r = reader.identify(img)
        print(f"  {os.path.basename(p)}: {'인식 ' + r.card if r.confident else '모르는 카드로 거절'} (일치 점 {r.inliers}, 2등 {r.runner_up_inliers})")
    return ok / total, wrong_conf


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="*", help="카드가 찍힌 사진")
    ap.add_argument("--camera", help="웹캠 번호 또는 경로")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--hold", type=int, default=5)
    a = ap.parse_args()
    if a.selftest:
        selftest(a.images)
    elif a.camera is not None:
        card = read_card_from_camera(a.camera, hold=a.hold, show=a.show)
        print(card or "카드를 읽지 못했습니다")
        sys.exit(0 if card else 1)
    elif a.images:
        reader = CardReader()
        for p in a.images:
            img = cv2.imread(p)
            if img is None:
                print(f"{p}: 사진을 읽을 수 없습니다")
                continue
            r = reader.identify(img)
            print(f"{p}: {r.card or '모르는 카드'}  (일치 점 {r.inliers}, 2등 {r.runner_up} {r.runner_up_inliers})")
    else:
        ap.print_help()
