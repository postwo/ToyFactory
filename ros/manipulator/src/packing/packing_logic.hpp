#pragma once

#include <array>
#include <cstddef>
#include <deque>
#include <optional>
#include <vector>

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

// 보는 자세(scan)와 내려가는 자세(approach)를 따로 둘 때 쓴다. 손목 카메라는 끼우는 자세에서
// 스티커 두 개를 한 화면에 못 보기 때문이다.
// 기준을 잡은 scan 자세(scan_reference)에서 정렬을 마친 scan 자세(scan_aligned)로 옮긴 평면
// 이동(XY 평행 이동 + 베이스 z축 회전)은 대상(박스·뚜껑)이 기준 때보다 옮겨진 만큼이다.
// 그 이동을 approach_taught 에 그대로 적용한다. 높이와 rx·ry 는 approach 그대로 둔다.
// approach_taught 는 기준을 잡을 때와 같은 자리에 대상을 두고 티칭해야 한다.
TcpPose transfer_alignment(const TcpPose& scan_reference, const TcpPose& scan_aligned,
                           const TcpPose& approach_taught);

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
  // Expect each step to move like the previous one instead of like the average so far.
  // For the wrist camera closing in on the box: the image motion per millimeter grows
  // with every step (roughly with 1/distance squared), so the average lags behind it.
  bool expect_from_last_step = false;
};

// Watches the lid through a camera that stays put while the robot descends. A lid
// held firmly by the gripper follows the robot down, so both lid stickers move by the
// image path each step, in proportion to the descent. Each sticker's expected motion per
// millimeter comes from all the steps so far (the two ends differ a little through a
// fixed camera, and the rate drifts slowly with perspective); the first step, taken high
// above the box, starts it. A sticker that lags, stalls, rises or turns away from its
// expected motion means the lid caught on a wall.
//
// The same check watches the box through the wrist camera: the box stays put while the
// camera comes down, so its two stickers move by a smooth, predictable path. A box that
// is pushed, tilted or dragged breaks it. Set expect_from_last_step for that.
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
  // Motion per millimeter in the last judged step (expect_from_last_step).
  std::optional<Pixel> last_left_;
  std::optional<Pixel> last_right_;
  std::optional<double> ratio_;
  double skew_px_ = 0;
  double worst_skew_px_ = 0;
  double tilt_deg_ = 0;
  double total_tilt_deg_ = 0;
  bool stopped_ = false;
  const char* state_ = "LID_HELD";
};

struct TorqueLimits {
  // Largest change of any joint torque in one descent step [N·m].
  double step_nm;
  // Largest change of any joint torque from the start of the descent [N·m]. Gravity load
  // shifts a little as the arm comes down, so this is wider than step_nm.
  double total_nm;
};

// Watches the FR5 joint torques while the lid is pressed down. A lid that catches on the
// box wall pushes back on the arm, which shows as a jump in joint torque even when the
// camera cannot see it (the lid slides in the gripper, or the box hides it).
class TorqueMonitor {
 public:
  explicit TorqueMonitor(const TorqueLimits& limits);

  // torques_nm: the six joint torques after the step settled, empty when not readable.
  // The first call sets the start. Returns "TORQUE_OK", "STOP_TORQUE_STEP",
  // "STOP_TORQUE_TOTAL" or "STOP_TORQUE_UNREAD"; a stop latches.
  const char* observe(std::optional<std::array<double, 6>> torques_nm);

  bool stopped() const { return stopped_; }
  // This step's largest change, and its joint (1-6, 0 before the second call).
  double step_nm() const { return step_nm_; }
  double total_nm() const { return total_nm_; }
  int step_joint() const { return step_joint_; }
  // Largest values since the start, for picking limits from a real run.
  double worst_step_nm() const { return worst_step_nm_; }
  double worst_total_nm() const { return worst_total_nm_; }

 private:
  const char* stop(const char* state);

  TorqueLimits limits_;
  std::optional<std::array<double, 6>> first_;
  std::optional<std::array<double, 6>> previous_;
  double step_nm_ = 0, total_nm_ = 0;
  int step_joint_ = 0;
  double worst_step_nm_ = 0, worst_total_nm_ = 0;
  bool stopped_ = false;
  const char* state_ = "TORQUE_OK";
};

const char* assess_closure(std::optional<double> gap_mm, std::optional<double> tilt_deg,
                           bool retry_used = false);

// ── 덮은 뒤 확인 (CLOSURE) ──────────────────────────────────────────────────────
//
// 뎁스 카메라 좌표(mm, x 오른쪽·y 아래·z 앞)의 점들로 뚜껑 윗면 평면을 맞춘다. 제대로 덮였을 때
// 같은 자세에서 맞춘 기준 평면과 견주어 틈(얼마나 떠 있나)과 기울기를 낸다. 로봇이 XY 로 옮기거나
// 수직축으로 돌아도 수평면은 카메라에서 같은 평면으로 보이므로, 높이·rx·ry 만 같으면 된다.

struct Point3 {
  double x, y, z;
};

// z = a·x + b·y + c 꼴의 평면 (카메라가 비스듬히 내려다보므로 z 로 풀어도 된다).
struct DepthPlane {
  double a, b, c;
};

// 최소제곱으로 맞추고, 크게 벗어난 점(가장자리·그림자·손가락)을 몇 번 걸러 다시 맞춘다.
// 점이 min_points 보다 적거나 풀 수 없으면 비운다.
std::optional<DepthPlane> fit_depth_plane(const std::vector<Point3>& points,
                                          std::size_t min_points = 200);

struct ClosureMeasure {
  double offset_mm;  // 기준 평면에서 카메라 쪽(+, 떠 있음) 또는 먼 쪽(-)으로 떨어진 거리 (중앙값)
  double gap_mm;     // |offset_mm|. 뚜껑이 없거나 빠져도 커지도록 절댓값으로 본다
  double tilt_deg;   // 기준 평면과 지금 평면 사이 각도
  std::size_t used;  // 평면에 쓴 점 수
};

std::optional<ClosureMeasure> measure_closure(const DepthPlane& reference,
                                              const std::vector<Point3>& points,
                                              std::size_t min_points = 200);

}  // namespace packing
