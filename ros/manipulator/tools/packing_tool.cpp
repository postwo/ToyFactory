// 패킹 도구: 뚜껑을 박스에 눌러 끼우는 하강을 카메라로 감시하며 진행한다 (로봇이 움직인다!).
//
// 하강 → 촬영 → 밀림 판정을 한 흐름으로 돌린다. 손목에 달린 D435 가 뚜껑과 같이 내려가므로,
// 뚜껑이 제대로 눌리고 있으면 뚜껑 스티커는 화면에서 같은 px 에 머문다. px 가 움직이면 뚜껑이
// 박스 벽에 걸린 것이므로 정지한다. 스티커를 놓쳐도 정지한다 (안 보이는 뚜껑은 끼워지는 중이
// 아니다). 판정은 px 만으로 하므로 카메라-플랜지 변환이나 자코비안이 필요 없다.
//
// 정렬은 절대 각도가 아니라 기준 파일 기준의 상대 정렬이다. 손목 D435 가 공구축에서 약 49°
// 기울어져 있어 절대 90° 는 정렬 자세가 아니다.
//
// 하위 명령:
//   reference  --confirm-motion 없이 실행한다. 스티커 4개를 클릭하고 바르게 정렬된 자세에서
//              R 을 누르면 px·HSV·TCP 를 기준 파일(JSON)에 저장한다. 다시 켜면 자동으로 불러온다.
//
//   descend    기준 파일을 불러와 box_approach 의 수직 경로에서 lid_seat 높이까지 한 단계씩
//              내려간다. 각 단계마다 촬영해 판정하고, 임계 이상 움직이거나 스티커를 놓치면 멈춘다.
//              --confirm-motion 이 없으면 촬영·판정만 하고 움직이지 않는다.
//
// 안전 장치:
//   - 공구 2번·작업 0번과 정상 로봇 상태를 먼저 확인한다.
//   - 현재 TCP 가 box_approach 의 수직 경로(XY 10 mm, 각도 2° 안)에 있어야 한다.
//   - 기준 파일의 TCP 에서 --reference-tol-mm 보다 멀면 거부한다 (기준 px 는 그 시점에서만 뜻이 있다).
//   - 한 단계 --step mm, 속도 --vel 1~5 %, 최대 --max-steps 단계.
//   - 정지했을 때 되돌리는 것은 사람이 한다: nudge_tool box-step-up
//
// 실행 예: ./build/packing_tool descend --vel=5 --confirm-motion
#include <chrono>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <utility>
#include <vector>

#include <opencv2/highgui.hpp>
#include <opencv2/imgproc.hpp>
#include <opencv2/videoio.hpp>

#include "command_line.hpp"
#include "motion_controller.hpp"
#include "packing_logic.hpp"
#include "packing_reference.hpp"
#include "packing_ros.hpp"
#include "packing_tracker.hpp"
#include "pose_store.hpp"
#include "robot_session.hpp"

namespace {

constexpr char kWindow[] = "Packing descent | D435 RGB";

double ToDouble(const fr5::CommandLine& cli, const std::string& name) {
  const std::string& text = cli.GetString(name);
  try {
    size_t used = 0;
    const double value = std::stod(text, &used);
    if (used != text.size()) throw std::invalid_argument(text);
    return value;
  } catch (const std::exception&) {
    throw std::invalid_argument("--" + name + " 는 숫자여야 합니다: '" + text + "'");
  }
}

// V4L2 로 열고 해상도를 정한다. 기본 백엔드(GStreamer)는 최대 해상도로 열려 프레임이 크게
// 떨어진다. 기준 px 는 해상도에 묶이므로 reference 와 descend 는 같은 해상도로 실행한다.
// MJPG 로 열면 1280×720 에서도 30 fps 가 나온다 (압축 없는 YUYV 는 10 fps).
bool OpenCamera(cv::VideoCapture& capture, int index, int width, int height) {
  if (!capture.open(index, cv::CAP_V4L2)) return false;
  capture.set(cv::CAP_PROP_FOURCC, cv::VideoWriter::fourcc('M', 'J', 'P', 'G'));
  if (width > 0) capture.set(cv::CAP_PROP_FRAME_WIDTH, width);
  if (height > 0) capture.set(cv::CAP_PROP_FRAME_HEIGHT, height);
  std::cout << "카메라 " << index << ": " << capture.get(cv::CAP_PROP_FRAME_WIDTH) << "x"
            << capture.get(cv::CAP_PROP_FRAME_HEIGHT) << "\n";
  return true;
}

packing::TcpPose ToPackingTcp(const DescPose& tcp) {
  return {tcp.tran.x, tcp.tran.y, tcp.tran.z, tcp.rpy.rx, tcp.rpy.ry, tcp.rpy.rz};
}

// 경로를 벗어난 이유를 사람 말로 바꾼다.
const char* PathReason(const std::string& state) {
  if (state == "OFF_PATH_XY") return "box_approach 에서 XY 로 너무 멀리 떨어져 있습니다";
  if (state == "OFF_PATH_HEIGHT") return "box_approach 보다 높습니다";
  if (state == "OFF_PATH_ANGLE") return "box_approach 와 회전이 다릅니다";
  if (state == "HOLD_SEAT_HEIGHT") return "안착 높이가 box_approach 보다 낮아야 합니다";
  if (state == "HOLD_STEP_SIZE") return "--step 은 0 보다 커야 합니다";
  return "TCP 값을 읽을 수 없습니다";
}

const char* SlipReason(const std::string& state, bool fixed) {
  if (state == "STOP_LID_SLIP") {
    return fixed ? "뚜껑이 로봇보다 많이 움직였습니다 (그리퍼에서 빠지는 중일 수 있습니다)"
                 : "뚜껑이 걸려 화면에서 밀렸습니다";
  }
  if (state == "STOP_LID_SKEW") return "뚜껑 왼쪽과 오른쪽이 다르게 움직였습니다 (한쪽이 걸렸습니다)";
  if (state == "STOP_LID_TILT") return "뚜껑이 기울었습니다";
  if (state == "STOP_LID_STALLED") return "뚜껑이 로봇을 따라 내려오지 않았습니다 (걸렸거나 들렸습니다)";
  return "뚜껑 스티커를 놓쳤습니다 (검출 실패는 정지로 봅니다)";
}

class Camera {
 public:
  Camera(int index, int width, int height, int warmup_frames, bool show) : show_(show) {
    if (!OpenCamera(capture_, index, width, height)) {
      throw std::invalid_argument("카메라를 열 수 없습니다 (--camera " + std::to_string(index) + ")");
    }
    if (show_) cv::namedWindow(kWindow);
    cv::Mat discarded;
    // 자동 노출이 자리를 잡기 전 프레임으로는 색을 판정하지 않는다.
    for (int i = 0; i < warmup_frames; ++i) capture_.read(discarded);
  }

