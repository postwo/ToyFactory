#pragma once

// 패킹 진행 상태를 밖으로 내보내는 한 덩어리. 판정은 packing_logic 이 하고, 여기는 나르기만 한다.
//
// ROS 도 OpenCV 도 쓰지 않는다. 카메라만 있는 PC 에서도 그대로 빌드되고, 값만으로 시험할 수 있다.
// 실제 발행은 tools/packing_ros.hpp 가 맡는다 (ROS 가 있을 때만 빌드됨).

#include <optional>
#include <string>

namespace packing {

// 보내는 값 한 벌. 아직 재지 못한 값은 비워 둔다 (0 이 아니라).
struct Report {
  // "ALIGN", "DESCEND", "CLOSURE". glr_interfaces/PackingStatus.msg 의 phase 상수와 같다.
  const char* phase = "DESCEND";
  // packing_logic 이 낸 상태 이름을 그대로 옮긴다.
  std::string state;
  // 밀림 감시가 정지로 걸렸나 (한 번 걸리면 유지).
  bool stopped = false;

  // CLOSURE 판정값. 기준은 틈 5 mm, 기울기 4° (assess_closure).
  std::optional<double> gap_mm;
  std::optional<double> tilt_deg;

  // DESCEND 중에 보는 값.
  std::optional<double> descended_mm;   // 이번 동작에서 내려온 거리
  std::optional<double> travel_px;      // 뚜껑 스티커가 기준에서 움직인 거리 (SlipMonitor)
  std::optional<double> skew_px;        // 좌우 스티커가 기대 이동에서 어긋난 차이 (FollowMonitor)
  std::optional<double> follow_ratio;   // 실제 이동 / 기대 이동 (FollowMonitor)
};

// 화면에 띄우는 쪽(Unity·대시보드)이 읽을 JSON 한 줄.
//
// **모르는 값은 null 로 쓴다.** 0 으로 보내면 "틈 0 mm" 처럼 정상으로 보인다. Unity 쪽도 같은
// 이유로 같은 방식을 쓴다 (unity/Packing_MediaPipe/Assets/ToyFactory/Twin/TwinMetricsJson.cs).
// 유한하지 않은 값(NaN·inf)도 null 로 나간다.
std::string to_json(const Report& report);

// 정렬을 시작할 때의 보고. 뚜껑 정렬이면 집으러 가는 중, 박스 정렬이면 덮으러 가는 중이다.
Report align_start_report(bool lid_target);

// 그리퍼 상태가 "물체 잡음"(2)일 때만 보고를 만든다.
std::optional<Report> gripped_report(int gripper_state);

}  // namespace packing
