#!/usr/bin/env python3
"""카드를 읽어 꼬치 순서를 정하고, 실행할 skewer_tool 명령을 알려 준다. 로봇은 움직이지 않는다.

카드 인식과 확정 규칙은 팀의 것을 그대로 쓴다: cards/card_id.py (CardIdentifier),
src/glr_card_reader/glr_card_reader/logic.py (Vote, confidence, order_fields).
과일별로 가르친 자세가 있는지는 manipulator/config/skewer_recipes.yaml 로 확인한다.

  source /opt/ros/humble/setup.bash && export ROS_DOMAIN_ID=87 FR5_COMPRESSED=1
  python3 card_to_skewer.py --skewer 1                       # 카메라 (팔이 카드를 보는 자세여야 한다)
  python3 card_to_skewer.py --skewer 1 --file cards/refs/card_01_a.jpg

종료 코드: 0 모두 가능, 1 카드를 확정 못 함, 3 가르친 자세가 없는 과일이 있음.
카드 순서는 막대기 → 꼬치 끝이고 앞에서부터 꽂는다 (CardOrder.fruits 와 같다).
"""
import argparse
import sys
import time
from pathlib import Path

import cv2
import yaml

from settings import VisionSettings

HERE = Path(__file__).resolve().parent
for extra in (HERE / "cards", HERE.parent / "src" / "glr_card_reader"):
    sys.path.insert(0, str(extra))

import card_id  # noqa: E402
from glr_card_reader.logic import Vote, confidence, order_fields  # noqa: E402


def split_ready(fruits: list, recipes: dict, skewer: int) -> tuple:
    """(앞에서부터 이어서 꽂을 수 있는 과일, 자세가 없는 과일). 순서가 있어 중간을 건너뛰지 않는다."""
    def taught(name):
        entry = (recipes.get(name) or {}).get("entry") or {}
        return skewer in entry or str(skewer) in entry

    missing = [f for f in fruits if not taught(f)]
    ready = []
    for f in fruits:
        if not taught(f):
            break
        ready.append(f)
    return ready, missing


def read_card(frames, identifier, need: int):
    """프레임을 차례로 보고 같은 카드가 need 번 확정되면 (결과, 신뢰도). 못 정하면 None."""
    vote = Vote(need)
    for frame in frames:
        result = identifier.identify(frame)
        vote.add(result, confidence(result, card_id.MIN_MARGIN, card_id.COLOR_MIN_RATIO))
        if vote.conflict:
            print(f"서로 다른 카드가 보입니다 {vote.counts}. 카드는 한 장만 보이게 하세요.")
            return None
        if vote.done:
            return vote.winner()
    print(f"{vote.frames}프레임 안에 카드를 확정하지 못했습니다 (확정 {vote.counts}, 필요 {need}).")
    return None


def camera_frames(settings: VisionSettings, timeout_s: float):
    """새 컬러 프레임을 timeout_s 동안 하나씩 낸다."""
    import rclpy
    from camera_stream import CameraStream
    rclpy.init()
    stream = CameraStream(settings)
    try:
        deadline, last = time.time() + timeout_s, None
        while time.time() < deadline:
            stream.spin_once(0.05)
            if stream.color is not None and stream.color is not last:
                last = stream.color
                yield last
    finally:
        stream.destroy_node()
        rclpy.shutdown()


def main() -> int:
    settings = VisionSettings.from_env()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skewer", type=int, choices=(1, 2), default=1)
    ap.add_argument("--file", type=Path, help="카메라 대신 사진 한 장")
    ap.add_argument("--recipes", type=Path, default=settings.skewer_recipes)
    a = ap.parse_args()

    if a.file:
        image = cv2.imread(str(a.file))
        if image is None:
            ap.error(f"사진을 못 읽습니다: {a.file}")
        frames, need = [image], 1
    else:
        frames, need = camera_frames(settings, settings.card_timeout_s), settings.card_need
    found = read_card(frames, card_id.CardIdentifier(), need)
    if found is None:
        return 1
    result, conf = found
    info = order_fields(result, a.skewer)
    print(f"카드 {info['card_id']} (신뢰도 {conf:.2f}, {info['method']})")
    print(f"{a.skewer}번 꼬치 순서 (먼저 꽂는 것부터): {', '.join(info['fruits'])}")

    recipes = yaml.safe_load(a.recipes.read_text())["fruits"]
    ready, missing = split_ready(info["fruits"], recipes, a.skewer)
    if missing:
        print(f"가르친 자세가 없는 과일: {', '.join(missing)}")
        print(f"앞에서부터 이어서 가능한 과일: {', '.join(ready) or '없음'}")
        return 3
    print("실행 (ros/manipulator 에서, 먼저 plan 으로 확인):")
    print(f"  ./build/skewer_tool run --skewer {a.skewer} --fruits {','.join(info['fruits'])} "
          "--pause-insert --auto-mode --confirm-motion")
    return 0


if __name__ == "__main__":
    sys.exit(main())