  // 지금 프레임 한 장을 받아 HSV 로 바꾼다. 실패하면 false.
  // 단계 사이에는 읽지 않으므로 드라이버 큐에 하강 전 프레임이 쌓여 있다. 그대로 읽으면
  // 몇 단계 전 영상으로 판정하므로(실측: 약 4단계 늦음) 쌓인 프레임을 먼저 버린다.
  // 연속으로 여러 장을 읽을 때는 첫 장만 비우면 된다 (flush=false).
  bool Grab(bool flush = true) {
    if (flush) {
      for (int i = 0; i < kStaleFrames; ++i) capture_.grab();
    }
    if (!capture_.read(frame_) || frame_.empty()) return false;
    cv::cvtColor(frame_, hsv_, cv::COLOR_BGR2HSV);
    return true;
  }

  const cv::Mat& hsv() const { return hsv_; }

  void Show(const packing::TrackResult& result, const std::string& text) {
    if (!show_ || frame_.empty()) return;
    for (std::size_t i = 0; i < result.points.size(); ++i) {
      if (!result.points[i]) continue;
      cv::circle(frame_, *result.points[i], 7,
                 i < 2 ? cv::Scalar(255, 220, 0) : cv::Scalar(255, 0, 220), 2);
    }
    cv::putText(frame_, text, {8, 24}, cv::FONT_HERSHEY_SIMPLEX, 0.55, {0, 0, 0}, 4, cv::LINE_AA);
    cv::putText(frame_, text, {8, 24}, cv::FONT_HERSHEY_SIMPLEX, 0.55, {255, 255, 255}, 1,
                cv::LINE_AA);
    cv::imshow(kWindow, frame_);
    cv::waitKey(1);
  }

 private:
  // V4L2 기본 버퍼(4장)보다 넉넉히 버린다.
  static constexpr int kStaleFrames = 6;
  cv::VideoCapture capture_;
  cv::Mat frame_, hsv_;
  bool show_;
};

class PackingTool {
 public:
  explicit PackingTool(const fr5::CommandLine& cli) : cli_(cli) {}

  int Run() {
    if (cli_.command() == "reference") return RunReference();
    if (cli_.command() == "descend") return RunDescend();
    if (cli_.command() == "calibrate") return RunCalibrate();
    if (cli_.command() == "align") return RunAlign();
    std::cerr << "[오류] 알 수 없는 명령: " << cli_.command() << "\n";
    return 2;
  }

 private:
  // 바르게 정렬된 자세에서 스티커 px·HSV 와 그때의 TCP 를 기준 파일에 저장한다.
  int RunReference() {
    const std::string path = cli_.GetString("reference-file");
    packing::StickerTracker tracker(cli_.GetInt("min-area"));
    if (const auto loaded = packing::load_reference(path)) {
      tracker.restore(*loaded);
      std::cout << "기존 기준을 불러왔습니다: " << path << "\n";
    }

    cv::VideoCapture capture;
    if (!OpenCamera(capture, cli_.GetInt("camera"), cli_.GetInt("width"), cli_.GetInt("height"))) {
      std::cerr << "[오류] 카메라를 열 수 없습니다 (--camera " << cli_.GetInt("camera") << ")\n";
      return 1;
    }
    fr5::RobotSession session(cli_.GetString("ip"));
    if (!session.Connect()) return 1;
    session.Exit(CaptureReference(session, capture, tracker, path));
  }

  int CaptureReference(fr5::RobotSession& session, cv::VideoCapture& capture,
                       packing::StickerTracker& tracker, const std::string& path) {
    fr5::MotionController motion(session.robot());
    if (!motion.RequireExpectedTool()) return 1;
    cv::Mat frame, hsv;
    auto context = std::make_pair(&tracker, &hsv);
    cv::namedWindow(kWindow);
    cv::setMouseCallback(kWindow, OnClick, &context);
    std::cout << "스티커를 박스 왼쪽·오른쪽, 뚜껑 왼쪽·오른쪽 순서로 클릭하고, 바르게 정렬된"
              << " 자세에서 R 을 누르세요. Q 로 끝냅니다.\n";
    while (capture.read(frame)) {
      if (frame.empty()) continue;
      cv::cvtColor(frame, hsv, cv::COLOR_BGR2HSV);
      const auto result = tracker.track(hsv);
      std::ostringstream line;
      if (tracker.count() < packing::kStickerCount) {
        line << "Click " << packing::kStickerLabels[tracker.count()] << " sticker";
      } else if (!result.pose) {
        line << (result.status.empty() ? "Searching for stickers" : result.status);
      } else {
        line << "Align the lid correctly, then press R";
      }
      for (std::size_t i = 0; i < result.points.size(); ++i) {
        if (!result.points[i]) continue;
        cv::circle(frame, *result.points[i], 7,
                   i < 2 ? cv::Scalar(255, 220, 0) : cv::Scalar(255, 0, 220), 2);
      }
      cv::putText(frame, line.str(), {8, 24}, cv::FONT_HERSHEY_SIMPLEX, 0.55, {0, 0, 0}, 4,
                  cv::LINE_AA);
      cv::putText(frame, line.str(), {8, 24}, cv::FONT_HERSHEY_SIMPLEX, 0.55, {255, 255, 255}, 1,
                  cv::LINE_AA);
      cv::imshow(kWindow, frame);
      const int key = cv::waitKey(1) & 0xff;
      if (key == 'q' || key == 'Q' || key == 27
          || cv::getWindowProperty(kWindow, cv::WND_PROP_VISIBLE) == 0) {
        std::cout << "저장하지 않고 끝냈습니다.\n";
        return 0;
      }
      if (key == 'c' || key == 'C') tracker.clear();
      if (key != 'r' && key != 'R') continue;
      if (!result.pose) {
        std::cout << "네 스티커가 모두 보일 때 R 을 누르세요.\n";
        continue;
      }
      // 한 프레임의 각도는 ±0.3° 쯤 흔들려서, 그대로 저장하면 그 오차가 기준이 된다
      // (고정 카메라에서는 rz 로 0.6° 넘게 틀어진다). 여러 장의 중앙값을 기준으로 삼는다.
      const int frames = cli_.GetInt("measure-frames");
      std::array<std::vector<double>, 3> samples;
      for (int i = 0; i < frames && capture.read(frame); ++i) {
        if (frame.empty()) continue;
        cv::cvtColor(frame, hsv, cv::COLOR_BGR2HSV);
        const auto sample = tracker.track(hsv);
        if (!sample.pose) continue;
        for (std::size_t axis = 0; axis < samples.size(); ++axis) {
          samples[axis].push_back((*sample.pose)[axis]);
        }
      }
      if (samples[0].size() * 2 < static_cast<std::size_t>(frames)) {
        std::cout << "스티커 4개를 안정적으로 읽지 못했습니다. 다시 R 을 누르세요.\n";
        continue;
      }
      packing::Offset median{};
      for (std::size_t axis = 0; axis < samples.size(); ++axis) {
        auto& values = samples[axis];
        std::nth_element(values.begin(), values.begin() + values.size() / 2, values.end());
        median[axis] = values[values.size() / 2];
      }
      fr5::TaughtPose now;
      if (!motion.ReadCurrent(now)) return 1;
      if (!tracker.capture(median, ToPackingTcp(now.tcp))) continue;
      std::cout << std::fixed << std::setprecision(2) << "기준 정렬 (" << samples[0].size()
                << "장 중앙값): " << FormatOffset(median) << "\n";
      if (!packing::save_reference(path, *tracker.reference())) {
        std::cerr << "[오류] 기준 파일을 쓸 수 없습니다: " << path << "\n";
        return 1;
      }
      std::cout << std::fixed << std::setprecision(3) << "기준을 저장했습니다: " << path
                << "\n  TCP x " << now.tcp.tran.x << " y " << now.tcp.tran.y << " z "
                << now.tcp.tran.z << " mm\n";
      return 0;
    }
    std::cerr << "[오류] 카메라 영상이 끊겼습니다.\n";
    return 1;
  }

