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
};

struct Preview {
  cv::Mat hsv;
  std::vector<Marker> markers;
  std::optional<packing::Offset> reference;
};

void sample_sticker(int event, int x, int y, int, void* userdata) {
  auto& preview = *static_cast<Preview*>(userdata);
  if (event != cv::EVENT_LBUTTONDOWN || preview.markers.size() == 4
      || !cv::Rect(0, 0, preview.hsv.cols, preview.hsv.rows).contains({x, y})) return;
  const auto color = preview.hsv.at<cv::Vec3b>(y, x);
  if (color[1] >= 22 && color[2] >= 30) preview.markers.push_back({cv::Point2d(x, y), color});
}

std::optional<cv::Point2d> track(const cv::Mat& hsv, const Marker& marker, int min_area) {
  const cv::Point center(cvRound(marker.center.x), cvRound(marker.center.y));
  const cv::Rect roi = cv::Rect(center.x - 45, center.y - 45, 91, 91)
      & cv::Rect(0, 0, hsv.cols, hsv.rows);
  cv::Mat mask(roi.size(), CV_8UC1);
  for (int y = 0; y < roi.height; ++y) {
    const auto* pixels = hsv.ptr<cv::Vec3b>(roi.y + y) + roi.x;
    auto* selected = mask.ptr<unsigned char>(y);
    for (int x = 0; x < roi.width; ++x) {
      const int hue_delta = std::abs(pixels[x][0] - marker.color[0]);
      selected[x] = std::min(hue_delta, 180 - hue_delta) <= 10
          && pixels[x][1] >= std::max(22, marker.color[1] / 2)
          && pixels[x][2] >= std::max(30, marker.color[2] / 2) ? 255 : 0;
    }
  }
  cv::morphologyEx(mask, mask, cv::MORPH_OPEN, cv::Mat::ones(3, 3, CV_8U));
  cv::Mat labels, stats, centroids;
  const int count = cv::connectedComponentsWithStats(mask, labels, stats, centroids);
  std::optional<cv::Point2d> closest;
  double limit = 35.0;
  for (int i = 1; i < count; ++i) {
    if (stats.at<int>(i, cv::CC_STAT_AREA) < min_area) continue;
    const cv::Point2d point(centroids.at<double>(i, 0) + roi.x,
                           centroids.at<double>(i, 1) + roi.y);
    const double distance = cv::norm(point - marker.center);
    if (distance > limit) continue;
    closest = point;
    limit = distance;
  }
  return closest;
}

std::optional<packing::Offset> track_pose(Preview& preview, cv::Mat& frame, int min_area) {
  std::array<std::optional<cv::Point2d>, 4> points;
  for (std::size_t i = 0; i < preview.markers.size(); ++i) {
    points[i] = track(preview.hsv, preview.markers[i], min_area);
  }
  for (std::size_t i = 0; i < points.size(); ++i) {
    if (!points[i]) continue;
    const auto duplicates = std::count_if(points.begin(), points.end(), [&](const auto& other) {
      return other && cv::norm(*points[i] - *other) < 8;
    });
    if (duplicates == 1) preview.markers[i].center = *points[i];
    cv::circle(frame, *points[i], 7, i < 2 ? cv::Scalar(255, 220, 0) : cv::Scalar(255, 0, 220), 2);
  }
  for (std::size_t i = 0; i < points.size(); ++i) {
    if (!points[i]) return std::nullopt;
    for (std::size_t j = 0; j < i; ++j) {
      if (cv::norm(*points[i] - *points[j]) < 8) return std::nullopt;
    }
  }
  const cv::Point2d box_axis = *points[1] - *points[0];
  const cv::Point2d right = box_axis / cv::norm(box_axis);
  const cv::Point2d down(-right.y, right.x);
  const cv::Point2d lid_axis = *points[3] - *points[2];
  const cv::Point2d delta = (*points[2] + *points[3] - *points[0] - *points[1]) * 0.5;
  return packing::Offset{right.dot(delta), down.dot(delta),
                         std::atan2(down.dot(lid_axis), right.dot(lid_axis)) * 180 / CV_PI};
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
      line << "Sticker lost or overlapping. Move it back or press C.";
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
      gate.observe(std::nullopt);
    } else if (key == 'c' || key == 'C') {
      preview.markers.clear();
      preview.reference.reset();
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
