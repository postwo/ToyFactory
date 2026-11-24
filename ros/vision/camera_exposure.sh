#!/bin/bash
# D435 컬러 노출·화이트밸런스를 고정하거나 자동으로 되돌린다 (카메라 노드가 켜져 있어야 함).
# 색 인식(detect_fruits.py)은 노출이 바뀌면 같은 과일이 다른 색으로 찍혀 못 찾는다.
# 그래서 사진을 찍는 동안에는 자동을 끄고 고정한다.
#
#   ./camera_exposure.sh fix              # 지금 값을 그대로 읽어 고정 (장면이 대표적일 때)
#   ./camera_exposure.sh fix 166 64 4600  # 노출 이득 화이트밸런스를 직접 지정
#   ./camera_exposure.sh auto             # 자동으로 되돌림
#   ./camera_exposure.sh show             # 지금 값 출력
# 카메라를 다시 켜면 설정이 초기화되니 켠 뒤에 다시 실행한다 (또는 launch 인자로 같은 값을 준다).
set -e
source /opt/ros/humble/setup.bash
# 카메라 노드와 같은 ROS_DOMAIN_ID 로 실행한다 (실제: 제어 도메인 1, mock: 11)
NODE=${CAMERA_NODE:-/camera/camera}
# 자동 모드로 막 바꾼 직후에는 값이 안 읽히거나 응답이 늦다. 시간 제한을 두고, 못 읽으면 빈 값을 낸다.
get() { timeout 8 ros2 param get "$NODE" "$1" 2>/dev/null | awk '/value is/ {print $NF}'; }
DEF_EXP=60; DEF_GAIN=64; DEF_WB=5400   # 2026-11-23 흰 바닥 장면에서 고름: 평균 밝기 114, 포화 0 %, 무채색 B≈R. 박스 안 장면에서 다시 확인할 것
# ros2 param set 은 실패해도 종료 코드 0 을 주므로, 성공 메시지를 확인하고 안 되면 몇 번 다시 한다.
set_p() {
  for try in 1 2 3 4 5; do
    if ros2 param set "$NODE" "$1" "$2" 2>&1 | grep -q "Set parameter successful"; then return 0; fi
    sleep 0.5
  done
  echo "[오류] $1 설정 실패 (카메라 노드가 켜져 있나?)"; exit 1
}
case "${1:-show}" in
  show)
    for p in rgb_camera.enable_auto_exposure rgb_camera.exposure rgb_camera.gain rgb_camera.enable_auto_white_balance rgb_camera.white_balance; do
      echo "$p = $(get $p)"; done ;;
  fix)
    EXP=${2:-$(get rgb_camera.exposure)}; GAIN=${3:-$(get rgb_camera.gain)}; WB=${4:-$(get rgb_camera.white_balance)}
    for v in EXP GAIN WB; do if [ -z "${!v}" ] || [ "${!v}" = "Parameter" ]; then d=DEF_$v; eval "$v=${!d}"; echo "[안내] $v 를 못 읽어 기본값 ${!v} 를 씁니다."; fi; done
    set_p rgb_camera.enable_auto_exposure false
    set_p rgb_camera.enable_auto_white_balance false
    set_p rgb_camera.exposure "$EXP"; set_p rgb_camera.gain "$GAIN"; set_p rgb_camera.white_balance "${WB%.*}.0"
    echo "고정: 노출 $EXP, 이득 $GAIN, 화이트밸런스 $WB" ;;
  auto)
    set_p rgb_camera.enable_auto_exposure true; set_p rgb_camera.enable_auto_white_balance true; echo "자동으로 되돌림" ;;
  *) echo "사용법: $0 fix [노출 이득 화이트밸런스] | auto | show"; exit 2 ;;
esac
