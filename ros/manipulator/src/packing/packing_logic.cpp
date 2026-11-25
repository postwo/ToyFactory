#include "packing_logic.hpp"

#include <algorithm>
#include <cmath>
#include <initializer_list>
#include <stdexcept>
#include <string_view>

namespace packing {
namespace {
constexpr std::size_t kSampleCount = 5;
// Below this the next step would be shorter than the controller's own repeatability.
constexpr double kSeatReachedMm = 0.5;
// A descent shorter than this is too small to judge how the lid followed it.
constexpr double kMinJudgedDescentMm = 0.5;
constexpr double kDegPerRad = 57.29577951308232;

bool finite(std::initializer_list<double> values) {
  return std::all_of(values.begin(), values.end(), [](double v) { return std::isfinite(v); });
}

bool valid(const Calibration& c) {
  const auto [xx, xy, yx, yy] = c.mm_per_px;
  const double determinant = xx * yy - xy * yx;
  return std::isfinite(determinant) && determinant != 0
      && std::isfinite(c.yaw_gain) && c.yaw_gain != 0
      && std::isfinite(c.max_mm) && 0 < c.tolerance_mm && c.tolerance_mm < c.max_mm
      && std::isfinite(c.max_deg) && 0 < c.tolerance_deg && c.tolerance_deg < c.max_deg;
}
}  // namespace

std::optional<CorrectionTerms> correction_from_sensitivity(const Sensitivity& s,
                                                           double min_px_per_mm,
                                                           double min_deg_per_deg) {
  // Image response to XY: columns are the X and Y moves.
  const double ax = s.per_x_mm[0], bx = s.per_y_mm[0];
  const double ay = s.per_x_mm[1], by = s.per_y_mm[1];
  const double turn = s.per_rz_deg[2];
  if (!finite({ax, bx, ay, by, turn, min_px_per_mm, min_deg_per_deg})) return std::nullopt;

  const double determinant = ax * by - bx * ay;
  // Singular values of the 2x2 response; the smaller one is the weakest direction.
  const double squares = ax * ax + bx * bx + ay * ay + by * by;
  const double root = std::sqrt(std::max(0.0, squares * squares - 4 * determinant * determinant));
  const double weakest = std::sqrt(std::max(0.0, (squares - root) / 2));
  if (!(weakest >= min_px_per_mm) || std::abs(turn) < min_deg_per_deg) return std::nullopt;

  // The move d that cancels an error e solves e + J d = 0, so d = -J^-1 e.
  const double k = -1.0 / determinant;
  return CorrectionTerms{{k * by, -k * bx, -k * ay, k * ax}, -1.0 / turn, weakest};
}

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

const char* check_on_approach_path(const TcpPose& now, const TcpPose& approach,
                                   double xy_limit_mm, double height_tolerance_mm,
                                   double angle_tolerance_deg) {
  if (!finite({now.x_mm, now.y_mm, now.z_mm, now.rx_deg, now.ry_deg, now.rz_deg,
               approach.x_mm, approach.y_mm, approach.z_mm,
               approach.rx_deg, approach.ry_deg, approach.rz_deg,
               xy_limit_mm, height_tolerance_mm, angle_tolerance_deg})) {
    return "INVALID_POSE";
  }
  if (std::hypot(now.x_mm - approach.x_mm, now.y_mm - approach.y_mm) > xy_limit_mm) {
    return "OFF_PATH_XY";
  }
  if (now.z_mm > approach.z_mm + height_tolerance_mm) return "OFF_PATH_HEIGHT";
  const auto turned = [angle_tolerance_deg](double a, double b) {
    return std::abs(std::remainder(a - b, 360.0)) > angle_tolerance_deg;
  };
  if (turned(now.rx_deg, approach.rx_deg) || turned(now.ry_deg, approach.ry_deg)
      || turned(now.rz_deg, approach.rz_deg)) {
    return "OFF_PATH_ANGLE";
  }
  return "ON_PATH";
}

PlacementDecision plan_descent_step(const TcpPose& now, const TcpPose& approach,
                                    std::optional<double> seat_z_mm,
                                    const DescentLimits& limits) {
  if (!std::isfinite(limits.step_mm) || limits.step_mm <= 0) return {"HOLD_STEP_SIZE"};
  const char* path = check_on_approach_path(now, approach, limits.xy_limit_mm,
                                            limits.height_tolerance_mm,
                                            limits.angle_tolerance_deg);
  if (std::string_view(path) != "ON_PATH") return {path};
  if (!seat_z_mm || !std::isfinite(*seat_z_mm) || *seat_z_mm >= approach.z_mm) {
    return {"HOLD_SEAT_HEIGHT"};
  }
  if (now.z_mm <= *seat_z_mm + kSeatReachedMm) return {"SEATED"};
  TcpPose target = now;
  target.z_mm = std::max(now.z_mm - limits.step_mm, *seat_z_mm);
  return {"DESCENT_STEP", target};
}

SlipMonitor::SlipMonitor(double limit_px) : limit_px_(limit_px) {
  if (!std::isfinite(limit_px) || limit_px <= 0) {
    throw std::invalid_argument("Provide a measured pixel limit above the resting travel.");
  }
}

const char* SlipMonitor::observe(std::optional<double> travel_px) {
  if (stopped_) return state_;
  if (!travel_px || !std::isfinite(*travel_px)) {
    stopped_ = true;
    return state_ = "STOP_LID_LOST";
  }
  worst_px_ = std::max(worst_px_, *travel_px);
  if (*travel_px > limit_px_) {
    stopped_ = true;
    return state_ = "STOP_LID_SLIP";
  }
  return state_ = "LID_HELD";
}

void SlipMonitor::reset() {
  worst_px_ = 0;
  stopped_ = false;
  state_ = "LID_HELD";
}

FollowMonitor::FollowMonitor(const FollowLimits& limits) : limits_(limits) {
  if (!finite({limits.skew_px, limits.min_ratio, limits.max_ratio, limits.tilt_deg,
               limits.tilt_total_deg, limits.min_px_per_mm})
      || limits.skew_px <= 0 || limits.min_ratio <= 0 || limits.max_ratio <= limits.min_ratio
      || limits.tilt_deg <= 0 || limits.tilt_total_deg < limits.tilt_deg
      || limits.min_px_per_mm <= 0) {
    throw std::invalid_argument("Provide positive follow limits with min_ratio < max_ratio.");
  }
}

const char* FollowMonitor::stop(const char* state) {
  stopped_ = true;
  return state_ = state;
}

const char* FollowMonitor::observe(std::optional<LidPixels> lid, double descended_mm) {
  if (stopped_) return state_;
  if (!lid || !finite({lid->left.x, lid->left.y, lid->right.x, lid->right.y})
      || !std::isfinite(descended_mm)) {
    return stop("STOP_LID_LOST");
  }

  const auto line_angle = [](const LidPixels& p) {
    return std::atan2(p.right.y - p.left.y, p.right.x - p.left.x) * kDegPerRad;
  };
  if (!first_) first_ = lid;
  if (descended_mm > 0) descended_total_mm_ += descended_mm;

  const auto previous = previous_;
  previous_ = lid;
  if (!previous) return state_ = "LID_HELD";

  const Pixel left{lid->left.x - previous->left.x, lid->left.y - previous->left.y};
  const Pixel right{lid->right.x - previous->right.x, lid->right.y - previous->right.y};

  // The robot did not go down (e.g. a re-read at the same height): only the stickers'
  // agreement can be judged.
  if (descended_mm < kMinJudgedDescentMm) {
    skew_px_ = std::hypot(left.x - right.x, left.y - right.y);
    worst_skew_px_ = std::max(worst_skew_px_, skew_px_);
    return skew_px_ > limits_.skew_px ? stop("STOP_LID_SKEW") : (state_ = "LID_HELD");
  }

  if (!expected_left_) {
    // First move, high above the box: learn how each sticker moves when the lid follows.
    // Through a fixed camera the two ends move a little differently (perspective), so
    // each side keeps its own expected motion. Only a gross mismatch stops here.
    const double length_left = std::hypot(left.x, left.y);
    const double length_right = std::hypot(right.x, right.y);
    skew_px_ = std::hypot(left.x - right.x, left.y - right.y);
    worst_skew_px_ = std::max(worst_skew_px_, skew_px_);
    if (std::min(length_left, length_right) / descended_mm < limits_.min_px_per_mm) {
      return stop("STOP_LID_STALLED");
    }
    if (skew_px_ > std::max(limits_.skew_px, 0.5 * std::max(length_left, length_right))) {
      return stop("STOP_LID_SKEW");
    }
    tilt_deg_ = std::remainder(line_angle(*lid) - line_angle(*first_), 360.0);
    total_tilt_deg_ = tilt_deg_;
    if (std::abs(tilt_deg_) > limits_.tilt_deg) return stop("STOP_LID_TILT");
    expected_left_ = Pixel{left.x / descended_mm, left.y / descended_mm};
    expected_right_ = Pixel{right.x / descended_mm, right.y / descended_mm};
    px_per_mm_ = (length_left + length_right) / 2 / descended_mm;
    ratio_ = 1.0;
    return state_ = "LID_HELD";
  }

  // Expected motion per millimeter from everything seen so far (first frame to the
  // previous one). It follows the slow perspective change as the lid nears the box, and
  // averages out the pixel noise of any single step.
  const double before_mm = descended_total_mm_ - descended_mm;
  expected_left_ = Pixel{(previous->left.x - first_->left.x) / before_mm,
                         (previous->left.y - first_->left.y) / before_mm};
  expected_right_ = Pixel{(previous->right.x - first_->right.x) / before_mm,
                          (previous->right.y - first_->right.y) / before_mm};

  // Tilt in this step: the sticker line against where the expected motion would put it.
  // A lid that catches turns suddenly; the total from the first frame has a wider limit
  // for slow turns.
  const LidPixels predicted{
      {previous->left.x + expected_left_->x * descended_mm,
       previous->left.y + expected_left_->y * descended_mm},
      {previous->right.x + expected_right_->x * descended_mm,
       previous->right.y + expected_right_->y * descended_mm}};
  tilt_deg_ = std::remainder(line_angle(*lid) - line_angle(predicted), 360.0);
  total_tilt_deg_ = std::remainder(line_angle(*lid) - line_angle(*first_), 360.0);
  if (std::abs(tilt_deg_) > limits_.tilt_deg) return stop("STOP_LID_TILT");
  if (std::abs(total_tilt_deg_) > limits_.tilt_total_deg) return stop("STOP_LID_TILT");

  // Deviation of each sticker from its own expected motion. A side caught on a wall
  // lags its expectation while the other keeps up.
  const Pixel off_left{left.x - expected_left_->x * descended_mm,
                       left.y - expected_left_->y * descended_mm};
  const Pixel off_right{right.x - expected_right_->x * descended_mm,
                        right.y - expected_right_->y * descended_mm};
  skew_px_ = std::hypot(off_left.x - off_right.x, off_left.y - off_right.y);
  worst_skew_px_ = std::max(worst_skew_px_, skew_px_);
  if (skew_px_ > limits_.skew_px) return stop("STOP_LID_SKEW");

  // How much of the expected motion each side made, along its expected direction.
  const auto follow = [descended_mm](const Pixel& moved, const Pixel& expected) {
    const double expected_sq = expected.x * expected.x + expected.y * expected.y;
    return (moved.x * expected.x + moved.y * expected.y) / (expected_sq * descended_mm);
  };
  const double ratio_left = follow(left, *expected_left_);
  const double ratio_right = follow(right, *expected_right_);
  ratio_ = std::min(ratio_left, ratio_right);
  if (*ratio_ < limits_.min_ratio) return stop("STOP_LID_STALLED");
  if (std::max(ratio_left, ratio_right) > limits_.max_ratio) return stop("STOP_LID_SLIP");
  return state_ = "LID_HELD";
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