  static void OnClick(int event, int x, int y, int, void* userdata) {
    if (event != cv::EVENT_LBUTTONDOWN) return;
    auto& context = *static_cast<std::pair<packing::StickerTracker*, cv::Mat*>*>(userdata);
    context.first->add(*context.second, x, y);
  }

  // ── XY·회전 보정 ──────────────────────────────────────────────────────────────
  //
  // 정렬 오차(뚜껑이 박스에 대해 기준에서 벗어난 dx px, dy px, 각도)를 로봇 보정량(mm, °)으로
  // 바꾸는 행렬은 카메라 위치마다 다르다. calibrate 가 box_approach 주변에서 X·Y·rz 를 조금씩
  // 움직여 재고, align 이 그 행렬로 보정한다. 둘 다 box_approach 의 수직 경로 범위(XY 10 mm,
  // 각도 2°) 안에서만 움직인다.

  // 기준 파일을 읽는다. 없거나 TCP 가 없으면 이유를 알리고 비운다.
  std::optional<packing::Reference> LoadReference() {
    const std::string path = cli_.GetString("reference-file");
    auto reference = packing::load_reference(path);
    if (!reference) {
      std::cerr << "[오류] 기준 파일을 읽을 수 없습니다: " << path
                << "\n       packing_tool reference 로 먼저 기준을 잡으세요.\n";
      return std::nullopt;
    }
    if (!reference->tcp) {
      std::cerr << "[오류] 기준 파일에 TCP 가 없습니다. packing_tool reference 로 다시 잡으세요.\n";
      return std::nullopt;
    }
    return reference;
  }

  // 정렬 오차를 frames 장 읽어 축마다 중앙값을 낸다. 절반 넘게 못 읽으면 비운다.
  static std::optional<packing::Offset> MeasureAlignment(Camera& camera,
                                                         packing::StickerTracker& tracker,
                                                         int frames, const std::string& label) {
    std::vector<packing::Offset> samples;
    for (int i = 0; i < frames; ++i) {
      if (!camera.Grab(i == 0)) return std::nullopt;
      const auto result = tracker.track(camera.hsv());
      camera.Show(result, label);
      if (const auto error = tracker.alignment_error(result.pose)) samples.push_back(*error);
    }
    if (samples.size() * 2 < static_cast<std::size_t>(frames)) return std::nullopt;
    packing::Offset median{};
    for (std::size_t axis = 0; axis < median.size(); ++axis) {
      std::vector<double> values;
      for (const auto& sample : samples) values.push_back(sample[axis]);
      std::nth_element(values.begin(), values.begin() + values.size() / 2, values.end());
      median[axis] = values[values.size() / 2];
    }
    return median;
  }

  static std::string FormatOffset(const packing::Offset& e) {
    std::ostringstream text;
    text << std::fixed << std::setprecision(2) << "dX " << e[0] << " dY " << e[1] << " px, "
         << e[2] << " deg";
    return text.str();
  }

  // 보정 파일: 주석(#) 줄 뒤에 "xx xy yx yy yaw_gain weakest_px_per_mm" 한 줄.
  bool SaveCalibration(const packing::CorrectionTerms& c, const DescPose& at) {
    std::ofstream out(cli_.GetString("calibration-file"));
    if (!out) return false;
    out << std::setprecision(10)
        << "# packing XY·rz correction: mm per px (xx xy yx yy), deg per deg, weakest px/mm\n"
        << "# measured at TCP " << at.tran.x << " " << at.tran.y << " " << at.tran.z
        << " with reference " << cli_.GetString("reference-file") << "\n"
        << c.mm_per_px[0] << " " << c.mm_per_px[1] << " " << c.mm_per_px[2] << " "
        << c.mm_per_px[3] << " " << c.yaw_gain << " " << c.weakest_px_per_mm << "\n";
    return static_cast<bool>(out);
  }

  std::optional<packing::CorrectionTerms> LoadCalibration() const {
    std::ifstream in(cli_.GetString("calibration-file"));
    std::string line;
    while (std::getline(in, line)) {
      if (line.empty() || line[0] == '#') continue;
      std::istringstream values(line);
      packing::CorrectionTerms c{};
      if (!(values >> c.mm_per_px[0] >> c.mm_per_px[1] >> c.mm_per_px[2] >> c.mm_per_px[3]
                   >> c.yaw_gain >> c.weakest_px_per_mm)) {
        return std::nullopt;
      }
      for (double v : {c.mm_per_px[0], c.mm_per_px[1], c.mm_per_px[2], c.mm_per_px[3],
                       c.yaw_gain}) {
        if (!std::isfinite(v)) return std::nullopt;
      }
      return c;
    }
    return std::nullopt;
  }

  // 보정량(mm, °): 정렬 오차를 지우는 X·Y·rz 이동.
  static packing::Offset CorrectionFor(const packing::CorrectionTerms& c,
                                       const packing::Offset& e) {
    return {c.mm_per_px[0] * e[0] + c.mm_per_px[1] * e[1],
            c.mm_per_px[2] * e[0] + c.mm_per_px[3] * e[1], c.yaw_gain * e[2]};
  }

  // 보정 범위: box_approach 에서 XY --align-max-mm, 각도 --align-max-deg, 높이 +2 mm 안.
  // 그리퍼가 뚜껑의 어디를 물었는지에 따라 맞는 위치가 수십 mm 달라지므로 범위를 옵션으로 둔다.
  // 넘으면 움직이지 않는다 (크게 어긋난 것은 다시 집는 편이 안전하다).
  bool OnApproachPath(const DescPose& pose, const fr5::TaughtPose& approach,
                      std::string& state) const {
    state = packing::check_on_approach_path(ToPackingTcp(pose), ToPackingTcp(approach.tcp),
                                            ToDouble(cli_, "align-max-mm"), 2.0,
                                            ToDouble(cli_, "align-max-deg"));
    return state == "ON_PATH";
  }

  std::string AlignRange() const {
    std::ostringstream text;
    text << "XY " << cli_.GetString("align-max-mm") << " mm, " << cli_.GetString("align-max-deg")
         << "°";
    return text.str();
  }

  // calibrate · align 이 함께 쓰는 준비: 기준·접근 자세·카메라·로봇 연결과 시작 자세 확인.
  struct Setup {
    packing::StickerTracker tracker;
    fr5::TaughtPose approach;
  };

