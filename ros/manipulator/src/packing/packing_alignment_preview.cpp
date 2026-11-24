#include "packing_logic.hpp"

#include <algorithm>
#include <cmath>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#include <opencv2/highgui.hpp>
#include <opencv2/imgproc.hpp>
#include <opencv2/videoio.hpp>

namespace {
constexpr char kWindow[] = "Packing alignment | ABKO / D435 RGB";
constexpr const char* kLabels[] = {"BOX LEFT", "BOX RIGHT", "LID LEFT", "LID RIGHT"};

struct Marker {
  cv::Point2d center;
  cv::Vec3b color;
  int area = 0;
};

struct Candidate {
  cv::Point2d center;
  int area;
};

struct Preview {
  cv::Mat hsv;
  std::vector<Marker> markers;
  std::optional<packing::Offset> reference;
  std::array<double, 2> reference_spans{};
  std::string search_status;
};

void sample_sticker(int event, int x, int y, int, void* userdata) {
  auto& preview = *static_cast<Preview*>(userdata);
  if (event != cv::EVENT_LBUTTONDOWN || preview.markers.size() == 4
      || !cv::Rect(0, 0, preview.hsv.cols, preview.hsv.rows).contains({x, y})) return;
  const auto color = preview.hsv.at<cv::Vec3b>(y, x);
  if (color[1] >= 22 && color[2] >= 30) preview.markers.push_back({cv::Point2d(x, y), color});
}

int hue_distance(int a, int b) {
  const int distance = std::abs(a - b);
  return std::min(distance, 180 - distance);
}

using OpposingHues = std::array<int, 2>;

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

std::optional<Candidate> track(const cv::Mat& hsv, const Marker& marker, int min_area,
                               const OpposingHues& opposing) {
  const cv::Point center(cvRound(marker.center.x), cvRound(marker.center.y));
  const cv::Rect roi = cv::Rect(center.x - 45, center.y - 45, 91, 91)
      & cv::Rect(0, 0, hsv.cols, hsv.rows);
  if (roi.empty()) return std::nullopt;
  std::optional<Candidate> closest;
  double limit = 35.0;
  for (const auto& local : candidates(hsv(roi), marker.color, min_area, opposing)) {
    const auto point = local.center + cv::Point2d(roi.tl());
    const double distance = cv::norm(point - marker.center);
    if (distance > limit) continue;
    closest = Candidate{point, local.area};
    limit = distance;
  }
  return closest;
}

std::optional<Candidate> reacquire(const cv::Mat& hsv, const cv::Mat& reduced,
                                   const Marker& marker, int min_area, int& matches,
                                   const std::array<std::optional<Candidate>, 4>& assigned,
                                   std::size_t index, double span, const OpposingHues& opposing) {
  const auto points = candidates(reduced, marker.color, std::max(1, min_area / 4), opposing, false);
  const double scale_x = static_cast<double>(hsv.cols) / reduced.cols;
  const double scale_y = static_cast<double>(hsv.rows) / reduced.rows;
  std::optional<Candidate> result;
  for (const auto& point : points) {
    const double area = point.area * scale_x * scale_y;
    if (marker.area && (area < marker.area * 0.5 || area > marker.area * 2.0)) continue;
    const Marker estimate{{(point.center.x + 0.5) * scale_x - 0.5,
                           (point.center.y + 0.5) * scale_y - 0.5}, marker.color};
    const auto verified = track(hsv, estimate, min_area, opposing);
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
    if (result && cv::norm(result->center - verified->center) < 4) continue;
    if (++matches > 1) return std::nullopt;
    result = verified;
  }
  return result;
}

std::optional<packing::Offset> track_pose(Preview& preview, cv::Mat& frame, int min_area) {
  std::array<std::optional<cv::Point2d>, 4> points;
  std::array<int, 4> areas{};
  std::array<std::optional<Candidate>, 4> local;
  std::array<OpposingHues, 4> opposing;
  cv::Mat reduced;
  preview.search_status.clear();
  for (std::size_t i = 0; i < preview.markers.size(); ++i) {
    const std::size_t other = i < 2 ? 2 : 0;
    opposing[i] = {-1, -1};
    for (std::size_t j = 0; j < opposing[i].size() && other + j < preview.markers.size(); ++j) {
      opposing[i][j] = preview.markers[other + j].color[0];
    }
    local[i] = track(preview.hsv, preview.markers[i], min_area, opposing[i]);
  }
  for (std::size_t i = 0; i < preview.markers.size(); ++i) {
    auto candidate = local[i];
    if (!candidate && preview.markers.size() == points.size()) {
      if (reduced.empty()) {
        // Nearest-neighbor sampling preserves hue across the HSV wraparound.
        cv::resize(preview.hsv, reduced, {}, 0.5, 0.5, cv::INTER_NEAREST);
      }
      int matches = 0;
      candidate = reacquire(preview.hsv, reduced, preview.markers[i], min_area, matches,
                            local, i, preview.reference_spans[i / 2], opposing[i]);
      local[i] = candidate;
      if (!candidate && preview.search_status.empty()) {
        const int hue = preview.markers[i].color[0];
        const bool colors_overlap = std::any_of(opposing[i].begin(), opposing[i].end(),
            [hue](int other_hue) { return other_hue >= 0 && hue_distance(hue, other_hue) <= 2; });
        preview.search_status = std::string(kLabels[i])
            + (colors_overlap ? ": box/lid colors too similar"
                              : matches > 1 ? ": multiple candidates" : ": no matching sticker");
      }
    }
    if (candidate) {
      points[i] = candidate->center;
      areas[i] = candidate->area;
    }
  }
  for (std::size_t i = 0; i < points.size(); ++i) {
    if (!points[i]) continue;
    const auto duplicates = std::count_if(points.begin(), points.end(), [&](const auto& other) {
      return other && cv::norm(*points[i] - *other) < 8;
    });
    if (duplicates == 1) {
      preview.markers[i].center = *points[i];
      if (!preview.markers[i].area) preview.markers[i].area = areas[i];
    }
    cv::circle(frame, *points[i], 7, i < 2 ? cv::Scalar(255, 220, 0) : cv::Scalar(255, 0, 220), 2);
  }
  for (std::size_t i = 0; i < points.size(); ++i) {
    if (!points[i]) return std::nullopt;
    for (std::size_t j = 0; j < i; ++j) {
      if (cv::norm(*points[i] - *points[j]) < 8) {
        preview.search_status = "Sticker candidates overlap";
        return std::nullopt;
      }
    }
  }
  const cv::Point2d box_axis = *points[1] - *points[0];
  const cv::Point2d right = box_axis / cv::norm(box_axis);
  const cv::Point2d down(-right.y, right.x);
  const cv::Point2d lid_axis = *points[3] - *points[2];
  const cv::Point2d delta = (*points[2] + *points[3] - *points[0] - *points[1]) * 0.5;
  const double angle = std::atan2(down.dot(lid_axis), right.dot(lid_axis)) * 180 / CV_PI;
  if (preview.reference && std::abs(std::remainder(angle - (*preview.reference)[2], 360)) >= 90) {
    preview.search_status = "Box and lid sticker order does not match reference";
    return std::nullopt;
  }
  return packing::Offset{right.dot(delta), down.dot(delta), angle};
}

void draw(cv::Mat& frame, const std::string& text, int y) {
  cv::putText(frame, text, {8, y}, cv::FONT_HERSHEY_SIMPLEX, 0.55, {0, 0, 0}, 4, cv::LINE_AA);
  cv::putText(frame, text, {8, y}, cv::FONT_HERSHEY_SIMPLEX, 0.55, {255, 255, 255}, 1, cv::LINE_AA);
}

void run(int camera, int min_area, packing::AlignmentGate& gate) {
  cv::VideoCapture capture(camera);
  if (!capture.isOpened()) throw std::runtime_error("Camera unavailable. Try --camera 1.");
  Preview preview;
  cv::namedWindow(kWindow);
  cv::setMouseCallback(kWindow, sample_sticker, &preview);
  cv::Mat frame;
  while (capture.read(frame)) {
    cv::cvtColor(frame, preview.hsv, cv::COLOR_BGR2HSV);
    const auto pose = track_pose(preview, frame, min_area);
    std::optional<packing::Offset> error;
    std::ostringstream line;
    line.precision(2);
    line << std::fixed;
    if (preview.markers.size() < 4) {
      line << "Click " << kLabels[preview.markers.size()] << " sticker";
    } else if (!pose) {
      line << (preview.search_status.empty() ? "Searching for stickers" : preview.search_status);
    } else if (!preview.reference) {
      line << "Align the lid correctly, then press R";
    } else {
      const auto& ref = *preview.reference;
      error = packing::Offset{(*pose)[0] - ref[0], (*pose)[1] - ref[1],
                              std::remainder((*pose)[2] - ref[2], 360)};
      line << "dX " << (*error)[0] << " px  dY " << (*error)[1]
           << " px  angle " << (*error)[2] << " deg";
    }
    draw(frame, line.str(), 24);
    const auto decision = gate.observe(error);
    std::ostringstream status;
    status << decision.state;
    if (decision.correction) {
      const auto [x, y, yaw] = *decision.correction;
      status.precision(2);
      status << std::fixed << "  X " << x << " mm  Y " << y << " mm  yaw " << yaw << " deg";
    }
    draw(frame, status.str(), 47);
    draw(frame, "R: reference   C: reset   Q: quit", 70);
    cv::imshow(kWindow, frame);
    const int key = cv::waitKey(1) & 0xff;
    if (key == 'q' || key == 'Q' || key == 27 || cv::getWindowProperty(kWindow, cv::WND_PROP_VISIBLE) < 1) return;
    if ((key == 'r' || key == 'R') && pose) {
      preview.reference = pose;
      for (std::size_t pair = 0; pair < preview.reference_spans.size(); ++pair) {
        preview.reference_spans[pair] =
            cv::norm(preview.markers[pair * 2].center - preview.markers[pair * 2 + 1].center);
      }
      gate.observe(std::nullopt);
    } else if (key == 'c' || key == 'C') {
      preview.markers.clear();
      preview.reference.reset();
      preview.reference_spans = {};
      gate.observe(std::nullopt);
    }
  }
  throw std::runtime_error("No camera frame. Check the cable or camera index.");
}
}  // namespace

