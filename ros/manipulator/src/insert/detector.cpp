#include "detector.hpp"

#include <algorithm>
#include <cmath>
#include <opencv2/imgproc.hpp>
#include <stdexcept>
#include <vector>

namespace insert {
namespace {

const cv::Scalar kWoodLow(8, 60, 60), kWoodHigh(30, 255, 255);  // 나무 막대 HSV
constexpr int kRodMinWidth = 25;
constexpr int kHoleMinArea = 120;
constexpr int kShiftMargin = 20;

}  // namespace

std::optional<RodLine> RodHoleDetector::FindRod(const cv::Mat& bgr) const {
  const cv::Rect roi = settings_.rod_roi & cv::Rect(0, 0, bgr.cols, bgr.rows);
  if (roi.area() == 0) return std::nullopt;
  cv::Mat hsv, mask;
  cv::cvtColor(bgr(roi), hsv, cv::COLOR_BGR2HSV);
  cv::inRange(hsv, kWoodLow, kWoodHigh, mask);

  std::vector<cv::Point2f> middles;
  std::vector<int> widths;
  for (int y = 0; y < mask.rows; ++y) {
    std::vector<cv::Point> on;
    cv::findNonZero(mask.row(y), on);
    if (on.empty() || on.back().x - on.front().x <= kRodMinWidth) continue;
    middles.emplace_back(float(roi.y + y), float(roi.x + (on.front().x + on.back().x) / 2.0));  // (행, 가운데 u)
    widths.push_back(on.back().x - on.front().x);
  }
  if (middles.size() < 30) return std::nullopt;
  std::vector<int> sorted = widths;
  std::nth_element(sorted.begin(), sorted.begin() + sorted.size() / 2, sorted.end());
  std::vector<cv::Point2f> used;
  for (size_t i = 0; i < middles.size(); ++i)
    if (std::abs(widths[i] - sorted[sorted.size() / 2]) < 8) used.push_back(middles[i]);
  if (used.size() < 30) return std::nullopt;
  cv::Vec4f line;
  cv::fitLine(used, line, cv::DIST_L2, 0, 0.01, 0.01);
  if (std::fabs(line[0]) < 1e-6f) return std::nullopt;
  RodLine out;
  out.slope = line[1] / line[0];
  out.offset = line[3] - out.slope * line[2];
  return out;
}

std::optional<Pixel> RodHoleDetector::FindHole(const cv::Mat& bgr, const Pixel& near) const {
  const int hx = settings_.hole_window_x, hy = settings_.hole_window_y;
  const cv::Rect window(cvRound(near.u) - hx, cvRound(near.v) - hy, 2 * hx, 2 * hy);
  if ((window & cv::Rect(0, 0, bgr.cols, bgr.rows)) != window) return std::nullopt;
  cv::Mat gray, dark, labels, stats, centers;
  cv::cvtColor(bgr(window), gray, cv::COLOR_BGR2GRAY);
  cv::threshold(gray, dark, 0, 255, cv::THRESH_BINARY_INV | cv::THRESH_OTSU);
  const int count = cv::connectedComponentsWithStats(dark, labels, stats, centers);
  int best = 0;
  for (int i = 1; i < count; ++i) {
    const double distance = std::hypot(centers.at<double>(i, 0) - hx, centers.at<double>(i, 1) - hy);
    if (stats.at<int>(i, cv::CC_STAT_AREA) < kHoleMinArea || distance > settings_.hole_max_distance) continue;
    if (best == 0 || stats.at<int>(i, cv::CC_STAT_AREA) > stats.at<int>(best, cv::CC_STAT_AREA)) best = i;
  }
  if (best == 0) return std::nullopt;
  return Pixel{window.x + centers.at<double>(best, 0), window.y + centers.at<double>(best, 1)};
}

double RodHoleDetector::Shift(const cv::Mat& reference, const cv::Mat& current, const cv::Rect& roi) const {
  const cv::Rect search(roi.x - kShiftMargin, roi.y - 5, roi.width + 2 * kShiftMargin, roi.height + 10);
  const cv::Rect all(0, 0, current.cols, current.rows);
  if ((search & all) != search || (roi & all) != roi) throw std::runtime_error("막대 확인 영역이 화면 밖입니다");
  cv::Mat score;
  cv::matchTemplate(current(search), reference(roi), score, cv::TM_CCOEFF_NORMED);
  cv::Point at;
  double best = 0;
  cv::minMaxLoc(score, nullptr, &best, nullptr, &at);
  if (best < 0.8) throw std::runtime_error("막대가 가려졌거나 크게 움직였습니다");
  double x = at.x;
  if (at.x > 0 && at.x < score.cols - 1) {  // 픽셀 사이 값
    const float a = score.at<float>(at.y, at.x - 1), b = score.at<float>(at.y, at.x),
                c = score.at<float>(at.y, at.x + 1);
    if (std::fabs(a - 2 * b + c) > 1e-9f) x += 0.5 * (a - c) / (a - 2 * b + c);
  }
  return x - kShiftMargin;
}

double RodHoleDetector::Deflection(const cv::Mat& reference_bgr, const cv::Mat& bgr) const {
  cv::Mat before, now;
  cv::cvtColor(reference_bgr, before, cv::COLOR_BGR2GRAY);
  cv::cvtColor(bgr, now, cv::COLOR_BGR2GRAY);
  return Shift(before, now, settings_.watch_roi) - Shift(before, now, settings_.still_roi);
}

}  // namespace insert
