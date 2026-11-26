#!/usr/bin/env bash
# 사용: run.sh <endpoint|bridge>. 서비스와 손 실행이 같은 환경을 쓰도록 .env 를 불러온다.
set -eo pipefail
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
set -a
source "$dir/.env"
set +a
source "${ROS_SETUP:?.env 에 ROS_SETUP 을 넣으세요}"
case "$1" in
  endpoint)
    source "${UNITY_WS_SETUP:?.env 에 UNITY_WS_SETUP 을 넣으세요}"
    exec ros2 run ros_tcp_endpoint default_server_endpoint --ros-args \
      -p ROS_IP:="${ROS_TCP_IP:?}" -p ROS_TCP_PORT:="${ROS_TCP_PORT:?}"
    ;;
  bridge)
    exec python3 "$dir/fr5_joint_bridge.py"
    ;;
  *)
    echo "사용: $0 <endpoint|bridge>" >&2
    exit 2
    ;;
esac
