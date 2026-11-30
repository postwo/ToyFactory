#include "packing_logic.hpp"

#include <algorithm>
#include <cmath>
#include <initializer_list>
#include <stdexcept>
#include <string_view>
#include <utility>

namespace packing {
namespace {

constexpr double kPi = 3.14159265358979323846;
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

TcpPose transfer_alignment(const TcpPose& scan_reference, const TcpPose& scan_aligned,
                           const TcpPose& approach_taught) {
  // RPY 가 Rz·Ry·Rx 순서라 베이스 z축으로 turn 만큼 돌리면 rz 에만 turn 이 더해진다.
  const double turn = std::remainder(scan_aligned.rz_deg - scan_reference.rz_deg, 360.0);
  const double rad = turn * kPi / 180.0;
  const double dx = approach_taught.x_mm - scan_reference.x_mm;
  const double dy = approach_taught.y_mm - scan_reference.y_mm;
  TcpPose out = approach_taught;
  out.x_mm = scan_aligned.x_mm + std::cos(rad) * dx - std::sin(rad) * dy;
  out.y_mm = scan_aligned.y_mm + std::sin(rad) * dx + std::cos(rad) * dy;
  out.rz_deg = std::remainder(approach_taught.rz_deg + turn, 360.0);
  return out;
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
    // A box seen from the descending wrist camera spreads apart: its two stickers move in
    // opposite directions by nature, so this check is for a lid seen by a fixed camera
    // only. The first step is far above the box, where nothing can touch it yet.
    if (!limits_.expect_from_last_step
        && skew_px_ > std::max(limits_.skew_px, 0.5 * std::max(length_left, length_right))) {
      return stop("STOP_LID_SKEW");
    }
    tilt_deg_ = std::remainder(line_angle(*lid) - line_angle(*first_), 360.0);
    total_tilt_deg_ = tilt_deg_;
    if (std::abs(tilt_deg_) > limits_.tilt_deg) return stop("STOP_LID_TILT");
    expected_left_ = Pixel{left.x / descended_mm, left.y / descended_mm};
    expected_right_ = Pixel{right.x / descended_mm, right.y / descended_mm};
    last_left_ = expected_left_;
    last_right_ = expected_right_;
    px_per_mm_ = (length_left + length_right) / 2 / descended_mm;
    ratio_ = 1.0;
    return state_ = "LID_HELD";
  }

