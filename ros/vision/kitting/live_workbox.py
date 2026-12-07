#!/usr/bin/env python3
"""작업박스 재료 인식 화면 (키팅용). 카메라 영상 위에 재료 이름·상태·로봇 좌표를 계속 그린다. 팀의 live_detect.py(YOLO)와 별개다.

YOLO 가 새 박스 자리에서 포도·레몬·오렌지·수박을 놓치고 박스 밖에 오검출을 내서, 키팅이 쓰는 깊이+색 방식(workbox_vision.py ←
find_items.py, pick_item.py)으로 보여 준다. 박스 안쪽(골판지 영역)만 보므로 박스 밖 오검출이 없다.

실행 (realsense2_camera 노드가 켜져 있고, 팔이 scan_workbox_r 에 있어야 위치가 맞다. ultralytics 필요 없음):
  source /opt/ros/humble/setup.bash && export ROS_DOMAIN_ID=<카메라 노드와 같은 값>
  cd ros/vision && PYTHONNOUSERSITE=1 python3 kitting/live_workbox.py [--pose scan_workbox_r] [--every 1.0]

화면: 동그라미 색 = 상태 (초록 ok, 노랑 unsure = 색이 애매하지만 1등이 확실, 빨강 uncertain = 종류 모름).
      글자 = 재료 이름 (x, y) [mm, FR5 작업 좌표계 0, 보정 포함]. 구멍이 안 보이면 이름 앞에 ◌.
자세 지정 (2026-12-01): 팔이 저장된 자세에 없으면 --tcp=x,y,z,rx,ry,rz (pose_tool show 의 값)를 준다. 이름 대신 그 자세로 계산한다.
  팔이 멈춘 상태에서 읽은 값이어야 하고, 움직이면 다시 읽어 넣는다.  예: --kitbox --tcp=220.6,-540.6,368.7,175.8,6.7,85.1
키트박스 모드 (2026-12-01): --pose scan_kitbox_r (또는 --kitbox)로 실행하면 박스와 다섯 칸(번호, 비어 있음/재료 이름/모름)을 그린다. 칸 찾기는
  place_item.py 와 같다(kitbox_slots.py). 팔이 scan_kitbox_r 에 있어야 맞고, 박스가 안 보이면 이유를 제목에 보여 준다.
  s : 지금 화면과 목록(JSON)을 results/kitting/ 에 저장   q : 종료
모드 전환 (2026-12-02): 창을 닫지 않고 키로 바꾼다. 팔 위치는 읽지 않으므로(로봇에 접속하지 않는다) 팔을 옮긴 뒤 사용자가 누른다.
  1 : 작업박스 (--pose, 기본 scan_workbox_r)   2 : 키트박스, 내 꼬치 (--tcp2, 기본 scan_kitbox_r 값)
  3 : 키트박스, 팀원 꼬치 (--tcp3, 기본 -583.8,-618.7,296.9,-168.5,0.4,90.6)
  처음 모드는 지금까지처럼 --kitbox/--tcp/--pose 로 정한다. 전환하면 이전 모드의 결과는 버리고 새로 인식한다.

구조 (2026-12-01): 인식(깊이 5장 median + analyze, 약 1.2 초)은 백그라운드 스레드에서 돌고, 화면 루프는 새 영상이 올 때와
인식 결과가 바뀔 때만 표시 크기(1152x648)에서 가볍게 그린다. 예전에는 인식이 화면 루프 안이라 인식마다 영상이 멈췄다.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import List

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import workbox_vision as W  # noqa: E402

WINDOW = "작업박스 재료 (q 종료, s 저장, 1 작업박스 2 키트박스 3 팀원 키트박스)"
MODE_TOPIC = "/kitting/workbox_view/mode"               # 대시보드 -> 여기: "1" "2" "3" (키보드 1·2·3 과 같다)
MODE_STATE_TOPIC = "/kitting/workbox_view/mode_state"   # 여기 -> 대시보드: 지금 모드, 1 초에 한 번과 바뀔 때


def parse_mode(text: str) -> int | None:
    """토픽으로 받은 모드 글자를 키 코드로. 1·2·3 이 아니면 None (q·s 같은 다른 키는 받지 않는다)."""
    t = text.strip()
    return ord(t) if t in ("1", "2", "3") else None
STATUS_RGB = {"ok": (0, 200, 0), "unsure": (255, 200, 0), "uncertain": (255, 0, 0)}
FONT_CANDIDATES = ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                   "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf")
RADIUS_PX = 48        # 1920x1080 기준 동그라미 반지름
SHOW_SCALE = 0.6


def find_font(size: int):
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return None


def parse_tcp(text: str):
    """"x,y,z,rx,ry,rz" (mm, deg; pose_tool show 의 값) → (xyz, rpy). 틀리면 ValueError."""
    v = [float(t) for t in text.replace(" ", "").split(",")]
    if len(v) != 6:
        raise ValueError(f"--tcp 는 x,y,z,rx,ry,rz 여섯 개여야 합니다 (받은 {len(v)}개)")
    return v[:3], v[3:]


def label_of(e: dict, names_only: bool = False) -> str:
    if e.get("label"):              # 키트박스 모드: "3번 비어 있음" 같은 칸 글자
        return e["label"]
    name = W.NAMES_KO.get(e["fruit"], "?")
    return name if names_only else f"{name} ({e['x']:.0f}, {e['y']:.0f})"


def draw_entries(bgr: np.ndarray, entries: List[dict], font, header: str = "") -> np.ndarray:
    """재료마다 동그라미와 이름표를 그린다 (영상 크기 1920x1080 기준 좌표). header 는 왼쪽 위 제목."""
    img = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(img)
    if header:
        d.text((20, 14), header, fill=(255, 255, 255), font=font, stroke_width=3, stroke_fill=(0, 0, 0))
    for e in entries:
        u, v = e["px"]
        if e.get("dot"):
            d.ellipse((u - 3, v - 3, u + 3, v + 3), fill=(255, 0, 0))
            continue
        rgb = STATUS_RGB.get(e["status"], (255, 255, 255))
        d.ellipse((u - RADIUS_PX, v - RADIUS_PX, u + RADIUS_PX, v + RADIUS_PX), outline=rgb, width=5)
        text = label_of(e)
        if font is not None:
            d.text((u - RADIUS_PX, max(0, v - RADIUS_PX - 44)), text, fill=rgb, font=font, stroke_width=3, stroke_fill=(0, 0, 0))
        else:
            d.text((u - RADIUS_PX, max(0, v - RADIUS_PX - 20)), text, fill=rgb)
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


class Recognizer(threading.Thread):
    """work() 를 every 초 간격으로 계속 돌리는 백그라운드 스레드. 화면 루프는 latest() 로 결과만 읽는다 (Lock 하나)."""

    def __init__(self, work, every: float):
        super().__init__(daemon=True)
        self._work, self._every = work, every
        self._lock = threading.Lock()
        self._res, self._ver = None, 0
        self._stop = threading.Event()

    def run(self) -> None:
        while not self._stop.is_set():
            t0 = time.monotonic()
            res = self._work()
            if res is not None:
                with self._lock:
                    self._res, self._ver = res, self._ver + 1
            self._stop.wait(max(0.05, self._every - (time.monotonic() - t0)))

    def latest(self):
        with self._lock:
            return self._ver, self._res

    def stop(self) -> None:
        self._stop.set()


class Tracker:
    """인식 결과의 원을 영상이 움직여도 재료에 붙어 따라가게 한다 (광학 흐름, 1/4 크기 흑백).
    인식은 약 1 초 전 프레임에서 한 것이라, 결과가 오면 그 프레임부터 지금 프레임까지 쌓아 둔 프레임을 차례로 따라가 따라잡는다.
    팔이 움직이는 동안 원이 영상에서 밀려 보이던 것(2026-12-01)을 없앤다. 로봇 위치는 쓰지 않는다 (재료 좌표는 인식 때 값 그대로)."""
    SCALE = 4                      # 1080p 좌표 → 1/4 크기 흑백 (480x270)

    def __init__(self, keep: int = 40):
        self.frames = []           # [(영상 객체, 흑백)] 오래된 것부터
        self.keep = keep
        self.entries: List[dict] = []
        self.pts = np.zeros((0, 1, 2), np.float32)
        self.lost = np.zeros(0, int)    # 흐름이 연달아 끊긴 횟수
        self._last = -1            # 마지막으로 따라간 프레임의 번호

    @staticmethod
    def gray_of(frame_bgr: np.ndarray) -> np.ndarray:
        return cv2.cvtColor(cv2.resize(frame_bgr, (480, 270), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)

    def add_frame(self, token, gray: np.ndarray) -> None:
        self.frames.append((token, gray))
        if len(self.frames) > self.keep:
            del self.frames[0]
            self._last -= 1
        self._advance()

    def reset(self, src_token, entries: List[dict]) -> None:
        """새 인식 결과(src_token 프레임에서 잰 것)로 바꾸고 지금 프레임까지 따라잡는다."""
        self.entries = [dict(e, px=list(e["px"])) for e in entries]
        self.pts = (np.array([[e["px"]] for e in entries], np.float32).reshape(-1, 1, 2) / self.SCALE) if entries else np.zeros((0, 1, 2), np.float32)
        self.lost = np.zeros(len(entries), int)
        idx = next((i for i, (t, _) in enumerate(self.frames) if t is src_token), None)
        self._last = idx if idx is not None else len(self.frames) - 1       # 그 프레임이 이미 밀려났으면 따라잡기 없이 지금 것으로
        self._advance()

    def _drop_gone(self) -> None:
        """흐름이 3번 연달아 끊겼거나 화면 밖으로 나간 재료는 뺀다 (가까이 가면 가장자리로 나가는 재료가 생긴다)."""
        p = self.pts.reshape(-1, 2)
        h, w = self.frames[-1][1].shape[:2]
        keep = (self.lost < 3) & (p[:, 0] > -8) & (p[:, 0] < w + 8) & (p[:, 1] > -8) & (p[:, 1] < h + 8) if len(p) else np.zeros(0, bool)
        if len(p) and not keep.all():
            self.entries = [e for e, k in zip(self.entries, keep) if k]
            self.pts, self.lost = self.pts[keep], self.lost[keep]

    def _advance(self) -> None:
        while self._last < len(self.frames) - 1:
            if len(self.pts) and self._last >= 0:
                prev, nxt = self.frames[self._last][1], self.frames[self._last + 1][1]
                new, st, err = cv2.calcOpticalFlowPyrLK(prev, nxt, self.pts, None, winSize=(21, 21), maxLevel=3,
                                                         criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, 0.03))
                ok = (st.reshape(-1) == 1) & (np.linalg.norm((new - self.pts).reshape(-1, 2), axis=1) < 60)   # 한 프레임에 60 px(1/4 크기) 넘게 가면 잘못 따라간 것
                self.pts = np.where(ok.reshape(-1, 1, 1), new, self.pts).astype(np.float32)
                self.lost = np.where(ok, 0, self.lost + 1)
                self._drop_gone()
            self._last += 1
        for e, p in zip(self.entries, self.pts.reshape(-1, 2)):
            e["px"] = [float(p[0] * self.SCALE), float(p[1] * self.SCALE)]


TCP2_DEFAULT = "486.6,-711.4,431.5,-152.5,15.5,-174.2"      # 2번 키: scan_kitbox_r 에서 읽은 값 (2026-12-02)
TCP3_DEFAULT = "-583.8,-618.7,296.9,-168.5,0.4,90.6"        # 3번 키: 팀원 꼬치 작업의 키트박스 보는 자세
KITBOX_EVERY_S = 0.1    # 키트박스 모드 인식 간격 (YOLO 0.01 초 + 칸 판정이라 가볍다. 박스 맞춤은 캐시)
KITBOX_HOLD_S = 3.0     # 키트박스 모드에서 박스를 못 찾을 때 이전 결과를 붙잡는 시간 (작업박스 15 초는 가까이 갈 때의 깊이 실패용이라 길다)
HOLD_S = 15.0       # 인식이 실패(너무 가까움 등)해도 마지막 결과를 이 시간 동안 따라가며 보여 준다


def apply_result(tracker: "Tracker", res, now: float, last_ok: float, hold_s: float = HOLD_S):
    """새 인식 결과 res = (entries, corr, note, c_big, src) 를 따라가기에 반영한다. (last_ok, 유지 중인지) 를 돌려준다.
    결과가 있으면 그것으로 바꾼다. 아무것도 못 찾았는데 이유(note)가 있으면(골판지가 안 보임·너무 가까움) 이전 결과를 hold_s 동안 유지한다.
    재료가 정말 없을 때(이유 없음)는 비운다. 가까이 가면 깊이가 거의 없고 골판지 색이 달라져 인식이 실패하는데(2026-12-01),
    그때도 멀리서 인식한 재료의 이름표가 재료를 따라가게 한다."""
    entries, note = res[0], res[2]
    if entries or not note:
        tracker.reset(res[4], entries)
        return now, False
    if tracker.entries and now - last_ok <= hold_s:
        return last_ok, True
    tracker.reset(res[4], [])
    return last_ok, False


def median_depth(frames: List[np.ndarray]) -> np.ndarray:
    """깊이 여러 장의 픽셀별 median (0 = 값 없음은 뺀다). np.nanmedian 은 1080p 5장에 약 0.5 초라, 정렬해서 가운데 값을 고른다.
    유효한 값이 짝수 개면 아래쪽 가운데 값을 쓴다 (nanmedian 은 두 가운데 값의 평균, 차이는 몇 mm 이하)."""
    st = np.sort(np.where(np.stack(frames) == 0, np.uint16(65535), np.stack(frames)), axis=0)
    n = (st != 65535).sum(0)
    mid = np.take_along_axis(st, np.clip((n - 1) // 2, 0, len(frames) - 1)[None], 0)[0]
    return np.where(n == 0, 0, mid).astype(np.uint16)


def make_overlay(entries: List[dict], header: str, font, size=(1152, 648), full=(1920, 1080), names_only: bool = False,
                 outline=None):
    """원, 이름표, 제목을 투명 오버레이로 한 번 그려 둔다 (인식 결과가 바뀔 때만). 좌표는 full(1080p) 기준 → size 로 줄인다.
    돌려주는 것: (칠할 픽셀 인덱스, 그 자리의 BGR, 그 자리의 알파 0~1). 프레임마다 이 픽셀만 덮어쓴다."""
    w, h = size
    k = w / full[0]
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if header:
        d.text((int(20 * k), int(14 * k)), header, fill=(255, 255, 255, 255), font=font, stroke_width=2, stroke_fill=(0, 0, 0, 255))
    for u, v in (outline or []):                       # 키트박스 모델 점선 (따라가지 않고 인식 때마다 새로 그린다)
        d.ellipse((u * k - 1.5, v * k - 1.5, u * k + 1.5, v * k + 1.5), fill=(255, 0, 0, 255))
    for e in entries:
        u, v = e["px"][0] * k, e["px"][1] * k
        if e.get("dot"):                                 # 키트박스 모델 빨간 점선의 한 점 (영상 흐름으로 따라간다)
            d.ellipse((u - 1.5, v - 1.5, u + 1.5, v + 1.5), fill=(255, 0, 0, 255))
            continue
        r = RADIUS_PX * k
        rgb = STATUS_RGB.get(e["status"], (255, 255, 255)) + (255,)
        d.ellipse((u - r, v - r, u + r, v + r), outline=rgb, width=3)
        text = label_of(e, names_only)
        if font is not None and e.get("slot"):          # 칸이 촘촘해서 글자가 겹치지 않게 칸 번호가 홀수면 원 위, 짝수면 원 아래에 쓴다
            ty = v - r - 30 if e["slot"] % 2 else v + r + 2
            d.text((u - r, max(0, ty)), text, fill=rgb, font=font, stroke_width=2, stroke_fill=(0, 0, 0, 255))
        elif font is not None:
            d.text((u - r, max(0, v - r - 30)), text, fill=rgb, font=font, stroke_width=2, stroke_fill=(0, 0, 0, 255))
        else:
            d.text((u - r, max(0, v - r - 14)), text, fill=rgb)
    arr = np.array(img)
    idx = np.nonzero(arr[..., 3])
    bgr = arr[..., [2, 1, 0]][idx].astype(np.float32)
    alpha = (arr[..., 3][idx].astype(np.float32) / 255.0)[:, None]
    return idx, bgr, alpha


def compose(frame_bgr: np.ndarray, overlay, size=(1152, 648)) -> np.ndarray:
    """영상 프레임을 표시 크기로 줄이고 오버레이 픽셀만 덮는다."""
    shown = cv2.resize(frame_bgr, size, interpolation=cv2.INTER_AREA)
    idx, bgr, alpha = overlay
    if len(idx[0]):
        shown[idx] = (bgr * alpha + shown[idx].astype(np.float32) * (1.0 - alpha)).astype(np.uint8)
    return shown


def encode_for_dashboard(shown: np.ndarray, width: int, quality: int) -> bytes:
    """합성이 끝난 화면(글자·동그라미 포함)을 가로 width 로 줄여 JPEG 바이트로 만든다. 이미 작으면 키우지 않는다."""
    h, w = shown.shape[:2]
    if w > width:
        shown = cv2.resize(shown, (width, round(h * width / w)), interpolation=cv2.INTER_AREA)
    ok, enc = cv2.imencode(".jpg", shown, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError("JPEG 로 만들지 못했습니다")
    return enc.tobytes()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pose", default=W.POSE, help="찍는 자세 이름 (taught_poses.csv)")
    ap.add_argument("--every", type=float, default=None, help="인식을 다시 하는 간격 [초] (그림은 영상마다 새로 그린다). 기본: 작업박스 1.0, 키트박스 0.1")
    ap.add_argument("--tcp", help="찍는 순간의 TCP 'x,y,z,rx,ry,rz' (mm, deg, pose_tool show 의 값). 주면 --pose 이름 대신 이 자세로 계산한다. "
                                  "팔이 저장된 자세에 없을 때 쓴다. 팔이 멈춘 상태에서 읽은 값이어야 맞고, 움직이면 다시 읽어 넣는다. "
                                  "음수로 시작하면 --tcp=-12,... 로 쓴다")
    ap.add_argument("--tcp2", default=TCP2_DEFAULT, help="2번 키(키트박스, 내 꼬치)의 TCP 'x,y,z,rx,ry,rz'. 음수로 시작하면 --tcp2=-1,... 로 쓴다")
    ap.add_argument("--tcp3", default=TCP3_DEFAULT, help="3번 키(키트박스, 팀원 꼬치)의 TCP 'x,y,z,rx,ry,rz'. 음수로 시작하면 --tcp3=-1,... 로 쓴다")
    ap.add_argument("--kitbox", action="store_true", help="키트박스 모드 (--pose 이름에 kitbox 가 들어 있으면 자동). --tcp 로 자세를 줄 때 이걸 쓴다")
    ap.add_argument("--no-yolo", action="store_true", help="키트박스 모드에서 팀 YOLO(runs/fruit10_v2)를 쓰지 않는다 (색 판정만)")
    ap.add_argument("--names-only", action="store_true",
                    help="재료 이름만 표시하고 로봇 좌표(x, y)는 숨긴다. 좌표는 팔이 --pose 자세에 있을 때만 맞으니, 팔을 움직이는 동안 쓰기 좋다")
    ap.add_argument("--no-arm-watch", action="store_true",
                    help="키트박스 모드에서 실제 팔 위치를 읽지 않는다 (예전처럼 팔이 늘 그 자세에 있다고 가정). 기본은 상주 서버(fr5_server)가 "
                         "켜져 있으면 0.5 초마다 TCP 를 읽어, 팔이 그 자세에 멈춰 있을 때만 칸을 맞춘다 (kitting/arm_watch.py)")
    ap.add_argument("--publish", metavar="TOPIC", help="이 화면(인식 결과를 그린 영상)을 sensor_msgs/CompressedImage(JPEG)로 이 토픽에 내보낸다. 대시보드용. 예: /kitting/workbox_view/compressed")
    ap.add_argument("--publish-width", type=int, default=960, help="내보내는 영상의 가로 크기 [px] (비율 유지)")
    ap.add_argument("--publish-hz", type=float, default=10.0, help="내보내는 초당 최대 장수")
    ap.add_argument("--publish-quality", type=int, default=70, help="내보내는 JPEG 품질 (1~100)")
    a = ap.parse_args()
    try:
        tcp = parse_tcp(a.tcp) if a.tcp else None
        tcp2, tcp3 = parse_tcp(a.tcp2), parse_tcp(a.tcp3)
    except ValueError as e:
        ap.error(str(e))

    import rclpy
    from camera_stream import CameraStream
    import find_items as F
    from settings import VisionSettings
    settings = VisionSettings.from_env()
    font = find_font(34)
    font_small = find_font(21)      # 표시 크기(0.6배)에서 바로 그리는 글자
    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WINDOW, 1152, 648)
    rclpy.init()
    s = CameraStream(settings, buffer_size=5)
    publish = None                                               # --publish 이면 화면을 그릴 때마다 (최대 --publish-hz) 보낸다
    if a.publish:
        from rclpy.qos import qos_profile_sensor_data
        from sensor_msgs.msg import CompressedImage
        pub = s.create_publisher(CompressedImage, a.publish, qos_profile_sensor_data)
        pub_state = {"last": 0.0}

        def publish(img: np.ndarray) -> None:
            now = time.time()
            if now - pub_state["last"] < 1.0 / a.publish_hz:
                return
            pub_state["last"] = now
            msg = CompressedImage()
            msg.header.stamp = s.get_clock().now().to_msg()
            msg.format = "jpeg"
            msg.data = encode_for_dashboard(img, a.publish_width, a.publish_quality)
            pub.publish(msg)
    asked: list[int] = []                                        # 토픽으로 받은 모드 (키 코드). 화면 루프에서 키보드처럼 처리한다
    mode_pub = None
    if a.publish:
        from std_msgs.msg import String
        mode_pub = s.create_publisher(String, MODE_STATE_TOPIC, 1)

        def on_mode(msg) -> None:
            k = parse_mode(msg.data)
            if k is not None:
                asked.append(k)
        s.create_subscription(String, MODE_TOPIC, on_mode, 1)
    state = {"entries": [], "corr": {}, "note": "", "outline": []}
    kitbox = a.kitbox or "kitbox" in a.pose                      # 키트박스 모드: 박스와 다섯 칸, 칸 안 재료 이름 (kitbox_view.py)
    every = a.every if a.every is not None else (KITBOX_EVERY_S if kitbox else 1.0)
    hold_s = KITBOX_HOLD_S if kitbox else HOLD_S
    seen = {"src": None}
    yolo = None
    if kitbox and not a.no_yolo:
        import kitbox_view as KV0
        yolo, why = KV0.load_yolo()
        print("YOLO 켜짐" if yolo is not None else f"YOLO 못 켬 ({why}) → 색 판정만 합니다")
    pose = a.pose
    work_pose = a.pose if not kitbox else W.POSE                 # 1번 키가 돌아갈 작업박스 자세 이름
    tag = ""                                                     # 화면 제목 앞에 붙는 모드 이름 ("[2 키트박스] ")
    det3 = False                                                 # 3번 모드: detect_view 방식 YOLO + 색 검증 화면 (detect_mode.py)
    import detect_mode
    det = detect_mode.Detector()
    mode_gen = 0                                                 # 모드를 바꿀 때마다 1 씩 커진다. 이전 모드의 인식 결과를 걸러낸다
    yolo_tried = kitbox
    kv_used = kitbox
    watch = None                                                 # 실제 팔 위치 (상주 서버로 읽음, kitting/arm_watch.py). 키트박스 모드에서만 목표를 준다
    if not a.no_arm_watch:
        import arm_watch
        watch = arm_watch.ArmWatch()
        watch.start()

    def watch_target(on: bool, tp, ps) -> None:
        """감시할 자세: 키트박스 모드이면 칸을 계산하는 자세(--tcp 값 또는 저장된 자세 이름), 아니면 보지 않는다."""
        if watch is None:
            return
        target = None
        if on:
            try:
                from taught_poses import TaughtPoses
                target = tuple(tp) if tp is not None else TaughtPoses(settings.pose_file).tcp(ps)
            except (KeyError, OSError) as e:
                print(f"[팔 위치] 감시할 자세를 모름 ({e}) → 예전처럼 가정한 자세로 맞춥니다")
        watch.set_target(target)

    MODES = {ord("1"): ("1 작업박스", False, None, work_pose), ord("2"): ("2 키트박스", True, tcp2, "scan_kitbox_r"),
             ord("3"): ("3 팀원 키트박스", True, tcp3, "scan_kitbox_r")}

    def work():
        """인식 한 번 (스레드). 깊이 5장 median 과 analyze 가 합쳐 약 1.2 초라 화면 루프에서 떼어 냈다."""
        gen, kb, tp, ps = mode_gen, kitbox, tcp, pose      # 인식하는 동안 모드가 바뀌어도 이 모드의 값으로 끝낸다
        src = s.color                        # 이 영상 객체를 따라가기(Tracker)가 알아본다
        if det3:
            frames = s.recent_depth(5)
            if src is None or not frames:
                return None
            try:
                return gen, (det.detect(src.copy(), median_depth(frames)), "")
            except (RuntimeError, OSError, ValueError) as e:
                return gen, ([], str(e)[:70])
        if kb:                           # 깊이를 쓰지 않는다 (칸 찾기는 컬러 경계선)
            if src is None or src is seen["src"]:     # 같은 카메라 프레임은 다시 인식하지 않는다 (6 fps)
                return None
            seen["src"] = src
            if watch is not None and watch.state in ("moving", "away"):     # 팔이 칸을 계산하는 자세에 멈춰 있지 않다: 맞추지 않는다
                return gen, ([], {}, watch.note(ps), None, src)
            color = src.copy()
            try:
                import kitbox_view as KV
                c_big = cv2.resize(color, (settings.color_width, settings.color_height)) if color.shape[1] != settings.color_width else color
                dets, extra, note = KV.kitbox_work(c_big, ps, tp, yolo, src)
                return gen, (dets, extra, note, c_big, src)
            except (RuntimeError, SystemExit) as e:
                return gen, ([], {}, str(e)[:70], None, src)
        frames = s.recent_depth(5)
        if src is None or not frames:
            return None
        color = src.copy()
        depth = median_depth(frames)
        try:
            c_big, d_big = F.to_working_size(color, depth, (settings.color_width, settings.color_height))
            entries, corr = W.analyze(c_big, d_big, ps, tcp=tp)
            return gen, (entries, corr, "", c_big, src)
        except (RuntimeError, SystemExit) as e:     # 골판지가 안 보임(자세가 다름) 등: 이전 결과를 지우고 이유를 보여 준다
            return gen, ([], {}, str(e)[:70], None, src)

    try:
        deadline = time.time() + 10
        while not s.has_frames():
            if time.time() > deadline:
                raise SystemExit("카메라 영상이 안 옵니다. realsense2_camera 노드와 ROS_DOMAIN_ID 를 확인하세요.")
            s.spin_once(0.1)
        rec = Recognizer(work, every)
        rec.start()
        watch_target(kitbox and not det3, tcp, pose)
        arm_changes = watch.changes if watch is not None else 0
        tracker = Tracker()
        kl = None
        remembered = None
        if kitbox:
            import kitbox_view as KV2
            kl = KV2.KitboxLive(Tracker)               # 칸·빨간 선·YOLO 검출을 영상 흐름으로 따라간다 (TCP 에 의존하지 않는다)
        last_color, last_ver, overlay, shown, last_print, head, last_ok = None, -1, None, None, 0.0, "", 0.0
        disp = []
        mode_now, mode_sent = "2" if kitbox else "1", 0.0
        while True:
            if mode_pub is not None and time.time() - mode_sent > 1.0:
                mode_sent = time.time()
                mode_pub.publish(String(data=mode_now))
            s.spin_once(0.03)
            if watch is not None and kl is not None and watch.changes != arm_changes:
                arm_changes = watch.changes          # 팔이 그 자세를 떠났거나 돌아왔다: 따라가던 칸·맞춤 캐시를 버리고 처음부터 맞춘다
                import kitbox_view as KV4
                KV4.reset_fit_cache()
                remembered = kl.good or remembered   # 그 자세에서 마지막으로 잘 맞은 박스 (재료가 들어가면 새 맞춤이 기준을 못 넘는다)
                kl = KV4.KitboxLive(Tracker)
                if watch.state == "at" and remembered is not None:
                    kl.restore(remembered)
                mode_gen += 1
                seen["src"] = None
                print(f"[팔 위치] {'자세에 도착: 칸을 새로 맞춥니다' if watch.state == 'at' else watch.note(pose)}")
            if kl is not None:
                kl.arm_at = watch is not None and watch.state == "at"
            color = s.color
            new_frame = color is not None and color is not last_color
            if new_frame:
                (kl or tracker).add_frame(color, Tracker.gray_of(color))     # 따라가기: 지금 프레임까지 원을 옮긴다
            ver, res = rec.latest()
            if res is not None and res[0] != mode_gen:         # 이전 모드에서 시작한 인식 결과는 버린다
                res = None
            elif res is not None:
                res = res[1]
            new_result = ver != last_ver and res is not None
            if det3:
                if color is not None and (new_frame or new_result):
                    last_color, last_ver = color, ver
                    found, note = res if res is not None else ([], "YOLO 준비 중")
                    state["entries"] = [{"fruit": f["fruit"], "status": f["status"]} for f in found]
                    state["note"] = note
                    shown = detect_mode.draw(color, found, tag + "YOLO + 색 검증" + (f"  [{note}]" if note else ""), font)
                    cv2.imshow(WINDOW, shown)
                    if publish is not None:
                        publish(shown)
            elif new_result and res is not None and kl is not None:
                kl.on_result(res)
                state["note"] = res[2]
                last_ver = ver
            elif new_result and res is not None:
                last_ok, holding = apply_result(tracker, res, time.time(), last_ok, hold_s)       # 인식한 프레임부터 지금 프레임까지 따라잡는다
                if not holding:
                    state["entries"], state["corr"] = res[0], res[1]
                    state["outline"] = res[1].get("outline", []) if kitbox else []
                state["note"] = res[2]
                where = "TCP 지정" if tcp else pose
                n_slot = sum(1 for e in tracker.entries if e.get("slot"))
                head = (f"{where}  키트박스 " + (f"칸 {n_slot}개" if n_slot else "못 찾음")
                        + (f"  재료 {len(tracker.entries) - n_slot}개 (칸 밖)" if len(tracker.entries) > n_slot else "")
                        + ("  +YOLO" if yolo is not None else "") if kitbox else f"{where}  재료 {len(tracker.entries)}개") \
                    + ("  (추적 중)" if holding else "") \
                    + (f"  [{state['note']}]" if state["note"] else "") + ("" if not a.names_only else "  (이름만)")
                last_ver = ver
            if not det3 and color is not None and (new_frame or new_result):
                last_color = color
                if kl is not None:
                    if res is not None:
                        disp = kl.entries(color)
                        head = kl.header("TCP 지정" if tcp else pose, yolo is not None, disp)
                        state["entries"] = [e for e in disp if not e.get("dot")]
                        shown = compose(color, make_overlay(disp, tag + head, font_small, names_only=a.names_only))
                    else:
                        shown = cv2.resize(color, (1152, 648), interpolation=cv2.INTER_AREA)
                elif tracker.entries or head:
                    overlay = make_overlay(tracker.entries, tag + head, font_small, names_only=a.names_only, outline=state["outline"])
                    shown = compose(color, overlay)
                else:                                                         # 첫 인식 전: 영상만
                    shown = cv2.resize(color, (1152, 648), interpolation=cv2.INTER_AREA)
                cv2.imshow(WINDOW, shown)
                if publish is not None:
                    publish(shown)
            if time.time() - last_print > 1.0:
                last_print = time.time()
                print(" | ".join(f"{e['fruit'] or '?'}({e['status']})" for e in state["entries"]) or f"(검출 없음) {state['note']}")
            key = cv2.waitKey(5) & 0xFF
            if key == ord("q"):
                break
            if key not in MODES and asked:                      # 대시보드 버튼: 마지막에 누른 것만
                key = asked[-1]
                asked.clear()
            if key in MODES:
                mode_now, mode_sent = chr(key), 0.0
            if key in MODES and not (MODES[key][1] == kitbox and MODES[key][2] == tcp and MODES[key][3] == pose and tag):
                name, kitbox, tcp, pose = MODES[key]
                det3 = key == ord("3")
                if det3:
                    kitbox = False                       # 칸 인식 대신 detect_mode 가 그린다
                tag = f"[{name}] "
                mode_gen += 1
                seen["src"] = None
                every = KITBOX_EVERY_S if kitbox or det3 else 1.0
                hold_s = KITBOX_HOLD_S if kitbox else HOLD_S
                rec._every = every
                tracker = Tracker()
                kl = None
                if kitbox:
                    import kitbox_view as KV3
                    kv_used = True
                    if yolo is None and not yolo_tried and not a.no_yolo:
                        yolo_tried = True
                        yolo, why = KV3.load_yolo()
                        print("YOLO 켜짐" if yolo is not None else f"YOLO 못 켬 ({why}) → 색 판정만 합니다")
                    KV3.reset_fit_cache()                 # 2026-12-03: 캐시에 남은 엉뚱한 맞춤을 새 추적이 처음 박스로 받던 것
                    kl = KV3.KitboxLive(Tracker)
                remembered = None                         # 모드를 바꾸면 기억한 박스도 버린다 (손으로 처음부터 다시 맞추는 방법)
                watch_target(kitbox and not det3, tcp, pose)
                if watch is not None:
                    arm_changes = watch.changes
                state["entries"], state["corr"], state["note"], state["outline"] = [], {}, "", []
                disp, head, overlay, last_ok = [], "", None, 0.0
                shown = cv2.resize(color, (1152, 648), interpolation=cv2.INTER_AREA) if color is not None else shown
                if shown is not None:
                    cv2.imshow(WINDOW, shown)
                print(f"모드 전환: {name}  (자세 {'TCP 지정' if tcp else pose})")
            if key == ord("s") and det3 and shown is not None:
                out = settings.results_dir / "kitting"
                out.mkdir(parents=True, exist_ok=True)
                path = out / time.strftime("live_workbox_%Y%m%d_%H%M%S.jpg")
                cv2.imwrite(str(path), shown)
                print("저장", path)
            elif key == ord("s") and res is not None:
                out = settings.results_dir / "kitting"
                out.mkdir(parents=True, exist_ok=True)
                stem = out / time.strftime("live_workbox_%Y%m%d_%H%M%S")
                big = cv2.resize(color, (settings.color_width, settings.color_height)) if kl is not None else \
                    (res[3] if len(res) > 3 and res[3] is not None else cv2.resize(color, (settings.color_width, settings.color_height)))
                full = draw_entries(big, disp if kl is not None else state["entries"], font, head or f"{pose}  재료 {len(state['entries'])}개")
                cv2.imwrite(str(stem.with_suffix(".jpg")), full)
                stem.with_suffix(".json").write_text(json.dumps({"pose": pose, "correction": state["corr"], "items": state["entries"]},
                                                                 ensure_ascii=False, indent=1))
                print("저장", stem.with_suffix(".jpg"))
    finally:
        try:
            rec.stop()
        except NameError:
            pass
        if watch is not None:
            watch.stop()
        if "det" in locals():
            det.close()
        if kv_used:
            import kitbox_view as KV1
            KV1.shutdown()
        cv2.destroyAllWindows()
        s.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
