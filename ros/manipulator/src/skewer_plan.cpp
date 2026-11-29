#include "skewer_plan.hpp"

#include <algorithm>
#include <cmath>

namespace fr5 {

namespace {
double AngleDiff(double a, double b) { return std::fabs(std::remainder(a - b, 360.0)); }
}  // namespace

DescPose AtHeight(DescPose pose, double z) {
  pose.tran.z = z;
  return pose;
}

SkewerPlan MakeSkewerPlan(const DescPose& pick, const DescPose& entry, double clearance_mm) {
  const double travel_z = std::max(pick.tran.z, entry.tran.z) + clearance_mm;
  return {pick, entry, AtHeight(pick, travel_z), AtHeight(entry, travel_z)};
}

bool IsNear(const DescPose& a, const DescPose& b, double tol_mm, double tol_deg) {
  return std::fabs(a.tran.x - b.tran.x) < tol_mm && std::fabs(a.tran.y - b.tran.y) < tol_mm &&
         std::fabs(a.tran.z - b.tran.z) < tol_mm && AngleDiff(a.rpy.rx, b.rpy.rx) < tol_deg &&
         AngleDiff(a.rpy.ry, b.rpy.ry) < tol_deg && AngleDiff(a.rpy.rz, b.rpy.rz) < tol_deg;
}

}  // namespace fr5