  std::optional<Setup> Prepare() {
    const int vel = cli_.GetInt("vel");
    if (vel < 1 || vel > 5 || vel > cli_.GetInt("vel-max")) {
      std::cerr << "[오류] 보정 이동은 --vel 1~5 범위만 허용합니다.\n";
      return std::nullopt;
    }
    const auto reference = LoadReference();
    if (!reference) return std::nullopt;
    fr5::PoseStore store(cli_.GetString("pose-file"));
    store.Load();
    const auto* approach = store.Find(cli_.GetString("approach-pose"));
    if (!approach) {
      std::cerr << "[오류] 접근 자세가 없습니다: " << cli_.GetString("approach-pose") << "\n";
      return std::nullopt;
    }
    Setup setup{packing::StickerTracker(cli_.GetInt("min-area")), *approach};
    setup.tracker.restore(*reference);
    return setup;
  }

  bool ReadyAtApproach(fr5::MotionController& motion, fr5::RobotSession& session,
                       const fr5::TaughtPose& approach, fr5::TaughtPose& now) {
    ROBOT_STATE_PKG state{};
    if (session.robot().GetRobotRealTimeState(&state) != 0
        || state.tool != motion.expected_tool() || state.user != 0
        || state.main_code != 0 || state.sub_code != 0) {
      std::cerr << "[오류] 공구 " << motion.expected_tool()
                << "번·작업 0번과 정상 로봇 상태를 확인하세요.\n";
      return false;
    }
    if (!motion.ReadCurrent(now)) return false;
    std::string path_state;
    if (!OnApproachPath(now.tcp, approach, path_state)) {
      std::cerr << "[오류] " << PathReason(path_state) << " (" << path_state
                << "). box_approach 에서 보정 범위(" << AlignRange() << ") 안에서 실행하세요.\n";
      return false;
    }
    return true;
  }

  // box_approach 주변에서 X·Y·rz 를 조금씩 움직여 정렬 오차가 어떻게 변하는지 재고, 보정
  // 행렬을 파일에 저장한다. 중심 차분((+) - (-)) / 2δ 로 재서 그 사이의 느린 흔들림은 상쇄된다.
  int RunCalibrate() {
    auto setup = Prepare();
    if (!setup) return 1;
    const double move_mm = ToDouble(cli_, "cal-mm");
    const double turn_deg = ToDouble(cli_, "cal-deg");
    if (!(move_mm > 0) || move_mm > 9 || !(turn_deg > 0) || turn_deg > 1.9) {
      std::cerr << "[오류] --cal-mm 은 0~9 mm, --cal-deg 는 0~1.9° 여야 합니다 (접근 경로 범위 안).\n";
      return 2;
    }
    Camera camera(cli_.GetInt("camera"), cli_.GetInt("width"), cli_.GetInt("height"),
                  cli_.GetInt("warmup-frames"), cli_.Flag("show"));
    fr5::RobotSession session(cli_.GetString("ip"));
    if (!session.Connect()) return 1;
    session.Exit(Calibrate(session, camera, *setup, move_mm, turn_deg));
  }

  int Calibrate(fr5::RobotSession& session, Camera& camera, Setup& setup, double move_mm,
                double turn_deg) {
    fr5::MotionController motion(session.robot());
    fr5::TaughtPose center;
    if (!ReadyAtApproach(motion, session, setup.approach, center)) return 1;

    struct Probe {
      const char* name;
      int axis;  // 0 x, 1 y, 2 rz
      double amount;
    };
    const std::array<Probe, 6> probes{{{"X +", 0, move_mm}, {"X -", 0, -move_mm},
                                       {"Y +", 1, move_mm}, {"Y -", 1, -move_mm},
                                       {"rz +", 2, turn_deg}, {"rz -", 2, -turn_deg}}};
    std::cout << std::fixed << std::setprecision(3) << "중심 TCP x " << center.tcp.tran.x
              << " y " << center.tcp.tran.y << " z " << center.tcp.tran.z << " rz "
              << center.tcp.rpy.rz << "\n"
              << "X·Y ±" << move_mm << " mm, rz ±" << turn_deg
              << "° 를 차례로 움직였다가 중심으로 돌아옵니다 (속도 " << cli_.GetInt("vel")
              << " %).\n";
    for (const auto& probe : probes) {
      DescPose target = center.tcp;
      (probe.axis == 0 ? target.tran.x : probe.axis == 1 ? target.tran.y : target.rpy.rz) +=
          probe.amount;
      // rz 는 ±180° 로 감싼다 (179.96° + 1.5° 를 181.46° 로 보내면 역운동학이 거부한다).
      target.rpy.rz = std::remainder(target.rpy.rz, 360.0);
      std::string state;
      if (!OnApproachPath(target, setup.approach, state)) {
        std::cerr << "[오류] " << probe.name << " 목표가 보정 범위(" << AlignRange()
                  << ")를 벗어납니다 (" << state
                  << "). 움직이지 않았습니다.\n";
        return 1;
      }
      if (!motion.HasIkSolution(target)) {
        std::cerr << "[오류] " << probe.name << " 목표에 역운동학 해가 없습니다.\n";
        return 1;
      }
    }
    if (!cli_.Flag("confirm-motion")) {
      std::cout << "계획만 출력했습니다. 움직이려면 --confirm-motion 을 붙이세요.\n";
      return 0;
    }

    const int frames = cli_.GetInt("measure-frames");
    const int vel = cli_.GetInt("vel");
    const auto settle = std::chrono::milliseconds(cli_.GetInt("settle-ms"));
    const auto start = MeasureAlignment(camera, setup.tracker, frames, "calibrate: center");
    if (!start) {
      std::cerr << "[오류] 중심에서 스티커 4개를 읽지 못했습니다. 움직이지 않았습니다.\n";
      return 1;
    }
    std::cout << "중심      " << FormatOffset(*start) << "\n";

    std::array<packing::Offset, 6> seen{};
    for (std::size_t i = 0; i < probes.size(); ++i) {
      DescPose target = center.tcp;
      (probes[i].axis == 0 ? target.tran.x
                           : probes[i].axis == 1 ? target.tran.y : target.rpy.rz) +=
          probes[i].amount;
      target.rpy.rz = std::remainder(target.rpy.rz, 360.0);
      if (!motion.MoveLinearTo(target, vel)) return 1;
      std::this_thread::sleep_for(settle);
      const auto error = MeasureAlignment(camera, setup.tracker, frames,
                                          std::string("calibrate: ") + probes[i].name);
      if (!motion.MoveLinearTo(center.tcp, vel)) return 1;
      std::this_thread::sleep_for(settle);
      if (!error) {
        std::cerr << "[오류] " << probes[i].name
                  << " 에서 스티커 4개를 읽지 못했습니다. 중심으로 돌아왔습니다.\n";
        return 1;
      }
      seen[i] = *error;
      std::cout << std::left << std::setw(10) << probes[i].name << std::right
                << FormatOffset(*error) << "\n";
    }
    const auto end = MeasureAlignment(camera, setup.tracker, frames, "calibrate: center");
    if (end) {
      std::cout << "중심(끝)  " << FormatOffset(*end) << "  (처음과 차이 dX "
                << std::setprecision(2) << (*end)[0] - (*start)[0] << " dY "
                << (*end)[1] - (*start)[1] << " px)\n";
    }

    const auto slope = [&](std::size_t plus, double amount) {
      packing::Offset d{};
      for (std::size_t a = 0; a < d.size(); ++a) {
        const double change = a == 2 ? std::remainder(seen[plus][a] - seen[plus + 1][a], 360.0)
                                     : seen[plus][a] - seen[plus + 1][a];
        d[a] = change / (2 * amount);
      }
      return d;
    };
    const packing::Sensitivity sensitivity{slope(0, move_mm), slope(2, move_mm),
                                           slope(4, turn_deg)};
    std::cout << std::setprecision(3) << "감도 (정렬 오차 dX px, dY px, deg 의 변화량)\n"
              << "  X  1 mm 당: " << sensitivity.per_x_mm[0] << ", " << sensitivity.per_x_mm[1]
              << ", " << sensitivity.per_x_mm[2] << "\n"
              << "  Y  1 mm 당: " << sensitivity.per_y_mm[0] << ", " << sensitivity.per_y_mm[1]
              << ", " << sensitivity.per_y_mm[2] << "\n"
              << "  rz 1° 당  : " << sensitivity.per_rz_deg[0] << ", "
              << sensitivity.per_rz_deg[1] << ", " << sensitivity.per_rz_deg[2] << "\n";

    const auto terms = packing::correction_from_sensitivity(
        sensitivity, ToDouble(cli_, "min-px-per-mm"), 0.2);
    if (!terms) {
      std::cerr << "[오류] 카메라에서 X·Y 가 충분히 구별되지 않거나 회전이 거의 보이지 않습니다."
                << "\n       (가장 약한 방향이 --min-px-per-mm 보다 작거나, rz 1° 당 0.2° 미만)."
                << " 카메라 위치를 바꿔야 합니다.\n";
      return 1;
    }
    std::cout << "가장 약한 방향 감도 " << terms->weakest_px_per_mm << " px/mm\n";
    if (!SaveCalibration(*terms, center.tcp)) {
      std::cerr << "[오류] 보정 파일을 쓸 수 없습니다: " << cli_.GetString("calibration-file")
                << "\n";
      return 1;
    }
    std::cout << "보정 파일을 저장했습니다: " << cli_.GetString("calibration-file") << "\n";
    return 0;
  }

