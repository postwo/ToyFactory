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

struct DescentLimits {
  double step_mm;
  double xy_limit_mm;
  double height_tolerance_mm;
  double angle_tolerance_deg;
};

// Returns "ON_PATH" when the pose sits on the approach pose's vertical descent path,
// otherwise "INVALID_POSE", "OFF_PATH_XY", "OFF_PATH_HEIGHT" or "OFF_PATH_ANGLE".
// Both the stepping tool and the guarded descent use this one envelope.
const char* check_on_approach_path(const TcpPose& now, const TcpPose& approach,
                                   double xy_limit_mm, double height_tolerance_mm,
                                   double angle_tolerance_deg);

// One descent step from the measured pose: holds XY and rotation, lowers Z toward the
// taught seat height. Returns "DESCENT_STEP" with a target, "SEATED" at the seat
// height, or a hold state when the pose left the approach path.
PlacementDecision plan_descent_step(const TcpPose& now, const TcpPose& approach,
                                    std::optional<double> seat_z_mm,
                                    const DescentLimits& limits);

class AlignmentGate {
 public:
  explicit AlignmentGate(std::optional<Calibration> calibration = std::nullopt);
  AlignmentDecision observe(std::optional<Offset> error);

 private:
  std::optional<Calibration> calibration_;
  std::deque<Offset> samples_;
};

// Watches the lid while it is pressed into the box. The depth camera rides on the
// wrist with the lid, so an evenly seating lid keeps its stickers on the same pixels.
// Pixels that travel mean the lid caught on a wall, which stops the descent. Losing a
// lid sticker stops it too: an unseen lid is not a seating lid. Pixels alone decide
// this, so no camera-to-flange transform is involved.
class SlipMonitor {
 public:
  explicit SlipMonitor(double limit_px);

  // travel_px: how far the lid stickers moved from the reference frame. Pass no value
  // when a lid sticker was not found. Returns "LID_HELD", "STOP_LID_SLIP" or
  // "STOP_LID_LOST"; a stop latches until reset().
  const char* observe(std::optional<double> travel_px);

  bool stopped() const { return stopped_; }
  // Largest travel seen since the last reset, for picking the limit from a real run.
  double worst_px() const { return worst_px_; }
  void reset();

 private:
  double limit_px_;
  double worst_px_ = 0;
  bool stopped_ = false;
  const char* state_ = "LID_HELD";
};

const char* assess_closure(std::optional<double> gap_mm, std::optional<double> tilt_deg,
                           bool retry_used = false);

}  // namespace packing