  if (limits_.expect_from_last_step) {
    // The wrist camera closing in on the box: each step moves the stickers a little more
    // than the one before, so the last step predicts this one better than the average.
    expected_left_ = last_left_;
    expected_right_ = last_right_;
  } else {
    // Expected motion per millimeter from everything seen so far (first frame to the
    // previous one). It follows the slow perspective change as the lid nears the box, and
    // averages out the pixel noise of any single step.
    const double before_mm = descended_total_mm_ - descended_mm;
    expected_left_ = Pixel{(previous->left.x - first_->left.x) / before_mm,
                           (previous->left.y - first_->left.y) / before_mm};
    expected_right_ = Pixel{(previous->right.x - first_->right.x) / before_mm,
                            (previous->right.y - first_->right.y) / before_mm};
  }
  last_left_ = Pixel{left.x / descended_mm, left.y / descended_mm};
  last_right_ = Pixel{right.x / descended_mm, right.y / descended_mm};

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

TorqueMonitor::TorqueMonitor(const TorqueLimits& limits) : limits_(limits) {
  if (!finite({limits.step_nm, limits.total_nm}) || limits.step_nm <= 0
      || limits.total_nm < limits.step_nm) {
    throw std::invalid_argument("Provide positive torque limits with step_nm <= total_nm.");
  }
}

const char* TorqueMonitor::stop(const char* state) {
  stopped_ = true;
  return state_ = state;
}

const char* TorqueMonitor::observe(std::optional<std::array<double, 6>> torques_nm) {
  if (stopped_) return state_;
  if (!torques_nm || !std::all_of(torques_nm->begin(), torques_nm->end(),
                                  [](double v) { return std::isfinite(v); })) {
    return stop("STOP_TORQUE_UNREAD");
  }
  const auto previous = previous_;
  previous_ = torques_nm;
  if (!first_) {
    first_ = torques_nm;
    return state_ = "TORQUE_OK";
  }
  step_nm_ = 0;
  total_nm_ = 0;
  for (std::size_t j = 0; j < torques_nm->size(); ++j) {
    const double step = std::abs((*torques_nm)[j] - (*previous)[j]);
    if (step > step_nm_) {
      step_nm_ = step;
      step_joint_ = static_cast<int>(j) + 1;
    }
    total_nm_ = std::max(total_nm_, std::abs((*torques_nm)[j] - (*first_)[j]));
  }
  worst_step_nm_ = std::max(worst_step_nm_, step_nm_);
  worst_total_nm_ = std::max(worst_total_nm_, total_nm_);
  if (step_nm_ > limits_.step_nm) return stop("STOP_TORQUE_STEP");
  if (total_nm_ > limits_.total_nm) return stop("STOP_TORQUE_TOTAL");
  return state_ = "TORQUE_OK";
}

const char* assess_closure(std::optional<double> gap_mm, std::optional<double> tilt_deg,
                           bool retry_used) {
  if (!gap_mm || !tilt_deg || !std::isfinite(*gap_mm) || !std::isfinite(*tilt_deg) || *gap_mm < 0) {
    return "HOLD_CLOSURE_CHECK";
  }
  // 기울기 4°: 리모 위 박스가 원래 조금 기울어 있어 3° 로는 덮인 것도 경계에 걸렸다 (2026-11-30).
  if (*gap_mm <= 5 && std::abs(*tilt_deg) <= 4) return "KIT_READY";
  return retry_used ? "PACK_FAILED" : "RETRY_CLOSURE";
}

namespace {

std::optional<DepthPlane> solve_plane(const std::vector<Point3>& points) {
  // 정규방정식 [Σxx Σxy Σx; Σxy Σyy Σy; Σx Σy n] [a b c] = [Σxz Σyz Σz]. 평균을 빼서 푼다
  // (mm 단위 큰 값의 곱이 쌓여 생기는 반올림 오차를 줄인다).
  const double n = static_cast<double>(points.size());
  double mx = 0, my = 0, mz = 0;
  for (const auto& p : points) mx += p.x, my += p.y, mz += p.z;
  mx /= n, my /= n, mz /= n;
  double sxx = 0, sxy = 0, syy = 0, sxz = 0, syz = 0;
  for (const auto& p : points) {
    const double x = p.x - mx, y = p.y - my, z = p.z - mz;
    sxx += x * x, sxy += x * y, syy += y * y, sxz += x * z, syz += y * z;
  }
  const double det = sxx * syy - sxy * sxy;
  if (!(std::abs(det) > 1e-9 * (sxx * syy + 1))) return std::nullopt;
  const double a = (sxz * syy - syz * sxy) / det;
  const double b = (syz * sxx - sxz * sxy) / det;
  return DepthPlane{a, b, mz - a * mx - b * my};
}

// 평면에서 카메라 쪽(+)으로 떨어진 거리.
double toward_camera_mm(const DepthPlane& plane, const Point3& p) {
  return (plane.a * p.x + plane.b * p.y + plane.c - p.z) /
         std::sqrt(plane.a * plane.a + plane.b * plane.b + 1);
}

double median_of(std::vector<double> values) {
  std::nth_element(values.begin(), values.begin() + values.size() / 2, values.end());
  return values[values.size() / 2];
}

// 맞춘 평면과 그 평면에 남은 점들.
std::optional<std::pair<DepthPlane, std::vector<Point3>>> fit_trimmed(
    std::vector<Point3> points, std::size_t min_points) {
  points.erase(std::remove_if(points.begin(), points.end(),
                              [](const Point3& p) {
                                return !std::isfinite(p.x) || !std::isfinite(p.y) ||
                                       !std::isfinite(p.z) || p.z <= 0;
                              }),
               points.end());
  for (int round = 0; round < 4; ++round) {
    if (points.size() < std::max<std::size_t>(min_points, 3)) return std::nullopt;
    const auto plane = solve_plane(points);
    if (!plane) return std::nullopt;
    std::vector<double> residual;
    residual.reserve(points.size());
    for (const auto& p : points) residual.push_back(toward_camera_mm(*plane, p));
    std::vector<double> spread;
    const double mid = median_of(residual);
    for (double r : residual) spread.push_back(std::abs(r - mid));
    // 뎁스 잡음은 이 거리에서 1~2 mm 라 1.5 mm 아래로는 거르지 않는다.
    const double keep = std::max(1.5, 3 * 1.4826 * median_of(spread));
    std::vector<Point3> kept;
    kept.reserve(points.size());
    for (std::size_t i = 0; i < points.size(); ++i) {
      if (std::abs(residual[i] - mid) <= keep) kept.push_back(points[i]);
    }
    if (kept.size() == points.size() || round == 3) {
      if (kept.size() < std::max<std::size_t>(min_points, 3)) return std::nullopt;
      const auto final_plane = solve_plane(kept);
      if (!final_plane) return std::nullopt;
      return std::make_pair(*final_plane, kept);
    }
    points.swap(kept);
  }
  return std::nullopt;
}

}  // namespace

std::optional<DepthPlane> fit_depth_plane(const std::vector<Point3>& points,
                                          std::size_t min_points) {
  const auto fit = fit_trimmed(points, min_points);
  if (!fit) return std::nullopt;
  return fit->first;
}

std::optional<ClosureMeasure> measure_closure(const DepthPlane& reference,
                                              const std::vector<Point3>& points,
                                              std::size_t min_points) {
  const auto fit = fit_trimmed(points, min_points);
  if (!fit) return std::nullopt;
  const auto& [plane, kept] = *fit;
  std::vector<double> offsets;
  offsets.reserve(kept.size());
  for (const auto& p : kept) offsets.push_back(toward_camera_mm(reference, p));
  const double offset = median_of(offsets);
  // 두 평면의 법선 (a, b, -1) 사이 각도.
  const double dot = reference.a * plane.a + reference.b * plane.b + 1;
  const double norms = std::sqrt(reference.a * reference.a + reference.b * reference.b + 1) *
                       std::sqrt(plane.a * plane.a + plane.b * plane.b + 1);
  const double tilt = std::acos(std::clamp(dot / norms, -1.0, 1.0)) * 180.0 / kPi;
  return ClosureMeasure{offset, std::abs(offset), tilt, kept.size()};
}

}  // namespace packing

