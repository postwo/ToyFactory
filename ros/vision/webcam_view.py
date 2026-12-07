#!/usr/bin/env python3
"""PC 에 꽂은 고정 웹캠 보기 창. 최신 화면을 파일로도 써서 insert_tool 이 창을 켠 채 읽게 한다.

창에는 꼬챙이 막대 끝과 과일 구멍 중심을 빨간 점으로 그린다 (webcam_marks.py). 저장 파일에는 넣지 않는다.

  python3 webcam_view.py            # q 또는 창 닫기로 종료
설정은 환경 변수: FR5_WEBCAM_DEVICE, FR5_WEBCAM_FRAME (insert_recipes.yaml 의 camera.frame_file 과 같게),
FR5_WEBCAM_FOCUS (자동 초점은 끄고 이 값으로 고정한다), FR5_WEBCAM_MARKS (0 이면 표시를 끄고, side 면 옆보기 배치 표시),
FR5_WEBCAM_HEADLESS (1 이면 창을 띄우지 않고 파일만 쓴다. 백그라운드·원격 실행용. 끝낼 때는 프로세스를 종료한다).
창 모드에서는 창이 보이지 않으면(닫히거나 화면이 잠겨 만들어지지 않으면) 끝난다. 그래서 백그라운드로 켜면 바로 끝날 수 있다 (2026-12-02).
"""
import os
import sys
import time

import cv2

from webcam_marks import Marker

DEVICE = os.environ.get("FR5_WEBCAM_DEVICE") or "/dev/v4l/by-id/usb-VNV_ABKO_APC930_QHD_WEBCAM-video-index0"
FRAME = os.environ.get("FR5_WEBCAM_FRAME") or "/tmp/glr_webcam_latest.jpg"
FOCUS = int(os.environ.get("FR5_WEBCAM_FOCUS") or 52)
TITLE = "webcam (q: quit)"
SAVE_PERIOD_S = 0.2     # 삽입 도구가 읽는 사진의 저장 간격 (검출이 이 간격에 맞춰 있어 바꾸지 않는다)
VIEW = FRAME + ".view.jpg"   # 대시보드용 사진 (webcam_publish.py 가 읽는다). 더 자주 써서 화면이 끊기지 않게
VIEW_PERIOD_S = 1 / 15
VIEW_QUALITY = 80
MARKS = os.environ.get("FR5_WEBCAM_MARKS") or "1"   # 0 끔, side 옆보기 배치(side_view/config.yaml)
HEADLESS = os.environ.get("FR5_WEBCAM_HEADLESS") == "1"


def make_marker():
    if MARKS == "0":
        return None
    if MARKS == "side":
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "side_view"))
        from marks import SideMarker
        return SideMarker()
    return Marker()


def main() -> None:
    cap = cv2.VideoCapture(DEVICE, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    if not cap.isOpened():
        sys.exit(f"웹캠을 열지 못했습니다: {DEVICE}")
    if not (cap.set(cv2.CAP_PROP_AUTOFOCUS, 0) and cap.set(cv2.CAP_PROP_FOCUS, FOCUS)):
        sys.exit("웹캠 초점을 고정하지 못했습니다")
    if not HEADLESS:
        cv2.namedWindow(TITLE, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(TITLE, 960, 540)
    saved_at = viewed_at = 0.0
    marker = None if HEADLESS else make_marker()
    while True:
        ok, frame = cap.read()
        if not ok:
            sys.exit("웹캠 영상을 읽지 못했습니다")
        if time.time() - saved_at > SAVE_PERIOD_S:
            saved_at = time.time()
            cv2.imwrite(FRAME + ".tmp.jpg", frame)
            os.replace(FRAME + ".tmp.jpg", FRAME)   # 읽는 쪽이 반쯤 쓴 파일을 보지 않게
        if time.time() - viewed_at >= VIEW_PERIOD_S - 0.005:
            viewed_at = time.time()
            cv2.imwrite(VIEW + ".tmp.jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, VIEW_QUALITY])
            os.replace(VIEW + ".tmp.jpg", VIEW)
        if HEADLESS:
            continue
        cv2.imshow(TITLE, marker.draw(frame) if marker else frame)
        if cv2.waitKey(1) & 0xFF == ord("q") or cv2.getWindowProperty(TITLE, cv2.WND_PROP_VISIBLE) == 0:   # 이 OpenCV 는 조회가 -1(미지원)이라 < 1 이면 바로 끝난다
            break
    cap.release()


if __name__ == "__main__":
    main()
