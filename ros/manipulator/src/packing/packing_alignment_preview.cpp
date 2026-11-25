// Packing alignment preview: watches the four stickers through the wrist camera and
// shows the reference-relative error, the correction the gate would command, and how
// far the lid stickers travel. The travel reading is how the descent's --slip-px limit
// is chosen: press the lid down by hand and read the resting travel.
//
// This build needs no robot. It can save a reference without a TCP, but a guarded
// descent needs one, so take the reference with `packing_tool reference` when the robot
// is connected.
#include "packing_logic.hpp"
#include "packing_reference.hpp"
#include "packing_tracker.hpp"

#include <array>
#include <cstdlib>
#include <iostream>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>

#include <opencv2/highgui.hpp>
#include <opencv2/imgproc.hpp>
#include <opencv2/videoio.hpp>

namespace {
constexpr char kWindow[] = "Packing alignment | ABKO / D435 RGB";

void sample_sticker(int event, int x, int y, int, void* userdata) {
  if (event != cv::EVENT_LBUTTONDOWN) return;
  auto& context = *static_cast<std::pair<packing::StickerTracker*, cv::Mat*>*>(userdata);
  context.first->add(*context.second, x, y);
}

void draw(cv::Mat& frame, const std::string& text, int y) {
  cv::putText(frame, text, {8, y}, cv::FONT_HERSHEY_SIMPLEX, 0.55, {0, 0, 0}, 4, cv::LINE_AA);
  cv::putText(frame, text, {8, y}, cv::FONT_HERSHEY_SIMPLEX, 0.55, {255, 255, 255}, 1, cv::LINE_AA);
}

void run(int camera, int min_area, const std::string& reference_path,
         packing::AlignmentGate& gate) {
  cv::VideoCapture capture(camera);
  if (!capture.isOpened()) throw std::runtime_error("Camera unavailable. Try --camera 1.");
  packing::StickerTracker tracker(min_area);
  cv::Mat hsv;
  auto context = std::make_pair(&tracker, &hsv);
  cv::namedWindow(kWindow);
  cv::setMouseCallback(kWindow, sample_sticker, &context);

  std::string notice;
  if (const auto loaded = packing::load_reference(reference_path)) {
    tracker.restore(*loaded);
    notice = "Loaded " + reference_path + (loaded->tcp ? " (with TCP)" : " (no TCP)");
  } else {
    notice = "No reference at " + reference_path;
  }
  std::cout << notice << '\n';

  cv::Mat frame;
  while (capture.read(frame)) {
    cv::cvtColor(frame, hsv, cv::COLOR_BGR2HSV);
    const auto result = tracker.track(hsv);
    for (std::size_t i = 0; i < result.points.size(); ++i) {
      if (!result.points[i]) continue;
      cv::circle(frame, *result.points[i], 7,
                 i < 2 ? cv::Scalar(255, 220, 0) : cv::Scalar(255, 0, 220), 2);
    }

    const auto error = tracker.alignment_error(result.pose);
    std::ostringstream line;
    line.precision(2);
    line << std::fixed;
    if (tracker.count() < packing::kStickerCount) {
      line << "Click " << packing::kStickerLabels[tracker.count()] << " sticker";
    } else if (!result.pose) {
      line << (result.status.empty() ? "Searching for stickers" : result.status);
    } else if (!tracker.reference()) {
      line << "Align the lid correctly, then press R";
    } else {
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

    std::ostringstream travel;
    travel.precision(2);
    travel << std::fixed << "lid travel ";
    if (const auto moved = tracker.lid_travel_px(result)) travel << *moved << " px";
    else travel << "lost  (a descent stops here)";
    draw(frame, travel.str(), 70);
    draw(frame, "R: save reference   C: reset   Q: quit", 93);
    draw(frame, notice, 116);

    cv::imshow(kWindow, frame);
    const int key = cv::waitKey(1) & 0xff;
    if (key == 'q' || key == 'Q' || key == 27
        || cv::getWindowProperty(kWindow, cv::WND_PROP_VISIBLE) == 0) {
      return;
    }
    if ((key == 'r' || key == 'R') && result.pose) {
      // No robot here, so the reference carries no TCP.
      if (!tracker.capture(*result.pose, std::nullopt)) continue;
      notice = packing::save_reference(reference_path, *tracker.reference())
          ? "Saved " + reference_path + " (no TCP)"
          : "Could not write " + reference_path;
      std::cout << notice << '\n';
      gate.observe(std::nullopt);
    } else if (key == 'c' || key == 'C') {
      // Clears what is on screen; the saved file stays as it is.
      tracker.clear();
      notice = "Reset. " + reference_path + " left untouched";
      gate.observe(std::nullopt);
    }
  }
  throw std::runtime_error("No camera frame. Check the cable or camera index.");
}
}  // namespace

int main(int argc, char** argv) {
  int camera = 0;
  int min_area = 30;
  std::string reference_path = "packing_reference.json";
  if (const char* from_env = std::getenv("FR5_PACKING_REFERENCE")) reference_path = from_env;
  std::optional<packing::Calibration> calibration;
  try {
    for (int i = 1; i < argc; ++i) {
      const std::string arg = argv[i];
      if (arg == "--help") {
        std::cout << "packing_alignment_preview [--camera INDEX] [--min-area PIXELS]\n"
                  << "  [--reference FILE]  (default packing_reference.json,"
                  << " or FR5_PACKING_REFERENCE)\n"
                  << "  [--calibration XX XY YX YY YAW_GAIN TOL_MM TOL_DEG MAX_MM MAX_DEG]\n";
        return 0;
      }
      if (arg == "--camera" && i + 1 < argc) camera = std::stoi(argv[++i]);
      else if (arg == "--min-area" && i + 1 < argc) min_area = std::stoi(argv[++i]);
      else if (arg == "--reference" && i + 1 < argc) reference_path = argv[++i];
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
    if (reference_path.empty()) throw std::invalid_argument("Give a reference file path.");
    packing::AlignmentGate gate(calibration);
    run(camera, min_area, reference_path, gate);
    cv::destroyAllWindows();
  } catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
  }
}
