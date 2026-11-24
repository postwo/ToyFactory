#include "packing_logic.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>
#include <string_view>

namespace packing {
namespace {
constexpr std::size_t kSampleCount = 5;

bool valid(const Calibration& c) {
  const auto [xx, xy, yx, yy] = c.mm_per_px;
  const double determinant = xx * yy - xy * yx;
  return std::isfinite(determinant) && determinant != 0
      && std::isfinite(c.yaw_gain) && c.yaw_gain != 0
      && std::isfinite(c.max_mm) && 0 < c.tolerance_mm && c.tolerance_mm < c.max_mm
      && std::isfinite(c.max_deg) && 0 < c.tolerance_deg && c.tolerance_deg < c.max_deg;
}
}  // namespace

AlignmentGate::AlignmentGate(std::optional<Calibration> calibration) : calibration_(calibration) {
  if (calibration_ && !valid(*calibration_)) {
    throw std::invalid_argument("Provide a measured transform and positive tolerances below limits.");
  }
}

AlignmentDecision AlignmentGate::observe(std::optional<Offset> error) {
  if (!error || !std::all_of(error->begin(), error->end(), [](double v) { return std::isfinite(v); })) {
    samples_.clear();
    return {"HOLD_TRACKING"};
  }
  samples_.push_back(*error);
  if (samples_.size() > kSampleCount) samples_.pop_front();
  if (samples_.size() < kSampleCount) return {"HOLD_STABILIZING"};

  Offset medians{};
  constexpr Offset spread_limit{1, 1, 0.5};
  for (std::size_t axis = 0; axis < medians.size(); ++axis) {
    std::array<double, kSampleCount> values{};
    std::transform(samples_.begin(), samples_.end(), values.begin(),
                   [axis](const Offset& sample) { return sample[axis]; });
    std::sort(values.begin(), values.end());
    if (values.back() - values.front() > spread_limit[axis]) return {"HOLD_UNSTABLE"};
    medians[axis] = values[kSampleCount / 2];
  }
  if (!calibration_) return {"HOLD_CALIBRATION"};

  const auto& c = *calibration_;
  const auto [xx, xy, yx, yy] = c.mm_per_px;
  const auto [dx, dy, angle] = medians;
  const Offset correction{xx * dx + xy * dy, yx * dx + yy * dy, c.yaw_gain * angle};
  const double distance = std::hypot(correction[0], correction[1]);
  const double turn = std::abs(correction[2]);
  if (!std::isfinite(distance) || !std::isfinite(turn) || distance > c.max_mm || turn > c.max_deg) {
    return {"HOLD_OUT_OF_RANGE"};
  }
  if (distance <= c.tolerance_mm && turn <= c.tolerance_deg) return {"ALIGNED"};
  return {"CORRECTION_AVAILABLE", correction};
}

PlacementDecision plan_placement(const TcpPose& hover, const AlignmentDecision& alignment,
                                 std::optional<double> seat_z_mm) {
  const std::array pose{hover.x_mm, hover.y_mm, hover.z_mm,
                        hover.rx_deg, hover.ry_deg, hover.rz_deg};
  if (!std::all_of(pose.begin(), pose.end(), [](double v) { return std::isfinite(v); })) {
    return {"HOLD_INVALID_HOVER"};
  }
  const std::string_view state(alignment.state);
  if (state == "CORRECTION_AVAILABLE" && alignment.correction) {
    const auto [x, y, yaw] = *alignment.correction;
    TcpPose corrected = hover;
    corrected.x_mm += x;
    corrected.y_mm += y;
    corrected.rz_deg = std::remainder(corrected.rz_deg + yaw, 360);
    if (!std::isfinite(corrected.x_mm) || !std::isfinite(corrected.y_mm)
        || !std::isfinite(corrected.rz_deg)) return {"HOLD_INVALID_CORRECTION"};
    return {"CORRECT_AT_HOVER", corrected};
  }
  if (state != "ALIGNED") return {"HOLD_ALIGNMENT"};
  if (!seat_z_mm || !std::isfinite(*seat_z_mm) || *seat_z_mm >= hover.z_mm) {
    return {"HOLD_SEAT_HEIGHT"};
  }
  TcpPose descent = hover;
  descent.z_mm = *seat_z_mm;
  return {"DESCENT_TARGET", descent};
}

const char* assess_closure(std::optional<double> gap_mm, std::optional<double> tilt_deg,
                           bool retry_used) {
  if (!gap_mm || !tilt_deg || !std::isfinite(*gap_mm) || !std::isfinite(*tilt_deg) || *gap_mm < 0) {
    return "HOLD_CLOSURE_CHECK";
  }
  if (*gap_mm <= 5 && std::abs(*tilt_deg) <= 3) return "KIT_READY";
  return retry_used ? "PACK_FAILED" : "RETRY_CLOSURE";
}

}  // namespace packing