  // 정렬 오차를 재서 보정량만큼 X·Y·rz 를 옮기고, 허용 범위 안에 들 때까지 되풀이한다.
  int RunAlign() {
    auto setup = Prepare();
    if (!setup) return 1;
    const auto terms = LoadCalibration();
    if (!terms) {
      std::cerr << "[오류] 보정 파일을 읽을 수 없습니다: " << cli_.GetString("calibration-file")
                << "\n       packing_tool calibrate 로 먼저 재세요.\n";
      return 1;
    }
    Camera camera(cli_.GetInt("camera"), cli_.GetInt("width"), cli_.GetInt("height"),
                  cli_.GetInt("warmup-frames"), cli_.Flag("show"));
    fr5::RobotSession session(cli_.GetString("ip"));
    if (!session.Connect()) return 1;
    session.Exit(Align(session, camera, *setup, *terms));
  }

  int Align(fr5::RobotSession& session, Camera& camera, Setup& setup,
            const packing::CorrectionTerms& terms) {
    fr5::MotionController motion(session.robot());
    fr5::TaughtPose now;
    if (!ReadyAtApproach(motion, session, setup.approach, now)) return 1;
    const double tol_mm = ToDouble(cli_, "align-tol-mm");
    const double tol_deg = ToDouble(cli_, "align-tol-deg");
    const int vel = cli_.GetInt("vel");
    const int frames = cli_.GetInt("measure-frames");
    const int iterations = cli_.GetInt("max-iterations");
    const bool align_rz = cli_.Flag("align-rz");

    for (int round = 1; round <= iterations; ++round) {
      const auto error = MeasureAlignment(camera, setup.tracker, frames, "align");
      if (!error) {
        std::cerr << "[오류] 스티커 4개를 읽지 못했습니다. 움직이지 않았습니다.\n";
        return 1;
      }
      // 고정 카메라는 회전을 0.4배쯤으로만 보여서 각도 오차가 보정에서 2.5배로 커진다.
      // --align-rz 가 없으면 회전은 box_approach 에서 맞춘 값으로 두고 XY 만 맞춘다.
      auto c = CorrectionFor(terms, *error);
      if (!align_rz) {
        c[2] = std::remainder(setup.approach.tcp.rpy.rz - now.tcp.rpy.rz, 360.0);
      }
      const double distance = std::hypot(c[0], c[1]);
      std::cout << std::fixed << std::setprecision(2) << round << "회  " << FormatOffset(*error)
                << "  → 보정 X " << c[0] << " Y " << c[1] << " mm, rz " << c[2] << "°"
                << (align_rz ? "" : " (box_approach 회전으로)") << "\n";
      if (distance <= tol_mm && std::abs(c[2]) <= tol_deg) {
        std::cout << "정렬됐습니다 (허용 " << tol_mm << " mm, " << tol_deg << "°).\n";
        return 0;
      }
      DescPose target = now.tcp;
      target.tran.x += c[0];
      target.tran.y += c[1];
      target.rpy.rz = std::remainder(target.rpy.rz + c[2], 360.0);
      std::string state;
      if (!OnApproachPath(target, setup.approach, state)) {
        std::cerr << "[오류] 보정 목표가 box_approach 에서 보정 범위(" << AlignRange()
                  << ")를 벗어납니다 (" << state
                  << ").\n       뚜껑을 다시 집거나 리모 위치를 확인하세요. 움직이지 않았습니다.\n";
        return 1;
      }
      if (!cli_.Flag("confirm-motion")) {
        std::cout << "계획만 출력했습니다. 움직이려면 --confirm-motion 을 붙이세요.\n";
        return 0;
      }
      if (!motion.MoveLinearTo(target, vel)) return 1;
      std::this_thread::sleep_for(std::chrono::milliseconds(cli_.GetInt("settle-ms")));
      if (!motion.ReadCurrent(now)) return 1;
    }
    std::cerr << "[오류] " << iterations << "회 안에 정렬되지 않았습니다.\n";
    return 1;
  }

