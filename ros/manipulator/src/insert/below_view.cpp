#include "below_view.hpp"

#include <yaml-cpp/yaml.h>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <ctime>
#include <filesystem>
#include <opencv2/imgproc.hpp>
#include <stdexcept>

namespace insert {
namespace {

constexpr double kStartZMin = 195, kStartZMax = 235;
constexpr double kStartXyMm = 15, kStartAngleDeg = 1.5;
constexpr int kMaxCorrections = 2;  // 한 높이에서

YAML::Node Need(const YAML::Node& node, const std::string& key) {
  if (!node[key]) throw std::runtime_error("설정에 '" + key + "' 가 없습니다");
  return node[key];
}

std::vector<double> Numbers(const YAML::Node& node, const std::string& key, size_t count) {
  const auto v = Need(node, key).as<std::vector<double>>();
  if (v.size() != count) throw std::runtime_error("'" + key + "' 는 값 " + std::to_string(count) + "개입니다");
  return v;
}

cv::Rect ToRect(const std::vector<double>& v) { return {int(v[0]), int(v[1]), int(v[2]), int(v[3])}; }

cv::Mat Gray(const cv::Mat& bgr) {
  cv::Mat gray;
  cv::cvtColor(bgr, gray, cv::COLOR_BGR2GRAY);
  return gray;
}

// reference 의 patch 가 current 에서 어디로 갔는지 (pad 안에서)
cv::Point2d Shift(const cv::Mat& reference, const cv::Mat& current, const cv::Rect& patch, int pad) {
  const cv::Rect frame(0, 0, current.cols, current.rows);
  const cv::Rect roi = patch & frame;
  const cv::Rect window = cv::Rect(roi.x - pad, roi.y - pad, roi.width + 2 * pad, roi.height + 2 * pad) & frame;
  cv::Mat result;
  cv::matchTemplate(Gray(current(window)), Gray(reference(roi)), result, cv::TM_CCOEFF_NORMED);
  cv::Point best;
  cv::minMaxLoc(result, nullptr, nullptr, nullptr, &best);
  return {double(best.x - (roi.x - window.x)), double(best.y - (roi.y - window.y))};
}

// 점들에 원을 맞춘다. 많이 벗어난 점은 빼며 되풀이한다. {u, v, r}
std::optional<cv::Vec3d> FitCircle(const std::vector<cv::Point2d>& points) {
  std::vector<cv::Point2d> use = points;
  cv::Vec3d circle;
  for (int round = 0; round < 6; ++round) {
    if (use.size() < 25) return std::nullopt;
    cv::Mat a(int(use.size()), 3, CV_64F), b(int(use.size()), 1, CV_64F), x;
    for (int i = 0; i < a.rows; ++i) {
      a.at<double>(i, 0) = 2 * use[i].x;
      a.at<double>(i, 1) = 2 * use[i].y;
      a.at<double>(i, 2) = 1;
      b.at<double>(i) = use[i].x * use[i].x + use[i].y * use[i].y;
    }
    if (!cv::solve(a, b, x, cv::DECOMP_SVD)) return std::nullopt;
    const double u = x.at<double>(0), v = x.at<double>(1);
    circle = {u, v, std::sqrt(std::max(0.0, x.at<double>(2) + u * u + v * v))};
    std::vector<double> residual;
    for (const auto& p : points) residual.push_back(std::fabs(std::hypot(p.x - u, p.y - v) - circle[2]));
    std::vector<double> sorted = residual;
    std::nth_element(sorted.begin(), sorted.begin() + sorted.size() * 7 / 10, sorted.end());
    const double limit = std::max(1.5, sorted[sorted.size() * 7 / 10]);
    use.clear();
    for (size_t i = 0; i < points.size(); ++i)
      if (residual[i] < limit) use.push_back(points[i]);
  }
  return circle;
}

}  // namespace

Pixel Perspective::ToContact(const Pixel& seen, double z) const {
  const double k = (distance_mm + z - contact_z) / distance_mm;
  return {center.u + (seen.u - center.u) * k, center.v + (seen.v - center.v) * k};
}

Pixel Perspective::AtHeight(const Pixel& at_contact, double z) const {
  const double k = distance_mm / (distance_mm + z - contact_z);
  return {center.u + (at_contact.u - center.u) * k, center.v + (at_contact.v - center.v) * k};
}

cv::Point2d Correction(const ImageJacobian& j, const Pixel& at_contact, const Pixel& tip, double limit_mm) {
  const double eu = tip.u - at_contact.u, ev = tip.v - at_contact.v;
  const double det = j.du_dx * j.dv_dy - j.du_dy * j.dv_dx;
  if (std::fabs(det) < 1.0) throw std::invalid_argument("화면 계수(jacobian)가 잘못됐습니다");
  cv::Point2d d{(j.dv_dy * eu - j.du_dy * ev) / det, (-j.dv_dx * eu + j.du_dx * ev) / det};
  const double length = std::hypot(d.x, d.y);
  if (length > limit_mm) d *= limit_mm / length;
  return d;
}

BelowSettings LoadBelowSettings(const std::string& path, int skewer, BelowSkewer& out) {
  const YAML::Node root = YAML::LoadFile(path);
  BelowSettings s;
  s.frame_file = Need(root, "frame_file").as<std::string>();
  s.reference_image = Need(root, "reference_image").as<std::string>();
  s.session_file = Need(root, "session_file").as<std::string>();
  s.session_max_hours = Need(root, "session_max_hours").as<double>();
  const YAML::Node model = Need(root, "model");
  const auto center = Numbers(model, "center", 2);
  s.model = {{center[0], center[1]}, Need(model, "distance_mm").as<double>(), Need(model, "contact_z").as<double>()};
  s.levels = Need(root, "levels").as<std::vector<double>>();
  const std::pair<const char*, double*> limits[] = {
      {"correct_above_z", &s.correct_above_z}, {"tolerance_px", &s.tolerance_px},
      {"first_step_mm", &s.first_step_mm},     {"step_mm", &s.step_mm},
      {"total_mm", &s.total_mm},               {"max_push_px", &s.max_push_px},
      {"clear_fraction", &s.clear_fraction},   {"camera_shift_px", &s.camera_shift_px},
      {"hole_search_px", &s.hole_search_px}};
  for (const auto& [key, value] : limits) *value = Need(root, key).as<double>();
  s.line_speed = Need(root, "line_speed").as<int>();
  if (s.levels.empty() || s.levels.front() > kStartZMin + 10) throw std::runtime_error("levels 가 잘못됐습니다");
  for (size_t i = 0; i < s.levels.size(); ++i)
    if (s.levels[i] < s.model.contact_z - 1 || (i > 0 && s.levels[i] >= s.levels[i - 1]))
      throw std::runtime_error("levels 는 접촉 높이까지 계속 낮아져야 합니다");

  const YAML::Node k = Need(Need(root, "skewers"), std::to_string(skewer));
  out.number = skewer;
  const auto tip = Numbers(k, "tip", 2), axis = Numbers(k, "axis", 2), j = Numbers(k, "jacobian", 4);
  out.tip = {tip[0], tip[1]};
  out.end_u = Need(k, "end_u").as<double>();
  out.body_side = Need(k, "body_side").as<int>();
  out.jacobian = {j[0], j[1], j[2], j[3]};
  out.axis_u = axis[0] / std::hypot(axis[0], axis[1]);
  out.axis_v = axis[1] / std::hypot(axis[0], axis[1]);
  out.rod_patch = ToRect(Numbers(k, "rod_patch", 4));
  const auto start = Numbers(k, "start_xy", 2), rpy = Numbers(k, "rpy", 3);
  out.start = {start[0], start[1], s.levels.front(), rpy[0], rpy[1], rpy[2]};
  out.clear_regions.clear();
  for (const auto& region : Need(k, "clear_regions")) out.clear_regions.push_back(ToRect(region.as<std::vector<double>>()));
  if (out.clear_regions.empty()) throw std::runtime_error("clear_regions 가 비었습니다");
  return s;
}

void ApplySession(const std::string& path, double max_hours, BelowSkewer& skewer) {
  if (!std::filesystem::exists(path))
    throw std::runtime_error("이번 공정의 꼬챙이 위치가 없습니다. 먼저 rod_session.py measure 를 실행하세요");
  const YAML::Node root = YAML::LoadFile(path);
  const double hours = (double(std::time(nullptr)) - Need(root, "created_unix").as<double>()) / 3600.0;
  if (hours < 0 || hours > max_hours) throw std::runtime_error("저장된 꼬챙이 위치가 오래됐습니다. 다시 재세요");
  const YAML::Node k = Need(Need(root, "skewers"), std::to_string(skewer.number));
  const auto delta = Numbers(k, "delta_mm", 2), shift = Numbers(k, "tip_shift_px", 2);
  skewer.start.x += delta[0];
  skewer.start.y += delta[1];
  skewer.tip.u += shift[0];
  skewer.tip.v += shift[1];
  skewer.end_u += shift[0];
  skewer.rod_patch += cv::Point(int(shift[0]), int(shift[1]));
}

std::optional<Pixel> FindHoleBelow(const cv::Mat& bgr, const BelowSkewer& skewer, const Pixel& near, double search_px) {
  const int reach = int(search_px) + 45;
  const cv::Rect window = cv::Rect(int(near.u) - reach, int(near.v) - reach, 2 * reach, 2 * reach) &
                          cv::Rect(0, 0, bgr.cols, bgr.rows);
  if (window.area() <= 0) return std::nullopt;
  cv::Mat gray;
  cv::GaussianBlur(Gray(bgr(window)), gray, {3, 3}, 0);

  std::optional<Pixel> best;
  double best_score = 0;
  // 짙은 색 면(딸기의 초록 면)은 구멍과 밝기가 비슷하다. 구멍 안 나무가 갈색으로 보이는 것을 따로 뽑는다
  cv::Mat hsv, red, wrap, brown;
  cv::cvtColor(bgr(window), hsv, cv::COLOR_BGR2HSV);
  cv::inRange(hsv, cv::Scalar(0, 28, 0), cv::Scalar(25, 255, 134), red);
  cv::inRange(hsv, cv::Scalar(160, 28, 0), cv::Scalar(180, 255, 134), wrap);
  cv::morphologyEx(red | wrap, brown, cv::MORPH_CLOSE, cv::Mat::ones(7, 7, CV_8U));
  cv::morphologyEx(brown, brown, cv::MORPH_OPEN, cv::Mat::ones(3, 3, CV_8U));

  constexpr int kLevels = 11;  // 밝기 60 ~ 180, 그다음 한 번은 갈색 마스크
  for (int pass = 0; pass <= kLevels; ++pass) {
    const bool by_color = pass == kLevels;
    cv::Mat dark = by_color ? brown.clone() : cv::Mat(gray < 60 + 12 * pass);
    std::vector<std::vector<cv::Point>> contours;
    cv::findContours(dark, contours, cv::RETR_LIST, cv::CHAIN_APPROX_NONE);
    for (const auto& contour : contours) {
      if (contour.size() < 40) continue;
      std::vector<cv::Point2d> points;
      for (const auto& p : contour) {
        const cv::Point2d q(p.x + window.x, p.y + window.y);
        // 막대 몸통 쪽 테두리는 막대가 가리므로 뺀다
        if ((q.x - (skewer.end_u - skewer.body_side * 3)) * skewer.body_side < 0 && q.y > 1) points.push_back(q);
      }
      const auto circle = FitCircle(points);
      if (!circle) continue;
      const double u = (*circle)[0], v = (*circle)[1], r = (*circle)[2];
      const double distance = std::hypot(u - near.u, v - near.v);
      if (r < 20 || r > 38 || distance > search_px) continue;
      // 원둘레의 얼마나를 실제 점이 덮는지와 안팎 밝기 차이로 고른다
      std::vector<bool> seen(36, false);
      for (const auto& p : points)
        if (std::fabs(std::hypot(p.x - u, p.y - v) - r) < 2.0)
          seen[int((std::atan2(p.y - v, p.x - u) + CV_PI) / (2 * CV_PI) * 35.999)] = true;
      const double cover = std::count(seen.begin(), seen.end(), true) / 36.0;
      if (cover < 0.4) continue;
      cv::Mat inside = cv::Mat::zeros(gray.size(), CV_8U), ring = inside.clone();
      const cv::Point c(int(u) - window.x, int(v) - window.y);
      cv::circle(inside, c, int(r * 0.6), 255, -1);
      cv::circle(ring, c, int(r * 1.35), 255, -1);
      cv::circle(ring, c, int(r * 1.12), 0, -1);
      double contrast = cv::mean(gray, ring)[0] - cv::mean(gray, inside)[0];
      if (by_color) {
        // 안은 거의 갈색, 둘레는 채도가 있는 다른 색(과일 면)이어야 한다. 막대가 걸친 부분은 남는 비율로 견딘다
        cv::Mat colored;
        cv::inRange(hsv, cv::Scalar(30, 35, 40), cv::Scalar(100, 255, 255), colored);
        const double filled = cv::mean(brown, inside)[0] / 255.0, around = cv::mean(colored, ring)[0] / 255.0;
        if (filled < 0.8 || around < 0.65) continue;
        contrast = 40.0 * filled * around;
      } else if (contrast < 15) {
        continue;
      }
      const double score = cover * std::min(contrast, 80.0) * (1.0 - 0.5 * distance / (search_px + 1));
      if (score > best_score) {
        best_score = score;
        best = Pixel{u, v};
      }
    }
  }
  return best;
}

double RodPushPx(const cv::Mat& reference, const cv::Mat& bgr, const BelowSkewer& skewer) {
  const cv::Point2d d = Shift(reference, bgr, skewer.rod_patch, 12);
  return std::fabs(-skewer.axis_v * d.x + skewer.axis_u * d.y);
}

double TipShiftPx(const cv::Mat& reference, const cv::Mat& bgr, const BelowSkewer& skewer) {
  const cv::Rect around(int(skewer.tip.u) - 30, int(skewer.tip.v) - 30, 60, 60);
  const cv::Point2d d = Shift(reference, bgr, around, 15);
  return std::hypot(d.x, d.y);
}

double ChangedFraction(const cv::Mat& reference, const cv::Mat& bgr, const std::vector<cv::Rect>& regions) {
  double worst = 0;
  for (const auto& region : regions) {
    const cv::Rect roi = region & cv::Rect(0, 0, bgr.cols, bgr.rows);
    cv::Mat a, b, diff;
    Gray(reference(roi)).convertTo(a, CV_32F);
    Gray(bgr(roi)).convertTo(b, CV_32F);
    diff = b - a;
    diff -= cv::mean(diff)[0];  // 노출 변화는 뺀다
    worst = std::max(worst, cv::countNonZero(cv::abs(diff) > 35) / double(roi.area()));
  }
  return worst;
}

void BelowInsert::MoveTo(double x, double y, double z) {
  const std::string blocked = camera_.Blocked();
  if (!blocked.empty()) throw std::runtime_error("이동하지 않습니다: " + blocked);
  if (!gripper_.Holding()) throw std::runtime_error("과일을 잡고 있지 않습니다");
  arm_.Line(k_.start.At(x, y, z), s_.line_speed);
  if (!gripper_.Holding()) throw std::runtime_error("이동 중 파지 상태가 바뀌었습니다");
  x_ = x;
  y_ = y;
}

BelowLook BelowInsert::LookAt(double z) {
  // 예상 위치: 앞서 잰 접촉 위치가 있으면 그것을, 없으면 막대 끝을 이 높이로 옮긴다
  const Pixel near = s_.model.AtHeight(predicted_.value_or(k_.tip), z);
  const BelowLook seen = camera_.Look(near, predicted_ ? 25.0 : s_.hole_search_px);
  if (!seen.blocked.empty()) throw std::runtime_error("멈춥니다: " + seen.blocked);

  BelowRecord record{x_, y_, z, -1, seen.push_px, seen.hole};
  if (seen.hole) {
    predicted_ = s_.model.ToContact(*seen.hole, z);
    record.error_px = std::hypot(predicted_->u - k_.tip.u, predicted_->v - k_.tip.v);
  }
  log_.Add(record);
  char line[200];
  std::snprintf(line, sizeof(line), "z %.1f x %.2f y %.2f | 접촉 때 어긋남 %s | 막대 밀림 %.1f px", z, x_, y_,
                seen.hole ? (std::to_string(record.error_px).substr(0, 4) + " px").c_str() : "구멍 안 보임",
                seen.push_px);
  user_.Report(line);
  if (seen.push_px > s_.max_push_px) throw std::runtime_error("막대가 한도보다 많이 밀렸습니다");
  return seen;
}

void BelowInsert::Run() {
  const Tcp now = arm_.Current();
  const auto angle = [](double a, double b) { return std::fabs(std::remainder(a - b, 360.0)); };
  if (now.z < kStartZMin || now.z > kStartZMax ||
      std::hypot(now.x - k_.start.x, now.y - k_.start.y) > kStartXyMm || angle(now.rx, k_.start.rx) > kStartAngleDeg ||
      angle(now.ry, k_.start.ry) > kStartAngleDeg || angle(now.rz, k_.start.rz) > kStartAngleDeg)
    throw std::runtime_error("시작 위치가 아닙니다. 과일을 잡고 꼬챙이 위 자세에서 실행하세요");
  x_ = now.x;
  y_ = now.y;
  predicted_.reset();

  for (size_t i = 0; i < s_.levels.size(); ++i) {
    const double z = s_.levels[i];
    MoveTo(i == 0 ? k_.start.x : x_, i == 0 ? k_.start.y : y_, z);
    BelowLook seen = LookAt(z);
    if (i == 0 && !seen.hole) throw std::runtime_error("첫 높이에서 구멍을 찾지 못했습니다");

    for (int n = 0; n < kMaxCorrections && z > s_.correct_above_z && seen.hole; ++n) {
      const Pixel at_contact = s_.model.ToContact(*seen.hole, z);
      if (std::hypot(at_contact.u - k_.tip.u, at_contact.v - k_.tip.v) <= s_.tolerance_px) break;
      const cv::Point2d d = Correction(k_.jacobian, at_contact, k_.tip, i == 0 ? s_.first_step_mm : s_.step_mm);
      if (std::hypot(x_ + d.x - k_.start.x, y_ + d.y - k_.start.y) > s_.total_mm)
        throw std::runtime_error("필요한 보정이 한도를 넘습니다. 파지나 카메라 위치를 확인하세요");
      // 옮긴 뒤 구멍이 보일 곳: 접촉 평면에서 계수만큼 이동
      predicted_ = Pixel{at_contact.u + k_.jacobian.du_dx * d.x + k_.jacobian.du_dy * d.y,
                         at_contact.v + k_.jacobian.dv_dx * d.x + k_.jacobian.dv_dy * d.y};
      MoveTo(x_ + d.x, y_ + d.y, z);
      seen = LookAt(z);
    }
  }
  user_.Report("마지막 높이에 도착. 그리퍼는 닫은 채입니다. 눈으로 확인한 뒤 따로 여세요.");
}

}  // namespace insert
