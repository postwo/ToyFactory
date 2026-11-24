#pragma once

#include <array>
#include <deque>
#include <optional>

namespace packing {

using Offset = std::array<double, 3>;

struct Calibration {
  // Signed correction matrix, in row-major order, from image pixels to FR5 millimeters.
  std::array<double, 4> mm_per_px;
  double yaw_gain;
  double tolerance_mm;
  double tolerance_deg;
  double max_mm;
  double max_deg;
};

struct AlignmentDecision {
  const char* state;
  std::optional<Offset> correction{};
};

struct TcpPose {
  double x_mm, y_mm, z_mm;
  double rx_deg, ry_deg, rz_deg;
};

struct PlacementDecision {
  const char* state;
  std::optional<TcpPose> target{};
};

// Pass the actual hover pose and a fresh alignment decision after each correction.
PlacementDecision plan_placement(const TcpPose& hover, const AlignmentDecision& alignment,
                                 std::optional<double> seat_z_mm);

class AlignmentGate {
 public:
  explicit AlignmentGate(std::optional<Calibration> calibration = std::nullopt);
  AlignmentDecision observe(std::optional<Offset> error);

 private:
  std::optional<Calibration> calibration_;
  std::deque<Offset> samples_;
};

const char* assess_closure(std::optional<double> gap_mm, std::optional<double> tilt_deg,
                           bool retry_used = false);

}  // namespace packing