  // 하강 → 촬영 → 판정을 한 흐름으로 돌린다.
  int RunDescend() {
    const int vel = cli_.GetInt("vel");
    if (vel < 1 || vel > 5 || vel > cli_.GetInt("vel-max")) {
      std::cerr << "[오류] 패킹 하강은 --vel 1~5 범위만 허용합니다.\n";
      return 2;
    }
    const int max_steps = cli_.GetInt("max-steps");
    if (max_steps < 1) {
      std::cerr << "[오류] --max-steps 는 1 이상이어야 합니다.\n";
      return 2;
    }
    const double step_mm = ToDouble(cli_, "step");
    const double slip_px = ToDouble(cli_, "slip-px");
    if (!(step_mm > 0) || step_mm > 10) {
      std::cerr << "[오류] --step 은 0 보다 크고 10 mm 이하여야 합니다.\n";
      return 2;
    }
    if (!(slip_px > 0)) {
      std::cerr << "[오류] --slip-px 는 0 보다 커야 합니다. 미리보기의 lid travel 값보다 크게 잡으세요.\n";
      return 2;
    }

    const std::string path = cli_.GetString("reference-file");
    const auto reference = packing::load_reference(path);
    if (!reference) {
      std::cerr << "[오류] 기준 파일을 읽을 수 없습니다: " << path
                << "\n       packing_tool reference 로 먼저 기준을 잡으세요.\n";
      return 1;
    }
    if (!reference->tcp) {
      std::cerr << "[오류] 기준 파일에 TCP 가 없습니다 (미리보기로 만든 기준입니다)."
                << "\n       packing_tool reference 로 로봇을 연결한 채 다시 잡으세요.\n";
      return 1;
    }

    fr5::PoseStore store(cli_.GetString("pose-file"));
    store.Load();
    const auto* approach = store.Find(cli_.GetString("approach-pose"));
    if (!approach) {
      std::cerr << "[오류] 접근 자세가 없습니다: " << cli_.GetString("approach-pose") << "\n";
      return 1;
    }
    std::optional<double> seat_z;
    if (!cli_.GetString("seat-z").empty()) {
      seat_z = ToDouble(cli_, "seat-z");
    } else if (const auto* seat = store.Find(cli_.GetString("seat-pose"))) {
      seat_z = seat->tcp.tran.z;
    }
    if (!seat_z) {
      std::cerr << "[오류] 안착 높이가 필요합니다: " << cli_.GetString("seat-pose")
                << " 자세를 저장하거나 --seat-z 를 주세요.\n";
      return 1;
    }

    packing::StickerTracker tracker(cli_.GetInt("min-area"));
    tracker.restore(*reference);
    const std::string mount = cli_.GetString("camera-mount");
    if (mount != "wrist" && mount != "fixed") {
      std::cerr << "[오류] --camera-mount 는 wrist 또는 fixed 입니다.\n";
      return 2;
    }
    packing::SlipMonitor monitor(slip_px);
    std::optional<packing::FollowMonitor> follow;
    if (mount == "fixed") {
      // 보정 파일이 있으면 시작 확인을 "기준 px 그대로" 대신 "박스와 정렬됨"으로 한다.
      // align 으로 XY 를 옮기면 뚜껑이 화면에서 움직이므로 기준 px 비교는 맞지 않는다.
      calibration_ = LoadCalibration();
      follow.emplace(packing::FollowLimits{ToDouble(cli_, "skew-px"), ToDouble(cli_, "min-follow"),
                                           ToDouble(cli_, "max-follow"), ToDouble(cli_, "tilt-deg"),
                                           ToDouble(cli_, "tilt-total-deg"),
                                           ToDouble(cli_, "min-px-per-mm")});
    }
    Camera camera(cli_.GetInt("camera"), cli_.GetInt("width"), cli_.GetInt("height"),
                  cli_.GetInt("warmup-frames"), cli_.Flag("show"));

    fr5::RobotSession session(cli_.GetString("ip"));
    if (!session.Connect()) return 1;
    session.Exit(Descend(session, camera, tracker, monitor, follow, *approach, *seat_z, step_mm,
                         vel, max_steps, slip_px));
  }