int main(int argc, char** argv) {
  int camera = 0;
  int min_area = 30;
  std::optional<packing::Calibration> calibration;
  try {
    for (int i = 1; i < argc; ++i) {
      const std::string arg = argv[i];
      if (arg == "--help") {
        std::cout << "packing_alignment_preview [--camera INDEX] [--min-area PIXELS]\n"
                  << "  [--calibration XX XY YX YY YAW_GAIN TOL_MM TOL_DEG MAX_MM MAX_DEG]\n";
        return 0;
      }
      if (arg == "--camera" && i + 1 < argc) camera = std::stoi(argv[++i]);
      else if (arg == "--min-area" && i + 1 < argc) min_area = std::stoi(argv[++i]);
      else if (arg == "--calibration" && i + 9 < argc) {
        std::array<double, 9> values{};
        for (auto& value : values) value = std::stod(argv[++i]);
        calibration = packing::Calibration{{values[0], values[1], values[2], values[3]},
                                            values[4], values[5], values[6], values[7], values[8]};
      } else {
        throw std::invalid_argument("Unknown option or missing values: " + arg);
      }
    }
    if (camera < 0 || min_area < 1) throw std::invalid_argument("Invalid camera index or minimum area.");
    packing::AlignmentGate gate(calibration);
    run(camera, min_area, gate);
    cv::destroyAllWindows();
  } catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
  }
}
