// 꼬치 꽂기의 이동 지점 계산. 로봇과 통신하지 않는다.
#pragma once
#include "robot.h"

namespace fr5 {

struct SkewerPlan {
  DescPose pick, entry;        // 집는 자리, 놓는 자리
  DescPose pick_up, entry_up;  // 각각의 이동 높이
};

// 이동 높이 = 두 자리 중 높은 z + clearance. 위 지점은 x·y·방향을 그대로 두고 z 만 올린다.
SkewerPlan MakeSkewerPlan(const DescPose& pick, const DescPose& entry, double clearance_mm);

DescPose AtHeight(DescPose pose, double z);

// 위치 오차 tol_mm, 방향 오차 tol_deg 안이면 true (각도는 ±180° 를 넘어 이어진 것으로 본다).
bool IsNear(const DescPose& a, const DescPose& b, double tol_mm, double tol_deg);

}  // namespace fr5