  int Descend(fr5::RobotSession& session, Camera& camera, packing::StickerTracker& tracker,
              packing::SlipMonitor& monitor, std::optional<packing::FollowMonitor>& follow,
              const fr5::TaughtPose& approach, double seat_z, double step_mm, int vel,
              int max_steps, double slip_px) {
    // 손목 카메라(wrist): 뚜껑 스티커가 기준 px 에 머물러야 한다 (SlipMonitor).
    // 고정 카메라(fixed): 시작할 때만 기준 px 에 있는지 보고, 그 뒤로는 뚜껑 양쪽이
    // 로봇을 따라 같은 만큼 내려오는지 본다 (FollowMonitor).
    const bool fixed = follow.has_value();
    fr5::MotionController motion(session.robot());
    ROBOT_STATE_PKG state{};
    if (session.robot().GetRobotRealTimeState(&state) != 0
        || state.tool != motion.expected_tool() || state.user != 0
        || state.main_code != 0 || state.sub_code != 0) {
      std::cerr << "[오류] 공구 " << motion.expected_tool()
                << "번·작업 0번과 정상 로봇 상태를 확인하세요.\n";
      return 1;
    }
    fr5::TaughtPose now;
    if (!motion.ReadCurrent(now)) return 1;

    const auto& reference_tcp = *tracker.reference()->tcp;
    const double from_reference = std::sqrt(std::pow(now.tcp.tran.x - reference_tcp.x_mm, 2)
                                            + std::pow(now.tcp.tran.y - reference_tcp.y_mm, 2)
                                            + std::pow(now.tcp.tran.z - reference_tcp.z_mm, 2));
    const double reference_tol = ToDouble(cli_, "reference-tol-mm");
    std::cout << std::fixed << std::setprecision(3)
              << "기준 TCP 에서 " << from_reference << " mm 떨어져 있습니다.\n"
              << "안착 높이 " << seat_z << " mm, 한 단계 " << step_mm << " mm, 임계 "
              << std::setprecision(2) << slip_px << " px, 카메라 " << (fixed ? "고정" : "손목")
              << "\n";
    // 손목 카메라에서는 기준 px 가 기준을 잡은 TCP 에서만 뜻이 있다. 고정 카메라는 뚜껑과 박스의
    // 상대 위치로 보므로 이 거리 대신 아래의 보정 범위와 시작 정렬 확인을 쓴다.
    if (!fixed && !(from_reference <= reference_tol)) {
      std::cerr << std::fixed << std::setprecision(1) << "[오류] 기준을 잡은 자세에서 " << reference_tol
                << " mm 안에 있어야 합니다. 기준 px 는 그 자리에서만 뜻이 있습니다.\n";
      return 1;
    }

    // 시작 자세는 box_approach 에서 보정 범위 안이어야 한다 (align 으로 옮긴 자리 포함).
    // 하강 중에는 이 시작 자세의 XY·회전에서 벗어나지 않는 수직 하강만 한다.
    std::string start_state;
    if (!OnApproachPath(now.tcp, approach, start_state)) {
      std::cerr << "[오류] " << PathReason(start_state) << " (" << start_state
                << "). box_approach 에서 보정 범위(" << AlignRange()
                << ") 안에서 시작하세요. 움직이지 않았습니다.\n";
      return 1;
    }
    const DescPose start = now.tcp;
    double previous_z = now.tcp.tran.z;
    // --ros 를 주면 단계마다 같은 내용을 ROS 로도 내보낸다. ROS 없이 빌드했으면 껍데기다.
    fr5::PackingPublisher ros(cli_.Flag("ros"));
    const double coarse_step_mm = std::max(step_mm, ToDouble(cli_, "coarse-step"));
    const double fine_zone_mm = ToDouble(cli_, "fine-zone-mm");
    if (coarse_step_mm > 10 || !(fine_zone_mm >= 0)) {
      std::cerr << "[오류] --coarse-step 은 10 mm 이하, --fine-zone-mm 은 0 이상이어야 합니다.\n";
      return 2;
    }
    for (int step = 1; step <= max_steps; ++step) {
      // 촬영 → 판정: 움직이기 전에 지금 상태를 본다.
      if (!camera.Grab()) {
        std::cerr << "[오류] 카메라 영상이 끊겼습니다. 움직이지 않았습니다.\n";
        return 1;
      }
      const auto result = tracker.track(camera.hsv());
      const auto travel = tracker.lid_travel_px(result);
      std::string slip;
      if (!fixed) {
        slip = monitor.observe(travel);
      } else if (step == 1 && calibration_) {
        const auto error = tracker.alignment_error(result.pose);
        if (!error) {
          std::cerr << "[오류] 스티커 4개를 읽지 못해 정렬을 확인할 수 없습니다. 움직이지 않았습니다.\n";
          return 1;
        }
        auto c = CorrectionFor(*calibration_, *error);
        // --align-rz 가 없으면 회전은 카메라로 판단하지 않고 box_approach 회전과 비교한다.
        if (!cli_.Flag("align-rz")) c[2] = std::remainder(approach.tcp.rpy.rz - now.tcp.rpy.rz, 360.0);
        const double tol_mm = ToDouble(cli_, "align-tol-mm");
        const double tol_deg = ToDouble(cli_, "align-tol-deg");
        std::cout << std::fixed << std::setprecision(2) << "시작 정렬  " << FormatOffset(*error)
                  << "  (보정 X " << c[0] << " Y " << c[1] << " mm, rz " << c[2] << "°)\n";
        if (std::hypot(c[0], c[1]) > tol_mm || std::abs(c[2]) > tol_deg) {
          std::cerr << "[오류] 박스와 정렬되지 않았습니다 (허용 " << tol_mm << " mm, " << tol_deg
                    << "°). packing_tool align 으로 먼저 맞추세요. 움직이지 않았습니다.\n";
          return 1;
        }
      } else if (step == 1) {
        slip = monitor.observe(travel);
      }
      if (fixed && !monitor.stopped()) {
        std::optional<packing::LidPixels> lid;
        if (result.points[2] && result.points[3]) {
          lid = packing::LidPixels{{result.points[2]->x, result.points[2]->y},
                                   {result.points[3]->x, result.points[3]->y}};
        }
        slip = follow->observe(lid, previous_z - now.tcp.tran.z);
      }
      previous_z = now.tcp.tran.z;
      const bool stopped = monitor.stopped() || (fixed && follow->stopped());

      std::ostringstream travel_text;
      travel_text << std::fixed << std::setprecision(2);
      if (travel) travel_text << *travel << " px";
      else travel_text << "lost";

      std::ostringstream report;
      report << std::fixed << std::setprecision(1) << step << "단계  Z " << now.tcp.tran.z
             << " mm  뚜껑 이동 " << travel_text.str() << "  " << slip;
      if (fixed && step > 1) {
        report << std::setprecision(2) << "  [좌우 차 " << follow->skew_px() << " px, 따라옴 ";
        if (const auto ratio = follow->ratio()) report << *ratio;
        else report << "-";
        report << ", 기울기 " << follow->tilt_deg() << " (누적 " << follow->total_tilt_deg()
               << ") deg]";
      }
      if (const auto error = tracker.alignment_error(result.pose)) {
        report << std::setprecision(2) << "  (정렬 dX " << (*error)[0] << " dY " << (*error)[1]
               << " px, " << (*error)[2] << " deg)";
      } else if (!result.status.empty()) {
        report << "  (" << result.status << ")";
      }
      std::cout << report.str() << "\n";

      // 화면에 찍는 것과 같은 값을 그대로 내보낸다 (따로 재지 않는다).
      if (ros.active()) {
        packing::Report out;
        out.phase = "DESCEND";
        out.state = slip;
        out.stopped = stopped;
        out.descended_mm = start.tran.z - now.tcp.tran.z;
        out.travel_px = travel;
        if (fixed && step > 1) {
          out.skew_px = follow->skew_px();
          out.follow_ratio = follow->ratio();
        }
        ros.Publish(out);
      }

      // cv::putText 는 한글을 못 그리므로 화면 글자는 영문으로 따로 만든다.
      std::ostringstream overlay;
      overlay << std::fixed << std::setprecision(1) << "step " << step << "  Z "
              << now.tcp.tran.z << " mm  lid travel " << travel_text.str() << "  " << slip;
      camera.Show(result, overlay.str());

      if (stopped && fixed && step == 1 && monitor.stopped()) {
        // 고정 카메라에서 1단계 정지는 하강 중 밀림이 아니라 시작 위치가 기준과 다르다는 뜻이다.
        std::cerr << std::setprecision(2) << "[정지] 뚜껑이 기준 위치에서 " << monitor.worst_px()
                  << " px 벗어나 있습니다 (" << slip << "). 움직이지 않았습니다.\n"
                  << "       기준을 잡은 뒤 카메라나 그리퍼 안의 뚜껑이 움직였습니다."
                  << " 그대로면 기준을 다시 잡으세요.\n";
        return 1;
      }
      if (stopped) {
        std::cerr << "[정지] " << SlipReason(slip, fixed) << " (" << slip << ", ";
        if (fixed && step > 1) {
          std::cerr << std::setprecision(2) << "좌우 차 최대 " << follow->worst_skew_px() << " px";
        } else {
          std::cerr << std::setprecision(2) << "기준에서 최대 " << monitor.worst_px() << " px";
        }
        std::cerr << ").\n"
                  << "       올라오려면: ./build/nudge_tool box-step-up --vel=5 --confirm-motion\n";
        return 1;
      }

      // 다음 한 단계를 계획한다. XY·회전은 그대로 두고 Z 만 내린다.
      // 시작 자세(정렬을 마친 자리)에서 XY 2 mm·높이 2 mm·각도 0.5° 안을 벗어나면 멈춘다.
      // 박스에서 먼 구간은 --coarse-step 으로 빨리 내려가고, 안착 높이 위 --fine-zone-mm 안에서는
      // --step 으로 촘촘히 본다. 판정 시간(멈춤·촬영)이 단계 수에 비례하기 때문이다.
      const double this_step = now.tcp.tran.z - seat_z > fine_zone_mm + coarse_step_mm
                                   ? coarse_step_mm
                                   : step_mm;
      const packing::DescentLimits limits{this_step, 2.0, 2.0, 0.5};
      const auto plan = packing::plan_descent_step(ToPackingTcp(now.tcp), ToPackingTcp(start),
                                                   seat_z, limits);
      const std::string plan_state = plan.state;
      if (plan_state == "SEATED") {
        std::cout << std::setprecision(1) << "안착 높이 " << seat_z
                  << " mm 에 닿았습니다. " << std::setprecision(2)
                  << (fixed ? "좌우 차 최대 " : "뚜껑 이동 최대 ")
                  << (fixed ? follow->worst_skew_px() : monitor.worst_px()) << " px.\n"
                  << "다음: 뎁스 영상으로 틈·기울기를 재어 패킹 확인(assess_closure)을 합니다.\n";
        return 0;
      }
      if (!plan.target) {
        std::cerr << "[오류] " << PathReason(plan_state) << " (" << plan_state
                  << "). 움직이지 않았습니다.\n";
        return 1;
      }
      std::cout << std::setprecision(3) << "        Z " << now.tcp.tran.z << " → "
                << plan.target->z_mm << " mm\n";
      if (!cli_.Flag("confirm-motion")) {
        std::cout << "계획만 출력했습니다. 내려가려면 --confirm-motion 을 붙이세요.\n";
        return 0;
      }

      DescPose target = now.tcp;
      target.tran.z = plan.target->z_mm;
      if (!motion.MoveLinearTo(target, vel)) return 1;
      std::this_thread::sleep_for(std::chrono::milliseconds(cli_.GetInt("settle-ms")));
      if (!motion.ReadCurrent(now)) return 1;
    }
    std::cerr << "[오류] " << max_steps << "단계 안에 안착 높이에 닿지 못했습니다. 멈췄습니다.\n";
    return 1;
  }

