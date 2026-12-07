#include "packing_tracker.hpp"

#include <algorithm>
#include <cmath>

#include <opencv2/imgproc.hpp>

namespace packing {

const char* const kStickerLabels[kStickerCount] = {"BOX LEFT", "BOX RIGHT", "LID LEFT",
                                                   "LID RIGHT"};

namespace {
const char* const kPairLabels[2] = {"LEFT", "RIGHT"};
}  // namespace

namespace {

struct Candidate {
  cv::Point2d center;
  int area;
};

using OpposingHues = std::array<int, 2>;

int hue_distance(int a, int b) {
  const int distance = std::abs(a - b);
  return std::min(distance, 180 - distance);
}

std::vector<Candidate> candidates(const cv::Mat& hsv, const cv::Vec3b& color, int min_area,
                                  const OpposingHues& opposing, bool clean_mask = true) {
  cv::Mat mask(hsv.size(), CV_8UC1);
  for (int y = 0; y < hsv.rows; ++y) {
    const auto* pixels = hsv.ptr<cv::Vec3b>(y);
    auto* selected = mask.ptr<unsigned char>(y);
    for (int x = 0; x < hsv.cols; ++x) {
      const int hue = pixels[x][0];
      const int hue_delta = hue_distance(hue, color[0]);
      selected[x] = hue_delta <= 10
          && (opposing[0] < 0 || hue_delta + 2 < hue_distance(hue, opposing[0]))
          && (opposing[1] < 0 || hue_delta + 2 < hue_distance(hue, opposing[1]))
          && pixels[x][1] >= std::max(22, color[1] / 2)
          && pixels[x][2] >= std::max(30, color[2] / 2) ? 255 : 0;
    }
  }
  if (clean_mask) cv::morphologyEx(mask, mask, cv::MORPH_OPEN, cv::Mat::ones(3, 3, CV_8U));
  cv::Mat labels, stats, centroids;
  const int count = cv::connectedComponentsWithStats(mask, labels, stats, centroids);
  std::vector<Candidate> points;
  for (int i = 1; i < count; ++i) {
    const int area = stats.at<int>(i, cv::CC_STAT_AREA);
    if (area < min_area) continue;
    points.push_back({{centroids.at<double>(i, 0), centroids.at<double>(i, 1)}, area});
  }
  return points;
}

std::optional<Candidate> track_near(const cv::Mat& hsv, const cv::Point2d& center,
                                    const cv::Vec3b& color, int min_area,
                                    const OpposingHues& opposing) {
  // Search radius scales with the image width (tuned at 640 px): at a higher resolution
  // the same lid motion covers more pixels.
  const double scale = std::max(1.0, hsv.cols / 640.0);
  const int half = cvRound(45 * scale);
  const cv::Point rounded(cvRound(center.x), cvRound(center.y));
  const cv::Rect roi = cv::Rect(rounded.x - half, rounded.y - half, 2 * half + 1, 2 * half + 1)
      & cv::Rect(0, 0, hsv.cols, hsv.rows);
  if (roi.empty()) return std::nullopt;
  std::optional<Candidate> closest;
  double limit = 35.0 * scale;
  for (const auto& local : candidates(hsv(roi), color, min_area, opposing)) {
    const auto point = local.center + cv::Point2d(roi.tl());
    const double distance = cv::norm(point - center);
    if (distance > limit) continue;
    closest = Candidate{point, local.area};
    limit = distance;
  }
  return closest;
}

std::optional<Candidate> reacquire(const cv::Mat& hsv, const cv::Mat& reduced,
                                   const cv::Vec3b& color, const cv::Point2d& last,
                                   int marker_area, int min_area, int& matches,
                                   const std::array<std::optional<Candidate>, kStickerCount>& assigned,
                                   std::size_t index, double span,
                                   const OpposingHues& opposing) {
  const auto points = candidates(reduced, color, std::max(1, min_area / 4), opposing, false);
  const double scale_x = static_cast<double>(hsv.cols) / reduced.cols;
  const double scale_y = static_cast<double>(hsv.rows) / reduced.rows;
  std::vector<Candidate> found;
  for (const auto& point : points) {
    const double area = point.area * scale_x * scale_y;
    if (marker_area && (area < marker_area * 0.5 || area > marker_area * 2.0)) continue;
    const cv::Point2d estimate{(point.center.x + 0.5) * scale_x - 0.5,
                               (point.center.y + 0.5) * scale_y - 0.5};
    const auto verified = track_near(hsv, estimate, color, min_area, opposing);
    if (!verified) continue;
    const bool occupied = std::any_of(assigned.begin(), assigned.end(), [&](const auto& match) {
      return match && cv::norm(verified->center - match->center) < 8;
    });
    if (occupied) continue;
    const auto& partner = assigned[index ^ 1];
    if (partner && span > 0) {
      const double distance = cv::norm(verified->center - partner->center);
      if (std::abs(distance - span) > std::max(8.0, span * 0.25)) continue;
    }
    if (std::any_of(found.begin(), found.end(), [&](const Candidate& seen) {
          return cv::norm(seen.center - verified->center) < 4;
        })) {
      continue;
    }
    found.push_back(*verified);
  }
  matches = static_cast<int>(found.size());
  if (found.size() == 1) return found.front();
  if (found.size() < 2) return std::nullopt;
  // Several stickers of this color (the lid's left and right share one). Without the
  // partner to check the spacing, take the one clearly nearest to where this sticker was:
  // the lid moves a few tens of pixels between grasps, the two lid stickers sit ~300 px
  // apart.
  std::sort(found.begin(), found.end(), [&](const Candidate& a, const Candidate& b) {
    return cv::norm(a.center - last) < cv::norm(b.center - last);
  });
  if (cv::norm(found[0].center - last) * 2 < cv::norm(found[1].center - last)) {
    matches = 1;
    return found.front();
  }
  return std::nullopt;
}

}  // namespace

StickerTracker::StickerTracker(int min_area, std::size_t sticker_count)
    : min_area_(std::max(1, min_area)), expected_(sticker_count == 2 ? 2 : kStickerCount) {}

const char* StickerTracker::label(std::size_t i) const {
  if (expected_ == 2) return i < 2 ? kPairLabels[i] : "";
  return i < kStickerCount ? kStickerLabels[i] : "";
}

bool StickerTracker::add(const cv::Mat& hsv, int x, int y) {
  if (markers_.size() == expected_ || hsv.empty()
      || !cv::Rect(0, 0, hsv.cols, hsv.rows).contains({x, y})) {
    return false;
  }
  const auto color = hsv.at<cv::Vec3b>(y, x);
  if (color[1] < 22 || color[2] < 30) return false;
  markers_.push_back({cv::Point2d(x, y), color});
  return true;
}

void StickerTracker::clear() {
  markers_.clear();
  reference_.reset();
}

TrackResult StickerTracker::track(const cv::Mat& hsv) {
  TrackResult result;
  if (hsv.empty() || markers_.empty()) return result;

  std::array<int, kStickerCount> areas{};
  std::array<std::optional<Candidate>, kStickerCount> local;
  std::array<OpposingHues, kStickerCount> opposing{};
  cv::Mat reduced;
  for (std::size_t i = 0; i < markers_.size(); ++i) {
    // Box stickers must not match the lid colors, and the other way round. A lone pair
    // has no other colors to keep apart from.
    opposing[i] = {-1, -1};
    if (expected_ == kStickerCount) {
      const std::size_t other = i < 2 ? 2 : 0;
      for (std::size_t j = 0; j < opposing[i].size() && other + j < markers_.size(); ++j) {
        opposing[i][j] = markers_[other + j].color[0];
      }
    }
    // Once the sticker's size is known, smaller blobs of the same color (thin tape, edges)
    // are not candidates: following the nearest one would hop onto them.
    const int min_area = std::max(min_area_, markers_[i].area / 2);
    local[i] = track_near(hsv, markers_[i].center, markers_[i].color, min_area, opposing[i]);
  }
  for (std::size_t i = 0; i < markers_.size(); ++i) {
    auto candidate = local[i];
    if (!candidate && markers_.size() == expected_) {
      if (reduced.empty()) {
        // Nearest-neighbor sampling preserves hue across the HSV wraparound.
        cv::resize(hsv, reduced, {}, 0.5, 0.5, cv::INTER_NEAREST);
      }
      int matches = 0;
      const double span = reference_ ? reference_->spans[i / 2] : 0;
      candidate = reacquire(hsv, reduced, markers_[i].color, markers_[i].center, markers_[i].area,
                            std::max(min_area_, markers_[i].area / 2),
                            matches, local, i, span, opposing[i]);
      local[i] = candidate;
      if (!candidate && result.status.empty()) {
        const int hue = markers_[i].color[0];
        const bool colors_overlap = std::any_of(opposing[i].begin(), opposing[i].end(),
            [hue](int other_hue) { return other_hue >= 0 && hue_distance(hue, other_hue) <= 2; });
        result.status = std::string(label(i))
            + (colors_overlap ? ": box/lid colors too similar"
                              : matches > 1 ? ": multiple candidates" : ": no matching sticker");
      }
    }
    if (candidate) {
      result.points[i] = candidate->center;
      areas[i] = candidate->area;
    }
  }
  for (std::size_t i = 0; i < result.points.size(); ++i) {
    if (!result.points[i]) continue;
    const auto duplicates = std::count_if(result.points.begin(), result.points.end(),
        [&](const auto& other) {
          return other && cv::norm(*result.points[i] - *other) < 8;
        });
    if (duplicates == 1) {
      markers_[i].center = *result.points[i];
      if (!markers_[i].area) markers_[i].area = areas[i];
    }
  }
  if (markers_.size() < expected_) return result;
  for (std::size_t i = 0; i < expected_; ++i) {
    if (!result.points[i]) return result;
    for (std::size_t j = 0; j < i; ++j) {
      if (cv::norm(*result.points[i] - *result.points[j]) < 8) {
        result.status = "Sticker candidates overlap";
        return result;
      }
    }
  }

  if (expected_ == 2) {
    // The wrist camera sees one pair: where it sits and how it is turned in the image.
    const cv::Point2d axis = *result.points[1] - *result.points[0];
    if (cv::norm(axis) < 1) {
      result.status = "Stickers too close to read an axis";
      return result;
    }
    const double angle = std::atan2(axis.y, axis.x) * 180 / CV_PI;
    if (reference_ && std::abs(std::remainder(angle - reference_->pose[2], 360)) >= 90) {
      result.status = "Left and right stickers swapped against reference";
      return result;
    }
    const cv::Point2d middle = (*result.points[0] + *result.points[1]) * 0.5;
    result.pose = Offset{middle.x, middle.y, angle};
    return result;
  }

  const cv::Point2d box_axis = *result.points[1] - *result.points[0];
  const double box_span = cv::norm(box_axis);
  if (box_span < 1) {
    result.status = "Box stickers too close to read an axis";
    return result;
  }
  const cv::Point2d right = box_axis / box_span;
  const cv::Point2d down(-right.y, right.x);
  const cv::Point2d lid_axis = *result.points[3] - *result.points[2];
  const cv::Point2d delta =
      (*result.points[2] + *result.points[3] - *result.points[0] - *result.points[1]) * 0.5;
  const double angle = std::atan2(down.dot(lid_axis), right.dot(lid_axis)) * 180 / CV_PI;
  if (reference_ && std::abs(std::remainder(angle - reference_->pose[2], 360)) >= 90) {
    result.status = "Box and lid sticker order does not match reference";
    return result;
  }
  result.pose = Offset{right.dot(delta), down.dot(delta), angle};
  return result;
}

bool StickerTracker::capture(const Offset& pose, std::optional<TcpPose> tcp) {
  if (markers_.size() != expected_) return false;
  Reference reference;
  reference.count = expected_;
  for (std::size_t i = 0; i < expected_; ++i) {
    reference.stickers[i] = {markers_[i].center.x, markers_[i].center.y,
                             {markers_[i].color[0], markers_[i].color[1], markers_[i].color[2]},
                             markers_[i].area};
  }
  reference.pose = pose;
  for (std::size_t pair = 0; pair < expected_ / 2; ++pair) {
    reference.spans[pair] =
        cv::norm(markers_[pair * 2].center - markers_[pair * 2 + 1].center);
  }
  reference.tcp = tcp;
  reference_ = reference;
  return true;
}

void StickerTracker::restore(const Reference& reference) {
  markers_.clear();
  expected_ = reference.count == 2 ? 2 : kStickerCount;
  for (std::size_t i = 0; i < expected_; ++i) {
    const auto& sticker = reference.stickers[i];
    markers_.push_back({{sticker.x_px, sticker.y_px},
                        cv::Vec3b(static_cast<unsigned char>(sticker.hsv[0]),
                                  static_cast<unsigned char>(sticker.hsv[1]),
                                  static_cast<unsigned char>(sticker.hsv[2])),
                        sticker.area_px});
  }
  reference_ = reference;
}

std::optional<Offset> StickerTracker::alignment_error(const std::optional<Offset>& pose) const {
  if (!pose || !reference_) return std::nullopt;
  const auto& ref = reference_->pose;
  return Offset{(*pose)[0] - ref[0], (*pose)[1] - ref[1],
                std::remainder((*pose)[2] - ref[2], 360)};
}

std::optional<double> StickerTracker::lid_travel_px(const TrackResult& result) const {
  if (!reference_ || expected_ != kStickerCount) return std::nullopt;
  double worst = 0;
  for (std::size_t i = 2; i < kStickerCount; ++i) {
    if (!result.points[i]) return std::nullopt;
    const cv::Point2d from(reference_->stickers[i].x_px, reference_->stickers[i].y_px);
    const double travel = cv::norm(*result.points[i] - from);
    if (!std::isfinite(travel)) return std::nullopt;
    worst = std::max(worst, travel);
  }
  return worst;
}

}  // namespace packing
