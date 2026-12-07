#!/usr/bin/env python3
"""webcam_view.py 가 써 두는 최신 웹캠 사진을 대시보드용 압축 영상 토픽으로 내보낸다.

웹캠 장치는 webcam_view.py 하나만 열고, 여기서는 파일만 읽는다 (꼬챙이 삽입 도구와 장치를 다투지 않게).
파일에는 표시가 없으므로 webcam_view.py 창과 같은 표시(꼬챙이 끝·막대 방향·과일 구멍)를 여기서 그려 보낸다.
새 사진이 없으면 보내지 않으므로, webcam_view.py 가 꺼지면 대시보드 칸은 끊김으로 바뀐다.

  python3 webcam_publish.py          # ROS 환경을 불러온 셸, 카메라 PC 도메인(87)
설정은 환경 변수: FR5_WEBCAM_FRAME, FR5_WEBCAM_MARKS (둘 다 webcam_view.py 와 같게), FR5_WEBCAM_TOPIC
"""
import os
import sys
import time

import cv2
import rclpy
from sensor_msgs.msg import CompressedImage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from webcam_view import make_marker  # noqa: E402

FRAME = os.environ.get("FR5_WEBCAM_FRAME") or "/tmp/glr_webcam_latest.jpg"
TOPIC = os.environ.get("FR5_WEBCAM_TOPIC") or "/kitting/webcam/compressed"
WIDTH = 960
QUALITY = 70
VIEW = FRAME + ".view.jpg"   # webcam_view.py 가 대시보드용으로 더 자주 쓰는 사진. 없으면 FRAME
PERIOD_S = 0.02         # 파일을 확인하는 간격
MAX_AGE_S = 2.0         # 이보다 오래된 파일은 지난 실행의 것으로 보고 보내지 않는다


def main() -> None:
    rclpy.init()
    node = rclpy.create_node("webcam_publish")
    publisher = node.create_publisher(CompressedImage, TOPIC, 1)
    sent = 0.0
    marker = make_marker()

    def tick() -> None:
        nonlocal sent
        source = VIEW if os.path.exists(VIEW) and time.time() - os.path.getmtime(VIEW) <= MAX_AGE_S else FRAME
        try:
            changed = os.path.getmtime(source)
        except OSError:
            return
        if changed == sent or time.time() - changed > MAX_AGE_S:
            return
        image = cv2.imread(source)
        if image is None:
            return
        if marker:
            image = marker.draw(image)      # 표시 좌표는 원본 해상도 기준이라 줄이기 전에 그린다
        h, w = image.shape[:2]
        if w > WIDTH:
            image = cv2.resize(image, (WIDTH, round(h * WIDTH / w)), interpolation=cv2.INTER_AREA)
        ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, QUALITY])
        if not ok:
            return
        msg = CompressedImage()
        msg.header.stamp = node.get_clock().now().to_msg()
        msg.format = "jpeg"
        msg.data = encoded.tobytes()
        publisher.publish(msg)
        sent = changed

    node.create_timer(PERIOD_S, tick)
    node.get_logger().info(f"{FRAME} -> {TOPIC}")
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