  const fr5::CommandLine& cli_;
  std::optional<packing::CorrectionTerms> calibration_;
};

}  // namespace

int main(int argc, char** argv) {
  fr5::CommandLine cli;
  cli.AddValue("ip", "로봇 컨트롤러 IP", "FR5_IP", "")
      .AddValue("pose-file", "자세를 저장하는 CSV 파일", "FR5_POSE_FILE", "taught_poses.csv")
      .AddValue("reference-file", "정렬 기준 파일 (JSON)", "FR5_PACKING_REFERENCE",
                "packing_reference.json")
      .AddValue("camera", "컬러 카메라 번호", "FR5_PACKING_CAMERA", "0")
      .AddValue("width", "카메라 가로 해상도 [px] (0 이면 카메라 기본값)", "FR5_PACKING_WIDTH", "640")
      .AddValue("height", "카메라 세로 해상도 [px] (0 이면 카메라 기본값)", "FR5_PACKING_HEIGHT",
                "480")
      .AddValue("min-area", "스티커로 볼 최소 덩어리 크기 [px]", "", "30")
      .AddValue("warmup-frames", "자동 노출이 자리 잡을 때까지 버리는 프레임 수", "", "5")
      .AddValue("slip-px", "뚜껑 스티커가 이만큼 움직이면 정지 [px] (실측해서 넣는다)",
                "FR5_PACKING_SLIP_PX", "4")
      .AddValue("camera-mount", "카메라 위치: wrist(손목, 뚜껑과 같이 움직임) 또는 fixed(고정)",
                "FR5_PACKING_CAMERA_MOUNT", "wrist")
      .AddValue("skew-px", "[fixed] 한 단계에서 뚜껑 좌우 스티커 이동 차이 한도 [px]",
                "FR5_PACKING_SKEW_PX", "4")
      .AddValue("min-follow", "[fixed] 예상 이동 대비 최소 비율 (아래면 걸림·들림)", "", "0.5")
      .AddValue("max-follow", "[fixed] 예상 이동 대비 최대 비율 (위면 빠짐)", "", "1.8")
      .AddValue("tilt-deg", "[fixed] 한 단계에서 뚜껑 좌우 스티커 선이 도는 각도 한도 [deg]", "", "1")
      .AddValue("tilt-total-deg", "[fixed] 처음부터 누적된 각도 변화 한도 [deg]", "", "5")
      .AddValue("min-px-per-mm", "[fixed] 첫 단계에서 뚜껑이 보여야 하는 최소 이동 [px/mm]", "",
                "0.3")
      .AddValue("calibration-file", "XY·rz 보정 파일", "FR5_PACKING_CALIBRATION",
                "packing_calibration.txt")
      .AddValue("cal-mm", "calibrate: X·Y 로 움직여 보는 거리 [mm]", "", "8")
      .AddValue("cal-deg", "calibrate: rz 로 돌려 보는 각도 [deg]", "", "1.5")
      .AddValue("measure-frames", "정렬 오차를 한 번 잴 때 읽는 프레임 수 (중앙값)", "", "15")
      .AddValue("align-tol-mm", "정렬 허용 오차 [mm] (align, 고정 카메라 descend 시작)", "", "0.5")
      .AddValue("align-tol-deg", "정렬 허용 오차 [deg]", "", "0.3")
      .AddValue("max-iterations", "align: 최대 보정 횟수", "", "5")
      .AddValue("align-max-mm", "box_approach 에서 보정으로 옮길 수 있는 XY 거리 [mm]", "", "30")
      .AddValue("align-max-deg", "box_approach 에서 보정으로 돌릴 수 있는 각도 [deg]", "", "8")
      .AddValue("step", "한 단계 하강량 [mm] (안착 높이 근처)", "", "10")
      .AddValue("coarse-step", "박스에서 먼 구간의 한 단계 하강량 [mm] (--step 보다 작으면 --step)", "", "10")
      .AddValue("fine-zone-mm", "안착 높이 위 이 거리 안에서는 --step 으로 내려간다 [mm]", "", "30")
      .AddValue("max-steps", "최대 하강 단계 수", "", "40")
      .AddValue("settle-ms", "한 단계 뒤 떨림이 잦아들기를 기다리는 시간 [ms]", "", "300")
      .AddValue("approach-pose", "수직 하강 경로의 기준 자세 이름", "", "box_approach")
      .AddValue("seat-pose", "안착 높이를 가져올 자세 이름", "", "lid_seat")
      .AddValue("seat-z", "안착 높이를 직접 지정 [mm] (비우면 --seat-pose 의 z)", "", "")
      .AddValue("reference-tol-mm", "기준을 잡은 TCP 에서 허용하는 거리 [mm]", "", "10")
      // 하강은 1~5 % 만 허용하므로 FR5_MOTION_VEL(기본 10)을 읽지 않는다.
      .AddValue("vel", "하강 속도 [%] (1~5)", "", "5")
      .AddValue("vel-max", "허용하는 최대 속도 [%] (안전 한도)", "FR5_MOTION_VEL_MAX", "30")
      .AddFlag("align-rz", "회전(rz)도 카메라로 보정한다 (고정 카메라는 회전을 약하게 봐서 기본은 끔)")
      .AddFlag("show", "하강 중 카메라 화면을 띄운다")
      .AddFlag("ros", "진행 상태를 ROS 2 로 발행한다 (/packing_status, /packing/report)")
      .AddFlag("confirm-motion", "이동을 실제로 실행한다")
      .AddFlag("help", "도움말");
  if (!cli.Parse(argc, argv)) {
    std::cerr << "[오류] " << cli.error() << "\n";
    return 2;
  }
  if (cli.Flag("help") || cli.command().empty()) {
    std::cerr << "사용법: packing_tool reference\n"
              << "        packing_tool calibrate [--vel=5] [--confirm-motion]\n"
              << "        packing_tool align [--vel=5] [--confirm-motion]\n"
              << "        packing_tool descend [--slip-px=<px>] [--vel=5] [--show] [--confirm-motion]\n"
              << cli.Help();
    return cli.Flag("help") ? 0 : 2;
  }
  try {
    return PackingTool(cli).Run();
  } catch (const std::exception& e) {
    std::cerr << "[오류] " << e.what() << "\n";
    return 2;
  }
}
