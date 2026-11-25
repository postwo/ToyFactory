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

// How the alignment error (dx px, dy px, angle deg) changes when the robot moves the
// lid +1 mm along X, +1 mm along Y, or turns it +1 deg about Z. Measured by small moves
// around the approach pose, through whatever camera watches the lid.
struct Sensitivity {
  Offset per_x_mm;
  Offset per_y_mm;
  Offset per_rz_deg;
};

struct CorrectionTerms {
  std::array<double, 4> mm_per_px;  // row-major, same meaning as Calibration::mm_per_px
  double yaw_gain;                  // deg of rz per deg of alignment error
  // Weakest image response to an XY move [px/mm]: how well the camera sees the worst
  // direction. Small values mean that direction is barely corrected.
  double weakest_px_per_mm;
};

// Inverts the measured sensitivity into the command that cancels an error. Empty when X
// and Y look alike in the image (weakest direction below min_px_per_mm) or turning the
// lid barely changes the measured angle (below min_deg_per_deg).
std::optional<CorrectionTerms> correction_from_sensitivity(const Sensitivity& sensitivity,
                                                           double min_px_per_mm,
                                                           double min_deg_per_deg);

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

struct Pixel {
  double x, y;
};

struct LidPixels {
  Pixel left, right;
};

struct FollowLimits {
  // Largest difference between the left and right sticker's deviation from their
  // expected motion in one step [px].
  double skew_px;
  // Allowed band for (image motion / expected motion) in one step: below min_ratio the
  // lid stalled or went up, above max_ratio it fell or slid in the gripper.
  double min_ratio;
  double max_ratio;
  // Largest turn of the left-right sticker line in one step, against where the expected
  // motion puts it [deg]. A lid that catches turns suddenly.
  double tilt_deg;
  // Largest turn of that line from the first frame [deg], for slow turns.
  double tilt_total_deg;
  // The first step must move the lid at least this much per mm, or the camera cannot
  // see the descent well enough to judge it [px/mm].
  double min_px_per_mm;
};

// Watches the lid through a camera that stays put while the robot descends. A lid
// held firmly by the gripper follows the robot down, so both lid stickers move by the
// image path each step, in proportion to the descent. Each sticker's expected motion per
// millimeter comes from all the steps so far (the two ends differ a little through a
// fixed camera, and the rate drifts slowly with perspective); the first step, taken high
// above the box, starts it. A sticker that lags, stalls, rises or turns away from its
// expected motion means the lid caught on a wall.
class FollowMonitor {
 public:
  explicit FollowMonitor(const FollowLimits& limits);

  // lid: this frame's lid stickers, empty when one was not found. descended_mm: how far
  // the robot went down since the previous call (0 on the first call).
  // Returns "LID_HELD", "STOP_LID_LOST", "STOP_LID_SKEW", "STOP_LID_TILT",
  // "STOP_LID_STALLED" or "STOP_LID_SLIP"; a stop latches.
  const char* observe(std::optional<LidPixels> lid, double descended_mm);

  bool stopped() const { return stopped_; }
  // Last step's values, for printing and for picking limits from a real run.
  double skew_px() const { return skew_px_; }
  double worst_skew_px() const { return worst_skew_px_; }
  std::optional<double> ratio() const { return ratio_; }
  double tilt_deg() const { return tilt_deg_; }
  double total_tilt_deg() const { return total_tilt_deg_; }
  std::optional<double> px_per_mm() const { return px_per_mm_; }

 private:
  const char* stop(const char* state);

  FollowLimits limits_;
  std::optional<LidPixels> previous_;
  std::optional<LidPixels> first_;
  double descended_total_mm_ = 0;
  // Expected image motion of each lid sticker per millimeter of descent.
  std::optional<Pixel> expected_left_;
  std::optional<Pixel> expected_right_;
  std::optional<double> px_per_mm_;
  std::optional<double> ratio_;
  double skew_px_ = 0;
  double worst_skew_px_ = 0;
  double tilt_deg_ = 0;
  double total_tilt_deg_ = 0;
  bool stopped_ = false;
  const char* state_ = "LID_HELD";
};

const char* assess_closure(std::optional<double> gap_mm, std::optional<double> tilt_deg,
                           bool retry_used = false);

}  // namespace packing
