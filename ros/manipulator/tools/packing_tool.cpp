// 패킹 도구: 뚜껑을 박스에 눌러 끼우는 하강을 카메라로 감시하며 진행한다 (로봇이 움직인다!).
//
// 하강 → 촬영 → 판정을 한 흐름으로 돌린다. 카메라 위치(--camera-mount)에 따라 보는 것이 다르다.
//
//   fixed  리모 앞 고정 웹캠 한 화면에 박스·뚜껑 스티커 4개가 다 보인다. 박스에 대한 뚜껑의
//          상대 위치로 정렬하고, 하강 중에는 뚜껑 스티커가 로봇을 따라 내려오는지 본다.
//   wrist  손목 D435 는 한 번에 한쪽만 본다: 집기 전(lid_approach)에는 뚜껑 스티커 2개,
//          뚜껑을 들고 박스 위(box_approach)에서는 박스 스티커 2개. 그래서 뚜껑에 맞춰 집고
//          (--target=lid), 박스에 맞춰 내려간다(--target=box). 하강 중에는 박스 스티커가
//          예상대로 움직이는지(박스가 밀리지 않는지)와 관절 토크(뚜껑이 걸려 눌리지 않는지)를 본다.
//
// 손목 카메라는 끼우는 자세(box_approach, lid_approach)에서 스티커 두 개를 한 화면에 못 본다.
// 그래서 스티커는 보는 자세(--scan-pose, 기본 box_scan / --lid-scan-pose, 기본 lid_scan)에서 보고,
// reference·calibrate·align 을 그 자리에서 한다. align 은 scan 자세에서 맞춘 뒤, 대상이 기준
// 때보다 옮겨진 만큼(XY·rz)을 접근 자세에 적용한 자리로 관절 이동한다. 접근 자세는 기준을 잡을
// 때와 같은 자리에 대상을 두고 티칭해야 한다. --scan-pose= 처럼 비우면 예전처럼 접근 자세에서 본다.
//
// 정렬은 절대 각도가 아니라 기준 파일 기준의 상대 정렬이다. 손목 D435 가 공구축에서 약 49°
// 기울어져 있어 절대 90° 는 정렬 자세가 아니다.
//
// 하위 명령:
//   reference  --confirm-motion 없이 실행한다. 스티커를 클릭하고 바르게 정렬된 자세에서
//              R 을 누르면 px·HSV·TCP 를 기준 파일(JSON)에 저장한다. 다시 켜면 자동으로 불러온다.
//   calibrate  접근 자세 주변에서 X·Y·rz 를 조금씩 움직여 px→mm 보정 행렬을 잰다.
//   align      정렬 오차만큼 X·Y·rz 를 옮긴다.
//   descend    box_approach 의 수직 경로에서 lid_seat 높이까지 한 단계씩 내려간다. 각 단계마다
//              촬영·판정하고 이상이 보이면 멈춘다. --confirm-motion 이 없으면 판정만 하고 움직이지 않는다.
//
// 안전 장치:
//   - 공구 2번·작업 0번과 정상 로봇 상태를 먼저 확인한다.
//   - 현재 TCP 가 접근 자세의 보정 범위(--align-max-mm, --align-max-deg) 안에 있어야 한다.
//   - 하강은 보정 파일로 정렬을 확인한 뒤에만 한다 (wrist 는 필수, fixed 는 파일이 있으면).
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

#include <memory>

#include <opencv2/highgui.hpp>
#include <opencv2/imgproc.hpp>
#include <opencv2/videoio.hpp>

#include "command_line.hpp"
#include "motion_controller.hpp"
#include "packing_camera_ros.hpp"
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
  if (state == "OFF_PATH_XY") return "접근 자세에서 XY 로 너무 멀리 떨어져 있습니다";
  if (state == "OFF_PATH_HEIGHT") return "접근 자세보다 높습니다";
  if (state == "OFF_PATH_ANGLE") return "접근 자세와 회전이 다릅니다";
  if (state == "HOLD_SEAT_HEIGHT") return "안착 높이가 접근 자세보다 낮아야 합니다";
  if (state == "HOLD_STEP_SIZE") return "--step 은 0 보다 커야 합니다";
  return "TCP 값을 읽을 수 없습니다";
}

const char* SlipReason(const std::string& state) {
  if (state == "STOP_TORQUE_STEP") return "한 단계에 관절 토크가 크게 바뀌었습니다 (뚜껑이 걸려 눌리고 있을 수 있습니다)";
  if (state == "STOP_TORQUE_TOTAL") return "처음보다 관절 토크가 크게 바뀌었습니다 (뚜껑이 걸려 눌리고 있을 수 있습니다)";
  if (state == "STOP_TORQUE_UNREAD") return "관절 토크를 읽지 못했습니다 (못 읽으면 정지로 봅니다)";
  // 손목 카메라는 박스를 본다: 박스는 가만히 있어야 하므로 예상에서 벗어나면 박스가 밀린 것이다.
  if (state == "STOP_BOX_SLIP" || state == "STOP_BOX_STALLED") {
    return "박스 스티커가 예상만큼 움직이지 않았습니다 (박스가 밀렸거나 로봇이 안 내려갔습니다)";
  }
  if (state == "STOP_BOX_SKEW") return "박스 왼쪽과 오른쪽이 다르게 움직였습니다 (박스가 밀리거나 기울었습니다)";
  if (state == "STOP_BOX_TILT") return "박스가 화면에서 돌았습니다 (박스가 밀려 돌았습니다)";
  if (state == "STOP_BOX_LOST") return "박스 스티커를 놓쳤습니다 (가려지는 높이라면 --blind-mm 을 실측해 주세요)";
  if (state == "STOP_LID_SLIP") return "뚜껑이 로봇보다 많이 움직였습니다 (그리퍼에서 빠지는 중일 수 있습니다)";
  if (state == "STOP_LID_SKEW") return "뚜껑 왼쪽과 오른쪽이 다르게 움직였습니다 (한쪽이 걸렸습니다)";
  if (state == "STOP_LID_TILT") return "뚜껑이 기울었습니다";
  if (state == "STOP_LID_STALLED") return "뚜껑이 로봇을 따라 내려오지 않았습니다 (걸렸거나 들렸습니다)";
  return "뚜껑 스티커를 놓쳤습니다 (검출 실패는 정지로 봅니다)";
}

// 영상 입력: 이 PC 의 V4L2 장치(--camera) 또는 ROS 압축 영상 토픽(--camera-topic).
// 기준 px·정지 한도는 해상도에 묶이므로, ROS 영상은 --width·--height 로 줄여서 같은 해상도로 쓴다.
class FrameSource {
 public:
  explicit FrameSource(const fr5::CommandLine& cli)
      : width_(cli.GetInt("width")), height_(cli.GetInt("height")) {
    const std::string topic = cli.GetString("camera-topic");
    if (!topic.empty()) {
      ros_ = std::make_unique<fr5::RosImageSource>(topic, cli.GetInt("camera-timeout-ms"));
      return;
    }
    if (!OpenCamera(capture_, cli.GetInt("camera"), width_, height_)) {
      throw std::invalid_argument("카메라를 열 수 없습니다 (--camera " +
                                  std::to_string(cli.GetInt("camera")) + ")");
    }
  }

  // 다음 영상 한 장. fresh 면 부른 뒤에 찍힌 영상만 쓴다 (쌓인 옛 영상을 버린다).
  bool Read(cv::Mat& frame, bool fresh = false) {
    if (ros_) {
      if (!ros_->Read(frame, fresh, kRosTimeoutMs)) return false;
      if (width_ > 0 && height_ > 0 && (frame.cols != width_ || frame.rows != height_)) {
        if (!told_size_) {
          std::cout << "ROS 영상 " << frame.cols << "x" << frame.rows << " 를 " << width_ << "x"
                    << height_ << " 로 줄여서 씁니다.\n";
          told_size_ = true;
        }
        cv::resize(frame, frame, {width_, height_}, 0, 0, cv::INTER_AREA);
      }
      return true;
    }
    // 단계 사이에는 읽지 않으므로 드라이버 큐에 하강 전 프레임이 쌓여 있다. 그대로 읽으면
    // 몇 단계 전 영상으로 판정하므로(실측: 약 4단계 늦음) 쌓인 프레임을 먼저 버린다.
    if (fresh) {
      for (int i = 0; i < kStaleFrames; ++i) capture_.grab();
    }
    return capture_.read(frame) && !frame.empty();
  }

 private:
  // V4L2 기본 버퍼(4장)보다 넉넉히 버린다.
  static constexpr int kStaleFrames = 6;
  static constexpr int kRosTimeoutMs = 3000;
  int width_, height_;
  bool told_size_ = false;
  cv::VideoCapture capture_;
  std::unique_ptr<fr5::RosImageSource> ros_;
};

class Camera {
 public:
  Camera(const fr5::CommandLine& cli, bool show) : source_(cli), show_(show) {
    if (show_) cv::namedWindow(kWindow);
    cv::Mat discarded;
    // 자동 노출이 자리를 잡기 전 프레임으로는 색을 판정하지 않는다.
    for (int i = 0; i < cli.GetInt("warmup-frames"); ++i) source_.Read(discarded);
  }

  // 지금 프레임 한 장을 받아 HSV 로 바꾼다. 실패하면 false.
  // flush 면 쌓인 옛 영상을 버리고 부른 뒤의 영상을 쓴다. 연속으로 여러 장을 읽을 때는 첫 장만
  // 비우면 된다 (flush=false).
  bool Grab(bool flush = true) {
    if (!source_.Read(frame_, flush)) return false;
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
  FrameSource source_;
  cv::Mat frame_, hsv_;
  bool show_;
};

class PackingTool {
 public:
  explicit PackingTool(const fr5::CommandLine& cli) : cli_(cli) {}

  int Run() {
    const std::string mount = cli_.GetString("camera-mount");
    if (mount != "wrist" && mount != "fixed") {
      std::cerr << "[오류] --camera-mount 는 wrist 또는 fixed 입니다.\n";
      return 2;
    }
    if (Wrist() && Target() != "lid" && Target() != "box") {
      std::cerr << "[오류] --target 은 lid(집기 전, 뚜껑을 본다) 또는 box(박스 위, 박스를 본다) 입니다.\n";
      return 2;
    }
    if (Wrist() && cli_.command() == "descend" && Target() != "box") {
      std::cerr << "[오류] 하강은 박스 위에서 박스를 보며 한다 (--target=box).\n";
      return 2;
    }
    if (cli_.command() == "reference") return RunReference();
    if (cli_.command() == "descend") return RunDescend();
    if (cli_.command() == "calibrate") return RunCalibrate();
    if (cli_.command() == "align") return RunAlign();
    if (cli_.command() == "closure-reference" || cli_.command() == "closure") {
      if (!Wrist() || Target() != "box") {
        std::cerr << "[오류] 덮은 뒤 확인은 손목 카메라로 박스를 볼 때만 합니다 (--target=box).\n";
        return 2;
      }
      return cli_.command() == "closure" ? RunClosure() : RunClosureReference();
    }
    std::cerr << "[오류] 알 수 없는 명령: " << cli_.command() << "\n";
    return 2;
  }

 private:
  // ── 카메라 위치와 대상 ─────────────────────────────────────────────────────────
  //
  // 손목 카메라(wrist)는 뚜껑과 박스를 따로 보므로 기준·보정·접근 자세도 대상마다 따로 둔다.
  // 고정 카메라(fixed)는 하나로 둘 다 본다.

  bool Wrist() const { return cli_.GetString("camera-mount") == "wrist"; }
  // wrist: "lid" 또는 "box". fixed 에서는 쓰지 않는다.
  std::string Target() const { return cli_.GetString("target"); }
  bool LidTarget() const { return Wrist() && Target() == "lid"; }
  std::size_t StickerCount() const { return Wrist() ? 2 : packing::kStickerCount; }
  std::string ReferencePath() const {
    return Wrist() ? cli_.GetString(Target() + "-reference-file") : cli_.GetString("reference-file");
  }
  std::string CalibrationPath() const {
    return Wrist() ? cli_.GetString(Target() + "-calibration-file")
                   : cli_.GetString("calibration-file");
  }
  std::string ApproachName() const {
    return LidTarget() ? cli_.GetString("lid-approach-pose") : cli_.GetString("approach-pose");
  }
  // 손목 카메라에서 스티커를 보는 자세. 비어 있으면 접근 자세에서 본다 (예전 방식, 고정 카메라).
  std::string ScanName() const {
    if (!Wrist()) return "";
    return LidTarget() ? cli_.GetString("lid-scan-pose") : cli_.GetString("scan-pose");
  }
  bool UsesScan() const { return !ScanName().empty(); }
  // 카메라로 재는 자세: scan 자세가 있으면 그것, 없으면 접근 자세.
  std::string ViewName() const { return UsesScan() ? ScanName() : ApproachName(); }
  // 화면·출력에 쓰는 대상 이름.
  const char* TargetName() const { return !Wrist() ? "뚜껑·박스" : LidTarget() ? "뚜껑" : "박스"; }

  // 바르게 정렬된 자세에서 스티커 px·HSV 와 그때의 TCP 를 기준 파일에 저장한다.
  int RunReference() {
    const std::string path = ReferencePath();
    packing::StickerTracker tracker(cli_.GetInt("min-area"), StickerCount());
    if (const auto loaded = packing::load_reference(path)) {
      if (loaded->count == StickerCount()) {
        tracker.restore(*loaded);
        std::cout << "기존 기준을 불러왔습니다: " << path << "\n";
      } else {
        std::cout << "기존 기준은 스티커 " << loaded->count << "개용이라 쓰지 않습니다: " << path
                  << "\n";
      }
    }

    FrameSource capture(cli_);
    fr5::RobotSession session(cli_.GetString("ip"));
    if (!session.Connect()) return 1;
    session.Exit(CaptureReference(session, capture, tracker, path));
  }

  int CaptureReference(fr5::RobotSession& session, FrameSource& capture,
                       packing::StickerTracker& tracker, const std::string& path) {
    fr5::MotionController motion(session.robot());
    if (!motion.RequireExpectedTool()) return 1;
    if (UsesScan()) {
      // 기준의 TCP 는 align 이 "대상이 얼마나 옮겨졌나"를 셈하는 출발점이다. scan 자세에서 잡는다.
      fr5::PoseStore store(cli_.GetString("pose-file"));
      store.Load();
      const auto* scan = store.Find(ScanName());
      if (!scan) {
        std::cerr << "[오류] 보는 자세가 없습니다: " << ScanName() << "\n";
        return 1;
      }
      fr5::TaughtPose now;
      if (!motion.ReadCurrent(now)) return 1;
      std::string state;
      if (!OnApproachPath(now.tcp, *scan, state)) {
        std::cerr << "[오류] 기준은 " << ScanName() << " 자세에서 잡습니다 (" << state
                  << "). pose_tool goto " << ScanName() << " 로 먼저 가세요.\n";
        return 1;
      }
    }
    cv::Mat frame, hsv;
    auto context = std::make_pair(&tracker, &hsv);
    cv::namedWindow(kWindow);
    cv::setMouseCallback(kWindow, OnClick, &context);
    if (UsesScan()) {
      std::cout << TargetName() << " 스티커를 왼쪽·오른쪽 순서로 클릭하고, " << TargetName()
                << " 위치를 " << ApproachName() << " 티칭 때와 같게 둔 채";
    } else if (Wrist()) {
      std::cout << TargetName() << " 스티커를 왼쪽·오른쪽 순서로 클릭하고, ";
      std::cout << (LidTarget() ? "그대로 내려가면 바르게 집히는 자세에서"
                                : "그대로 내려가면 뚜껑이 바르게 끼워지는 자세에서");
    } else {
      std::cout << "스티커를 박스 왼쪽·오른쪽, 뚜껑 왼쪽·오른쪽 순서로 클릭하고, 바르게 정렬된 자세에서";
    }
    std::cout << " R 을 누르세요. Q 로 끝냅니다.\n";
    while (capture.Read(frame)) {
      if (frame.empty()) continue;
      cv::cvtColor(frame, hsv, cv::COLOR_BGR2HSV);
      const auto result = tracker.track(hsv);
      std::ostringstream line;
      if (tracker.count() < tracker.expected()) {
        line << "Click " << (LidTarget() ? "LID " : Wrist() ? "BOX " : "")
             << tracker.label(tracker.count()) << " sticker";
      } else if (!result.pose) {
        line << (result.status.empty() ? "Searching for stickers" : result.status);
      } else {
        line << "Hold the correct pose, then press R";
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
        std::cout << "스티커 " << tracker.expected() << "개가 모두 보일 때 R 을 누르세요.\n";
        continue;
      }
      // 한 프레임의 각도는 ±0.3° 쯤 흔들려서, 그대로 저장하면 그 오차가 기준이 된다
      // (고정 카메라에서는 rz 로 0.6° 넘게 틀어진다). 여러 장의 중앙값을 기준으로 삼는다.
      const int frames = cli_.GetInt("measure-frames");
      std::array<std::vector<double>, 3> samples;
      for (int i = 0; i < frames && capture.Read(frame); ++i) {
        if (frame.empty()) continue;
        cv::cvtColor(frame, hsv, cv::COLOR_BGR2HSV);
        const auto sample = tracker.track(hsv);
        if (!sample.pose) continue;
        for (std::size_t axis = 0; axis < samples.size(); ++axis) {
          samples[axis].push_back((*sample.pose)[axis]);
        }
      }
      if (samples[0].size() * 2 < static_cast<std::size_t>(frames)) {
        std::cout << "스티커를 안정적으로 읽지 못했습니다. 다시 R 을 누르세요.\n";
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
    const std::string path = ReferencePath();
    const std::string again = Wrist() ? "packing_tool reference --target=" + Target()
                                      : std::string("packing_tool reference");
    auto reference = packing::load_reference(path);
    if (!reference) {
      std::cerr << "[오류] 기준 파일을 읽을 수 없습니다: " << path << "\n       " << again
                << " 로 먼저 기준을 잡으세요.\n";
      return std::nullopt;
    }
    if (reference->count != StickerCount()) {
      std::cerr << "[오류] 기준 파일이 스티커 " << reference->count << "개용입니다 (지금 카메라 "
                << cli_.GetString("camera-mount") << " 는 " << StickerCount() << "개): " << path
                << "\n       --camera-mount 를 확인하거나 " << again << " 로 다시 잡으세요.\n";
      return std::nullopt;
    }
    if (!reference->tcp) {
      std::cerr << "[오류] 기준 파일에 TCP 가 없습니다 (미리보기로 만든 기준입니다). " << again
                << " 로 로봇을 연결한 채 다시 잡으세요.\n";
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
    std::ofstream out(CalibrationPath());
    if (!out) return false;
    out << std::setprecision(10)
        << "# packing XY·rz correction: mm per px (xx xy yx yy), deg per deg, weakest px/mm\n"
        << "# measured at TCP " << at.tran.x << " " << at.tran.y << " " << at.tran.z
        << " with reference " << ReferencePath() << "\n"
        << c.mm_per_px[0] << " " << c.mm_per_px[1] << " " << c.mm_per_px[2] << " "
        << c.mm_per_px[3] << " " << c.yaw_gain << " " << c.weakest_px_per_mm << "\n";
    return static_cast<bool>(out);
  }

  std::optional<packing::CorrectionTerms> LoadCalibration() const {
    std::ifstream in(CalibrationPath());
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

  // 보정 범위: 접근 자세에서 XY --align-max-mm, 각도 --align-max-deg, 높이 +2 mm 안.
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
    fr5::TaughtPose view;            // 카메라로 재는 자세 (scan 자세, 없으면 접근 자세)
    packing::TcpPose reference_tcp;  // 기준을 잡은 TCP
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
    const auto* approach = store.Find(ApproachName());
    if (!approach) {
      std::cerr << "[오류] 접근 자세가 없습니다: " << ApproachName() << "\n";
      return std::nullopt;
    }
    const fr5::TaughtPose* view = approach;
    if (UsesScan()) {
      view = store.Find(ScanName());
      if (!view) {
        std::cerr << "[오류] 보는 자세가 없습니다: " << ScanName() << "\n";
        return std::nullopt;
      }
    }
    Setup setup{packing::StickerTracker(cli_.GetInt("min-area"), StickerCount()), *approach,
                *view, *reference->tcp};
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
                << "). " << ViewName() << " 에서 보정 범위(" << AlignRange()
                << ") 안에서 실행하세요.\n";
      return false;
    }
    return true;
  }

  // 접근 자세 주변에서 X·Y·rz 를 조금씩 움직여 정렬 오차가 어떻게 변하는지 재고, 보정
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
    Camera camera(cli_, cli_.Flag("show"));
    fr5::RobotSession session(cli_.GetString("ip"));
    if (!session.Connect()) return 1;
    session.Exit(Calibrate(session, camera, *setup, move_mm, turn_deg));
  }

  int Calibrate(fr5::RobotSession& session, Camera& camera, Setup& setup, double move_mm,
                double turn_deg) {
    fr5::MotionController motion(session.robot());
    fr5::TaughtPose center;
    if (!ReadyAtApproach(motion, session, setup.view, center)) return 1;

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
      if (!OnApproachPath(target, setup.view, state)) {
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
      std::cerr << "[오류] 중심에서 " << TargetName() << " 스티커를 읽지 못했습니다. 움직이지 않았습니다.\n";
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
                  << " 에서 " << TargetName() << " 스티커를 읽지 못했습니다. 중심으로 돌아왔습니다.\n";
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
      std::cerr << "[오류] 보정 파일을 쓸 수 없습니다: " << CalibrationPath() << "\n";
      return 1;
    }
    std::cout << "보정 파일을 저장했습니다: " << CalibrationPath() << "\n";
    return 0;
  }

  // 정렬 오차를 재서 보정량만큼 X·Y·rz 를 옮기고, 허용 범위 안에 들 때까지 되풀이한다.
  int RunAlign() {
    auto setup = Prepare();
    if (!setup) return 1;
    const auto terms = LoadCalibration();
    if (!terms) {
      std::cerr << "[오류] 보정 파일을 읽을 수 없습니다: " << CalibrationPath()
                << "\n       packing_tool calibrate" << (Wrist() ? " --target=" + Target() : "")
                << " 로 먼저 재세요.\n";
      return 1;
    }
    Camera camera(cli_, cli_.Flag("show"));
    fr5::RobotSession session(cli_.GetString("ip"));
    if (!session.Connect()) return 1;
    session.Exit(Align(session, camera, *setup, *terms));
  }

  int Align(fr5::RobotSession& session, Camera& camera, Setup& setup,
            const packing::CorrectionTerms& terms) {
    fr5::MotionController motion(session.robot());
    fr5::TaughtPose now;
    if (!ReadyAtApproach(motion, session, setup.view, now)) return 1;

    if (Wrist() && cli_.Flag("confirm-motion")) {
      // 블록을 벗어날 때 전달을 마치고 나서 움직인다.
      fr5::PackingPublisher ros(cli_.Flag("ros"));
      if (ros.active()) ros.Publish(packing::align_start_report(LidTarget()));
    }

    const double tol_mm = ToDouble(cli_, "align-tol-mm");
    const double tol_deg = ToDouble(cli_, "align-tol-deg");
    const int vel = cli_.GetInt("vel");
    const int frames = cli_.GetInt("measure-frames");
    const int iterations = cli_.GetInt("max-iterations");
    // 손목 카메라는 회전을 그대로(1:1) 보므로 늘 회전도 맞춘다. 뚜껑을 비뚤게 집거나 박스가
    // 돌아가 있으면 끼울 때 한쪽이 먼저 닿는다.
    const bool align_rz = Wrist() || cli_.Flag("align-rz");

    for (int round = 1; round <= iterations; ++round) {
      const auto error = MeasureAlignment(camera, setup.tracker, frames, "align");
      if (!error) {
        std::cerr << "[오류] " << TargetName() << " 스티커를 읽지 못했습니다. 움직이지 않았습니다.\n";
        return 1;
      }
      // 고정 카메라는 회전을 0.4배쯤으로만 보여서 각도 오차가 보정에서 2.5배로 커진다.
      // --align-rz 가 없으면 회전은 접근 자세에서 맞춘 값으로 두고 XY 만 맞춘다.
      auto c = CorrectionFor(terms, *error);
      if (!align_rz) {
        c[2] = std::remainder(setup.view.tcp.rpy.rz - now.tcp.rpy.rz, 360.0);
      }
      const double distance = std::hypot(c[0], c[1]);
      std::cout << std::fixed << std::setprecision(2) << round << "회  " << FormatOffset(*error)
                << "  → 보정 X " << c[0] << " Y " << c[1] << " mm, rz " << c[2] << "°"
                << (align_rz ? "" : " (접근 자세 회전으로)") << "\n";
      if (distance <= tol_mm && std::abs(c[2]) <= tol_deg) {
        std::cout << "정렬됐습니다 (허용 " << tol_mm << " mm, " << tol_deg << "°).\n";
        if (UsesScan()) return GoToAlignedApproach(motion, setup, now);
        if (LidTarget()) PrintGraspHint(now);
        return 0;
      }
      DescPose target = now.tcp;
      target.tran.x += c[0];
      target.tran.y += c[1];
      target.rpy.rz = std::remainder(target.rpy.rz + c[2], 360.0);
      std::string state;
      if (!OnApproachPath(target, setup.view, state)) {
        std::cerr << "[오류] 보정 목표가 " << ViewName() << " 에서 보정 범위(" << AlignRange()
                  << ")를 벗어납니다 (" << state << ").\n       "
                  << (LidTarget() ? "뚜껑 놓는 자리를 확인하세요."
                                  : "뚜껑을 다시 집거나 리모 위치를 확인하세요.")
                  << " 움직이지 않았습니다.\n";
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

  // scan 자세에서 정렬을 마친 뒤: 대상이 기준 때보다 옮겨진 만큼(XY·rz)을 접근 자세에 적용한
  // 자리로 관절 이동한다. 박스면 그 자리를 파일에 남겨 descend 가 시작 위치로 확인한다.
  int GoToAlignedApproach(fr5::MotionController& motion, const Setup& setup,
                          const fr5::TaughtPose& now) {
    const auto moved = packing::transfer_alignment(setup.reference_tcp, ToPackingTcp(now.tcp),
                                                   ToPackingTcp(setup.approach.tcp));
    DescPose target = setup.approach.tcp;
    target.tran.x = moved.x_mm;
    target.tran.y = moved.y_mm;
    target.rpy.rz = moved.rz_deg;
    std::cout << std::fixed << std::setprecision(2) << "기준 대비 " << TargetName() << " 이동량을 "
              << ApproachName() << " 에 적용: X " << target.tran.x - setup.approach.tcp.tran.x
              << " Y " << target.tran.y - setup.approach.tcp.tran.y << " mm, rz "
              << std::remainder(target.rpy.rz - setup.approach.tcp.rpy.rz, 360.0) << "°\n"
              << std::setprecision(3) << "목표 TCP x " << target.tran.x << " y " << target.tran.y
              << " z " << target.tran.z << " rz " << target.rpy.rz << "\n";
    std::string state;
    if (!OnApproachPath(target, setup.approach, state)) {
      std::cerr << "[오류] 옮긴 목표가 " << ApproachName() << " 에서 보정 범위(" << AlignRange()
                << ")를 벗어납니다 (" << state << "). 움직이지 않았습니다.\n";
      return 1;
    }
    fr5::TaughtPose goal;
    if (!motion.SolveIkNearCurrent(target, goal)) {
      std::cerr << "[오류] 옮긴 목표에 역운동학 해가 없습니다. 움직이지 않았습니다.\n";
      return 1;
    }
    goal.name = ApproachName() + "(aligned)";
    const double max_joint = ToDouble(cli_, "max-joint-delta");
    double worst = 0;
    std::cout << std::setprecision(2) << ViewName() << " → " << ApproachName()
              << " 관절 이동 [deg]:";
    for (int i = 0; i < 6; ++i) {
      const double d = goal.joints.jPos[i] - now.joints.jPos[i];
      worst = std::max(worst, std::abs(d));
      std::cout << "  J" << i + 1 << " " << std::showpos << d << std::noshowpos;
    }
    std::cout << "\n";
    if (worst > max_joint) {
      std::cerr << "[오류] 한 관절이 " << worst << "° 돌아야 합니다 (--max-joint-delta "
                << max_joint << "). 다른 자세 해일 수 있어 움직이지 않았습니다.\n";
      return 1;
    }
    if (!cli_.Flag("confirm-motion")) {
      std::cout << "계획만 출력했습니다. 움직이려면 --confirm-motion 을 붙이세요.\n";
      return 0;
    }
    // 관절 이동이라 TCP 경로는 직선이 아니다. 두 자세 모두 대상 위 높이에 있어야 한다.
    if (!motion.MoveTo(goal, cli_.GetInt("vel"))) return 1;
    fr5::TaughtPose after;
    if (!motion.ReadCurrent(after)) return 1;
    std::cout << std::setprecision(3) << "도착 TCP x " << after.tcp.tran.x << " y "
              << after.tcp.tran.y << " z " << after.tcp.tran.z << " rz " << after.tcp.rpy.rz
              << "\n";
    if (LidTarget()) {
      PrintGraspHint(after);
      return 0;
    }
    if (!SaveAligned(target)) {
      std::cerr << "[오류] 정렬 자리 파일을 쓸 수 없습니다: " << cli_.GetString("box-aligned-file")
                << "\n";
      return 1;
    }
    std::cout << "정렬 자리를 저장했습니다: " << cli_.GetString("box-aligned-file")
              << "\n다음: packing_tool descend --target=box (이 자리에서 시작)\n";
    return 0;
  }

  // 정렬 자리 파일: 주석(#) 줄 뒤에 "x y z rx ry rz 저장시각(epoch s)" 한 줄.
  bool SaveAligned(const DescPose& at) const {
    std::ofstream out(cli_.GetString("box-aligned-file"));
    if (!out) return false;
    const double epoch = std::chrono::duration<double>(
                             std::chrono::system_clock::now().time_since_epoch())
                             .count();
    out << std::setprecision(10) << "# packing_tool align --target=box 가 옮긴 "
        << cli_.GetString("approach-pose") << " 자리 (x y z rx ry rz epoch)\n"
        << at.tran.x << " " << at.tran.y << " " << at.tran.z << " " << at.rpy.rx << " "
        << at.rpy.ry << " " << at.rpy.rz << " " << epoch << "\n";
    return static_cast<bool>(out);
  }

  // 정렬 자리와 저장한 지 몇 초 지났는지. 없거나 읽을 수 없으면 비운다.
  std::optional<std::pair<packing::TcpPose, double>> LoadAligned() const {
    std::ifstream in(cli_.GetString("box-aligned-file"));
    std::string line;
    while (std::getline(in, line)) {
      if (line.empty() || line[0] == '#') continue;
      std::istringstream values(line);
      packing::TcpPose p{};
      double epoch = 0;
      if (!(values >> p.x_mm >> p.y_mm >> p.z_mm >> p.rx_deg >> p.ry_deg >> p.rz_deg >> epoch)) {
        return std::nullopt;
      }
      const double now = std::chrono::duration<double>(
                             std::chrono::system_clock::now().time_since_epoch())
                             .count();
      return std::make_pair(p, now - epoch);
    }
    return std::nullopt;
  }

  // 뚜껑에 맞춘 뒤에는 XY·회전을 그대로 두고 집는 높이로 수직으로만 내려가야 한다.
  // pose_tool goto lid_grasp 로 가면 티칭한 XY 로 돌아가 정렬이 지워진다.
  void PrintGraspHint(const fr5::TaughtPose& now) const {
    fr5::PoseStore store(cli_.GetString("pose-file"));
    store.Load();
    const auto* grasp = store.Find(cli_.GetString("grasp-pose"));
    if (!grasp) {
      std::cout << "다음: XY·회전을 그대로 두고 집는 높이까지 수직으로 내려가세요 ("
                << cli_.GetString("grasp-pose") << " 자세가 없어 높이를 모릅니다).\n";
      return;
    }
    std::cout << std::fixed << std::setprecision(3)
              << "다음: XY·회전은 그대로 두고 " << cli_.GetString("grasp-pose") << " 높이로 수직 하강 ("
              << now.tcp.tran.z - grasp->tcp.tran.z << " mm)\n"
              << "  ./build/nudge_tool to --az=" << grasp->tcp.tran.z
              // nudge_tool to 는 기본으로 z 0 아래로 가지 않는다 (--min-z). 바닥은 약 -60 mm.
              << " --min-z=" << std::setprecision(0) << std::floor(grasp->tcp.tran.z - 10)
              << " --vel=15 --confirm-motion\n";
  }

  // ── 덮은 뒤 확인 (CLOSURE) ───────────────────────────────────────────────────
  //
  // 뚜껑을 놓고 접근 자세 높이로 올라온 뒤, 컬러에 정렬된 뎁스로 뚜껑 윗면 평면을 맞춘다.
  // 제대로 덮였을 때 같은 자세에서 잡은 기준 평면과 견주어 틈·기울기를 내고 assess_closure 로
  // 판정해 /packing/report 로 보낸다. 수평면은 로봇이 XY 로 옮기거나 수직축으로 돌아도 카메라에서
  // 같은 평면으로 보이므로(align 이 옮긴 자리도 됨), 높이·rx·ry 만 기준과 같으면 된다.

  struct ClosureReference {
    cv::Rect roi;
    packing::DepthPlane plane{};
  };

  std::string ClosurePath() const { return cli_.GetString("closure-reference-file"); }

  bool SaveClosureReference(const ClosureReference& r, const DescPose& at) const {
    std::ofstream out(ClosurePath());
    if (!out) return false;
    out << std::setprecision(10)
        << "# packing closure reference: roi x y w h (px), depth plane z = a x + b y + c (camera mm)\n"
        << "# measured at TCP " << at.tran.x << " " << at.tran.y << " " << at.tran.z << " rx "
        << at.rpy.rx << " ry " << at.rpy.ry << " rz " << at.rpy.rz << "\n"
        << r.roi.x << " " << r.roi.y << " " << r.roi.width << " " << r.roi.height << " "
        << r.plane.a << " " << r.plane.b << " " << r.plane.c << "\n";
    return static_cast<bool>(out);
  }

  std::optional<ClosureReference> LoadClosureReference() const {
    std::ifstream in(ClosurePath());
    std::string line;
    while (std::getline(in, line)) {
      if (line.empty() || line[0] == '#') continue;
      std::istringstream values(line);
      ClosureReference r;
      if (!(values >> r.roi.x >> r.roi.y >> r.roi.width >> r.roi.height >> r.plane.a >>
            r.plane.b >> r.plane.c) ||
          r.roi.width <= 0 || r.roi.height <= 0) {
        return std::nullopt;
      }
      return r;
    }
    return std::nullopt;
  }

  // 뎁스가 기준과 같은 눈높이에서 찍히는지 본다: 접근 자세의 수직 경로 위, 높이 ±2 mm,
  // rx·ry ±0.5°. 몸이 기울면 수평면도 카메라에서 기울어 보여 그만큼 기울기로 잡힌다.
  bool AtClosurePose(fr5::MotionController& motion, fr5::RobotSession& session,
                     const fr5::TaughtPose& approach, fr5::TaughtPose& now) {
    if (!ReadyAtApproach(motion, session, approach, now)) return false;
    const auto off = [](double a, double b) { return std::abs(std::remainder(a - b, 360.0)); };
    if (std::abs(now.tcp.tran.z - approach.tcp.tran.z) > 2.0 ||
        off(now.tcp.rpy.rx, approach.tcp.rpy.rx) > 0.5 ||
        off(now.tcp.rpy.ry, approach.tcp.rpy.ry) > 0.5) {
      std::cerr << std::fixed << std::setprecision(2) << "[오류] 뚜껑을 놓고 " << ApproachName()
                << " 높이로 올라온 자세에서 잽니다 (지금 z " << now.tcp.tran.z << ", 기준 z "
                << approach.tcp.tran.z << ", rx·ry 는 기준과 0.5° 안).\n";
      return false;
    }
    return true;
  }

  // ROI 안의 뎁스를 frames 장 모아 카메라 좌표 점으로 바꾼다 (2 px 간격, 0.1~1.5 m 만).
  std::vector<packing::Point3> CollectDepthPoints(fr5::RosDepthSource& depth, const cv::Rect& roi,
                                                  int frames) const {
    std::vector<packing::Point3> points;
    const auto k = depth.intrinsics();
    cv::Mat d;
    for (int i = 0; i < frames; ++i) {
      if (!depth.Read(d, 3000)) break;
      const cv::Rect inside = roi & cv::Rect(0, 0, d.cols, d.rows);
      for (int v = inside.y; v < inside.y + inside.height; v += 2) {
        const auto* row = d.ptr<std::uint16_t>(v);
        for (int u = inside.x; u < inside.x + inside.width; u += 2) {
          const double z = row[u];
          if (z < 100 || z > 1500) continue;
          points.push_back({(u - k.cx) * z / k.fx, (v - k.cy) * z / k.fy, z});
        }
      }
    }
    return points;
  }

  std::unique_ptr<fr5::RosDepthSource> OpenDepth() const {
    auto depth = std::make_unique<fr5::RosDepthSource>(
        cli_.GetString("depth-topic"), cli_.GetString("depth-info-topic"),
        cli_.GetInt("camera-timeout-ms"));
    const auto k = depth->intrinsics();
    if (k.width != cli_.GetInt("width") || k.height != cli_.GetInt("height")) {
      throw std::runtime_error("뎁스 해상도 " + std::to_string(k.width) + "x" +
                               std::to_string(k.height) + " 가 --width·--height 와 다릅니다 " +
                               "(컬러에 정렬된 뎁스를 쓰고, 카메라 해상도를 맞추세요)");
    }
    return depth;
  }

  // 제대로 덮인 상태에서: 뚜껑 윗면 영역을 고르고 그 평면을 기준으로 저장한다.
  int RunClosureReference() {
    fr5::PoseStore store(cli_.GetString("pose-file"));
    store.Load();
    const auto* approach = store.Find(ApproachName());
    if (!approach) {
      std::cerr << "[오류] 접근 자세가 없습니다: " << ApproachName() << "\n";
      return 1;
    }
    FrameSource color(cli_);
    auto depth = OpenDepth();
    fr5::RobotSession session(cli_.GetString("ip"));
    if (!session.Connect()) return 1;
    fr5::MotionController motion(session.robot());
    fr5::TaughtPose now;
    if (!motion.RequireExpectedTool() || !AtClosurePose(motion, session, *approach, now)) {
      session.Exit(1);
    }
    cv::Mat frame;
    if (!color.Read(frame, true)) {
      std::cerr << "[오류] 컬러 영상을 받지 못했습니다.\n";
      session.Exit(1);
    }
    cv::Rect roi;
    if (const std::string& given = cli_.GetString("closure-roi"); !given.empty()) {
      // x,y,w,h 로 바로 준다 (창 없이 기준을 잡을 때).
      char sep1 = 0, sep2 = 0, sep3 = 0;
      std::istringstream in(given);
      if (!(in >> roi.x >> sep1 >> roi.y >> sep2 >> roi.width >> sep3 >> roi.height) ||
          sep1 != ',' || sep2 != ',' || sep3 != ',') {
        std::cerr << "[오류] --closure-roi 는 x,y,w,h 꼴입니다: " << given << "\n";
        session.Exit(2);
      }
      roi &= cv::Rect(0, 0, frame.cols, frame.rows);
    } else {
      std::cout << "제대로 덮인 뚜껑 윗면만 들어가게 드래그하고 Enter (취소: c).\n"
                << "그리퍼 손가락·박스 벽·그림자·손잡이는 빼세요.\n";
      roi = cv::selectROI("Closure reference | lid top", frame, true, false);
      cv::destroyAllWindows();
    }
    cv::Mat marked = frame.clone();
    cv::rectangle(marked, roi, {0, 0, 255}, 2);
    cv::imwrite(ClosurePath() + ".jpg", marked);
    if (roi.width < 20 || roi.height < 20) {
      std::cout << "영역을 고르지 않아 저장하지 않았습니다.\n";
      session.Exit(0);
    }
    const auto points = CollectDepthPoints(*depth, roi, cli_.GetInt("closure-frames"));
    const auto plane = packing::fit_depth_plane(points);
    if (!plane) {
      std::cerr << "[오류] 고른 영역에서 뎁스 평면을 맞추지 못했습니다 (유효 점 " << points.size()
                << "개). 영역을 넓히거나 다시 고르세요.\n";
      session.Exit(1);
    }
    const auto check = packing::measure_closure(*plane, points);
    ClosureReference reference{roi, *plane};
    if (!SaveClosureReference(reference, now.tcp)) {
      std::cerr << "[오류] 기준 파일을 쓸 수 없습니다: " << ClosurePath() << "\n";
      session.Exit(1);
    }
    std::cout << std::fixed << std::setprecision(1) << "덮개 기준을 저장했습니다: " << ClosurePath()
              << "\n  영역 " << roi.x << "," << roi.y << " " << roi.width << "x" << roi.height
              << " px, 평면 위 점 " << (check ? check->used : 0) << "/" << points.size()
              << "개, 영역 가운데 거리 "
              << plane->a * (roi.x + roi.width / 2.0 - depth->intrinsics().cx) * plane->c /
                         depth->intrinsics().fx +
                     plane->b * (roi.y + roi.height / 2.0 - depth->intrinsics().cy) * plane->c /
                         depth->intrinsics().fy +
                     plane->c
              << " mm (대략)\n";
    session.Exit(0);
  }

  // 덮은 뒤: 틈·기울기를 재어 판정하고 보낸다. KIT_READY 면 0, 그 밖에는 1.
  int RunClosure() {
    const auto reference = LoadClosureReference();
    if (!reference) {
      std::cerr << "[오류] 덮개 기준 파일을 읽을 수 없습니다: " << ClosurePath()
                << "\n       제대로 덮인 상태에서 packing_tool closure-reference --target=box 로 먼저 잡으세요.\n";
      return 1;
    }
    fr5::PoseStore store(cli_.GetString("pose-file"));
    store.Load();
    const auto* approach = store.Find(ApproachName());
    if (!approach) {
      std::cerr << "[오류] 접근 자세가 없습니다: " << ApproachName() << "\n";
      return 1;
    }
    auto depth = OpenDepth();
    fr5::RobotSession session(cli_.GetString("ip"));
    if (!session.Connect()) return 1;
    fr5::MotionController motion(session.robot());
    fr5::TaughtPose now;
    if (!motion.RequireExpectedTool() || !AtClosurePose(motion, session, *approach, now)) {
      session.Exit(1);
    }
    const auto points = CollectDepthPoints(*depth, reference->roi, cli_.GetInt("closure-frames"));
    const auto measured = packing::measure_closure(reference->plane, points);
    std::optional<double> gap, tilt;
    if (measured) {
      gap = measured->gap_mm;
      tilt = measured->tilt_deg;
    }
    const std::string state =
        packing::assess_closure(gap, tilt, cli_.Flag("closure-retry"));
    std::cout << std::fixed << std::setprecision(2);
    if (measured) {
      std::cout << "틈 " << measured->gap_mm << " mm ("
                << (measured->offset_mm >= 0 ? "기준보다 떠 있음" : "기준보다 낮음/뚜껑 없음")
                << "), 기울기 " << measured->tilt_deg << "°, 평면 위 점 " << measured->used << "/"
                << points.size() << "개\n";
    } else {
      std::cout << "뎁스 평면을 맞추지 못했습니다 (유효 점 " << points.size() << "개).\n";
    }
    std::cout << "판정: " << state << " (합격 기준 틈 5 mm, 기울기 4°"
              << (cli_.Flag("closure-retry") ? ", 다시 덮은 뒤라 불합격이면 PACK_FAILED" : "")
              << ")\n";
    {
      // session.Exit 는 소멸자를 돌리지 않고 끝내므로, 발행기는 그 전에 닫아 전달을 마친다.
      fr5::PackingPublisher ros(cli_.Flag("ros"));
      if (ros.active()) {
        packing::Report out;
        out.phase = "CLOSURE";
        out.state = state;
        out.gap_mm = gap;
        out.tilt_deg = tilt;
        ros.Publish(out);
      }
    }
    session.Exit(state == "KIT_READY" ? 0 : 1);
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
    const double blind_mm = ToDouble(cli_, "blind-mm");
    if (!(blind_mm >= 0)) {
      std::cerr << "[오류] --blind-mm 은 0 이상이어야 합니다.\n";
      return 2;
    }

    const auto reference = LoadReference();
    if (!reference) return 1;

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

    packing::StickerTracker tracker(cli_.GetInt("min-area"), StickerCount());
    tracker.restore(*reference);
    // 보정 파일이 있으면 시작 확인을 "기준 px 그대로" 대신 "박스와 정렬됨"으로 한다.
    // align 으로 XY 를 옮기면 스티커가 화면에서 움직이므로 기준 px 비교는 맞지 않는다.
    // 손목 카메라는 박스만 보므로 정렬 확인이 유일한 시작 확인이다. 그래서 보정 파일이 꼭 있어야 한다.
    calibration_ = LoadCalibration();
    if (Wrist() && !calibration_ && !UsesScan()) {
      std::cerr << "[오류] 보정 파일을 읽을 수 없습니다: " << CalibrationPath()
                << "\n       packing_tool calibrate --target=box 로 먼저 재세요.\n";
      return 1;
    }
    packing::SlipMonitor monitor(slip_px);
    packing::FollowLimits follow_limits{ToDouble(cli_, "skew-px"), ToDouble(cli_, "min-follow"),
                                        ToDouble(cli_, "max-follow"), ToDouble(cli_, "tilt-deg"),
                                        ToDouble(cli_, "tilt-total-deg"),
                                        ToDouble(cli_, "min-px-per-mm")};
    follow_limits.expect_from_last_step = Wrist();
    packing::FollowMonitor follow(follow_limits);
    std::optional<packing::TorqueMonitor> torque;
    if (Wrist()) {
      torque.emplace(packing::TorqueLimits{ToDouble(cli_, "torque-step-nm"),
                                           ToDouble(cli_, "torque-total-nm")});
    }
    Camera camera(cli_, cli_.Flag("show"));

    fr5::RobotSession session(cli_.GetString("ip"));
    if (!session.Connect()) return 1;
    session.Exit(Descend(session, camera, tracker, monitor, follow, torque, *approach, *seat_z,
                         step_mm, vel, max_steps, blind_mm));
  }

  // 관절 토크 6개를 몇 번 읽어 평균을 낸다 (한 번 읽은 값은 흔들린다). 못 읽으면 비운다.
  std::optional<std::array<double, 6>> ReadTorques(fr5::RobotSession& session) const {
    const int samples = std::max(1, cli_.GetInt("torque-samples"));
    std::array<double, 6> sum{};
    for (int i = 0; i < samples; ++i) {
      ROBOT_STATE_PKG state{};
      if (session.robot().GetRobotRealTimeState(&state) != 0) return std::nullopt;
      for (std::size_t j = 0; j < sum.size(); ++j) sum[j] += state.jt_cur_tor[j];
      // 실시간 상태는 8 ms 마다 바뀐다. 같은 값을 거듭 읽지 않게 한 주기씩 띄운다.
      std::this_thread::sleep_for(std::chrono::milliseconds(8));
    }
    for (auto& value : sum) value /= samples;
    return sum;
  }

  // FollowMonitor 의 상태 이름은 뚜껑(LID) 기준이다. 손목 카메라는 박스를 보므로 BOX 로 바꿔
  // 내보낸다 (STOP_LID_SKEW → STOP_BOX_SKEW). 어느 쪽을 봤는지가 상태 이름에 남는다.
  std::string FollowState(const char* state) const {
    std::string text = state;
    if (!Wrist()) return text;
    const auto at = text.find("LID");
    if (at != std::string::npos) text.replace(at, 3, "BOX");
    return text;
  }

  int Descend(fr5::RobotSession& session, Camera& camera, packing::StickerTracker& tracker,
              packing::SlipMonitor& monitor, packing::FollowMonitor& follow,
              std::optional<packing::TorqueMonitor>& torque, const fr5::TaughtPose& approach,
              double seat_z, double step_mm, int vel, int max_steps, double blind_mm) {
    // 고정 카메라(fixed): 시작할 때 박스와 정렬됐는지(보정 파일이 없으면 기준 px 그대로인지) 보고,
    //   그 뒤로는 뚜껑 양쪽이 로봇을 따라 같은 만큼 내려오는지 본다.
    // 손목 카메라(wrist): 시작할 때 박스와 정렬됐는지 보고, 그 뒤로는 박스 양쪽 스티커가 예상대로
    //   움직이는지(박스가 밀리지 않는지)와 관절 토크(뚜껑이 걸려 눌리지 않는지)를 함께 본다.
    //   뚜껑이 그리퍼 안에서 밀리는 것은 카메라로 안 보이므로 토크가 잡는다.
    const bool wrist = Wrist();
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

    std::cout << std::fixed << std::setprecision(1) << "안착 높이 " << seat_z << " mm, 한 단계 "
              << step_mm << " mm, 카메라 " << (wrist ? "손목 (박스를 본다)" : "고정") << "\n";
    if (wrist) {
      std::cout << std::setprecision(2) << "토크 한도: 한 단계 " << cli_.GetString("torque-step-nm")
                << " N·m, 처음부터 " << cli_.GetString("torque-total-nm") << " N·m";
      if (blind_mm > 0) std::cout << ", 안착 위 " << blind_mm << " mm 안에서는 박스가 가려져도 토크로만 본다";
      std::cout << "\n";
    }

    // 시작 자세는 접근 자세에서 보정 범위 안이어야 한다 (align 으로 옮긴 자리 포함).
    // 하강 중에는 이 시작 자세의 XY·회전에서 벗어나지 않는 수직 하강만 한다.
    std::string start_state;
    if (!OnApproachPath(now.tcp, approach, start_state)) {
      std::cerr << "[오류] " << PathReason(start_state) << " (" << start_state
                << "). " << cli_.GetString("approach-pose") << " 에서 보정 범위(" << AlignRange()
                << ") 안에서 시작하세요. 움직이지 않았습니다.\n";
      return 1;
    }
    // scan 자세를 쓰면 여기서는 박스 스티커 두 개가 다 보이지 않으므로 카메라로 정렬을 확인할 수
    // 없다. 대신 align 이 옮겨 준 자리(정렬 자리 파일)에 그대로 있는지 본다.
    if (UsesScan()) {
      const auto aligned = LoadAligned();
      if (!aligned) {
        std::cerr << "[오류] 정렬 자리 파일을 읽을 수 없습니다: " << cli_.GetString("box-aligned-file")
                  << "\n       packing_tool align --target=box --confirm-motion 으로 먼저 맞추세요.\n";
        return 1;
      }
      const double max_age = ToDouble(cli_, "aligned-max-age-s");
      if (!(aligned->second >= 0 && aligned->second <= max_age)) {
        std::cerr << std::fixed << std::setprecision(0) << "[오류] 정렬한 지 " << aligned->second
                  << " 초 지났습니다 (--aligned-max-age-s " << max_age
                  << "). 박스가 움직였을 수 있으니 align 을 다시 하세요. 움직이지 않았습니다.\n";
        return 1;
      }
      const double tol_mm = ToDouble(cli_, "align-tol-mm");
      const double tol_deg = ToDouble(cli_, "align-tol-deg");
      const auto& a = aligned->first;
      const double off_mm = std::hypot(now.tcp.tran.x - a.x_mm, now.tcp.tran.y - a.y_mm);
      const double off_deg = std::abs(std::remainder(now.tcp.rpy.rz - a.rz_deg, 360.0));
      std::cout << std::fixed << std::setprecision(2) << "정렬 자리에서 XY " << off_mm << " mm, rz "
                << off_deg << "° (" << std::setprecision(0) << aligned->second << " 초 전 정렬)\n";
      if (off_mm > tol_mm || off_deg > tol_deg || now.tcp.tran.z > a.z_mm + 2.0) {
        std::cerr << std::setprecision(2) << "[오류] align 이 옮겨 준 자리가 아닙니다 (허용 " << tol_mm
                  << " mm, " << tol_deg << "°). 움직이지 않았습니다.\n";
        return 1;
      }
    }
    const DescPose start = now.tcp;
    double previous_z = now.tcp.tran.z;
    // 박스 스티커가 가려져 카메라 감시를 그만둔 뒤인가 (손목, --blind-mm 안에서만).
    // scan 자세를 쓰면 처음부터 토크로만 본다: 뚜껑을 쥐고 box_approach 에 오면 쥔 뚜껑이 화면
    // 가운데를 가려 박스 스티커가 하나도 보이지 않는다 (2026-11-30 확인).
    bool box_hidden = wrist && UsesScan();
    if (box_hidden) std::cout << "하강 중 판정: 토크만 본다 (scan 자세를 쓰면 접근 자세에서 박스 스티커가 가려진다)\n";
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
      if (step == 1 && calibration_ && !UsesScan()) {
        const auto error = tracker.alignment_error(result.pose);
        if (!error) {
          std::cerr << "[오류] " << TargetName()
                    << " 스티커를 읽지 못해 정렬을 확인할 수 없습니다. 움직이지 않았습니다.\n";
          return 1;
        }
        auto c = CorrectionFor(*calibration_, *error);
        // --align-rz 가 없으면 회전은 카메라로 판단하지 않고 box_approach 회전과 비교한다.
        // 손목 카메라는 회전을 그대로 보므로 늘 카메라로 판단한다 (align 과 같다).
        if (!wrist && !cli_.Flag("align-rz")) {
          c[2] = std::remainder(approach.tcp.rpy.rz - now.tcp.rpy.rz, 360.0);
        }
        const double tol_mm = ToDouble(cli_, "align-tol-mm");
        const double tol_deg = ToDouble(cli_, "align-tol-deg");
        std::cout << std::fixed << std::setprecision(2) << "시작 정렬  " << FormatOffset(*error)
                  << "  (보정 X " << c[0] << " Y " << c[1] << " mm, rz " << c[2] << "°)\n";
        if (std::hypot(c[0], c[1]) > tol_mm || std::abs(c[2]) > tol_deg) {
          std::cerr << "[오류] 박스와 정렬되지 않았습니다 (허용 " << tol_mm << " mm, " << tol_deg
                    << "°). packing_tool align" << (wrist ? " --target=box" : "")
                    << " 으로 먼저 맞추세요. 움직이지 않았습니다.\n";
          return 1;
        }
      } else if (step == 1 && !UsesScan()) {
        slip = monitor.observe(travel);
      }

      // 카메라 판정: 고정은 뚜껑 스티커(2, 3), 손목은 박스 스티커(0, 1).
      const std::size_t first = wrist ? 0 : 2;
      std::optional<packing::LidPixels> pair;
      if (result.points[first] && result.points[first + 1]) {
        pair = packing::LidPixels{{result.points[first]->x, result.points[first]->y},
                                  {result.points[first + 1]->x, result.points[first + 1]->y}};
      }
      // 하강 끝에서 뚜껑이 박스 스티커를 가릴 수 있다. --blind-mm 안에서 놓친 것은 정지로 보지
      // 않고, 그 뒤로는 토크로만 본다. 밖에서 놓친 것은 그대로 정지다.
      if (wrist && !pair && now.tcp.tran.z - seat_z <= blind_mm) box_hidden = true;
      if (!monitor.stopped() && !box_hidden) {
        slip = FollowState(follow.observe(pair, previous_z - now.tcp.tran.z));
      } else if (box_hidden) {
        slip = "BOX_HIDDEN";
      }
      if (torque && !monitor.stopped() && !follow.stopped()) {
        const std::string torque_state = torque->observe(ReadTorques(session));
        if (torque->stopped()) slip = torque_state;
      }
      previous_z = now.tcp.tran.z;
      const bool stopped = monitor.stopped() || follow.stopped() || (torque && torque->stopped());
      const bool judged = step > 1 && !box_hidden;

      std::ostringstream travel_text;
      travel_text << std::fixed << std::setprecision(2);
      if (travel) travel_text << *travel << " px";
      else travel_text << "lost";

      std::ostringstream report;
      report << std::fixed << std::setprecision(1) << step << "단계  Z " << now.tcp.tran.z << " mm  ";
      if (!wrist) report << "뚜껑 이동 " << travel_text.str() << "  ";
      report << slip;
      if (judged) {
        report << std::setprecision(2) << "  [좌우 차 " << follow.skew_px() << " px, 따라옴 ";
        if (const auto ratio = follow.ratio()) report << *ratio;
        else report << "-";
        report << ", 기울기 " << follow.tilt_deg() << " (누적 " << follow.total_tilt_deg()
               << ") deg]";
      }
      if (torque && step > 1) {
        report << std::setprecision(2) << "  [토크 J" << torque->step_joint() << " "
               << torque->step_nm() << " N·m, 처음부터 " << torque->total_nm() << " N·m]";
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
        if (judged) {
          out.skew_px = follow.skew_px();
          out.follow_ratio = follow.ratio();
        }
        ros.Publish(out);
      }

      // cv::putText 는 한글을 못 그리므로 화면 글자는 영문으로 따로 만든다.
      std::ostringstream overlay;
      overlay << std::fixed << std::setprecision(1) << "step " << step << "  Z "
              << now.tcp.tran.z << " mm  ";
      if (!wrist) overlay << "lid travel " << travel_text.str() << "  ";
      overlay << slip;
      camera.Show(result, overlay.str());

      if (stopped && step == 1 && monitor.stopped()) {
        // 1단계 정지는 하강 중 밀림이 아니라 시작 위치가 기준과 다르다는 뜻이다.
        std::cerr << std::setprecision(2) << "[정지] 뚜껑이 기준 위치에서 " << monitor.worst_px()
                  << " px 벗어나 있습니다 (" << slip << "). 움직이지 않았습니다.\n"
                  << "       기준을 잡은 뒤 카메라나 그리퍼 안의 뚜껑이 움직였습니다."
                  << " 그대로면 기준을 다시 잡으세요.\n";
        return 1;
      }
      if (stopped) {
        std::cerr << "[정지] " << SlipReason(slip) << " (" << slip << std::setprecision(2)
                  << ", 좌우 차 최대 " << follow.worst_skew_px() << " px";
        if (torque) {
          std::cerr << ", 토크 한 단계 최대 " << torque->worst_step_nm() << " N·m, 처음부터 최대 "
                    << torque->worst_total_nm() << " N·m";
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
        std::cout << std::setprecision(1) << "안착 높이 " << seat_z << " mm 에 닿았습니다. "
                  << std::setprecision(2) << "좌우 차 최대 " << follow.worst_skew_px() << " px";
        if (torque) {
          std::cout << ", 토크 한 단계 최대 " << torque->worst_step_nm() << " N·m, 처음부터 최대 "
                    << torque->worst_total_nm() << " N·m";
        }
        std::cout << ".\n다음: 그리퍼를 열고 " << cli_.GetString("approach-pose")
                  << " 높이로 수직으로 올라가 packing_tool closure --target=box 로 틈·기울기를 잽니다.\n";
        // 화면이 "다 내려왔다"를 알도록 끝 상태도 보낸다 (위 단계 보고는 내려가기 전 상태다).
        if (ros.active()) {
          packing::Report out;
          out.phase = "DESCEND";
          out.state = "SEATED";
          out.descended_mm = start.tran.z - now.tcp.tran.z;
          ros.Publish(out);
        }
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
      .AddValue("reference-file", "[fixed] 정렬 기준 파일 (JSON)", "FR5_PACKING_REFERENCE",
                "packing_reference.json")
      .AddValue("target", "[wrist] 보는 대상: lid(집기 전 lid_approach) 또는 box(뚜껑을 들고 box_approach)",
                "", "box")
      .AddValue("lid-reference-file", "[wrist] 뚜껑 기준 파일", "FR5_PACKING_LID_REFERENCE",
                "packing_lid_reference.json")
      .AddValue("box-reference-file", "[wrist] 박스 기준 파일", "FR5_PACKING_BOX_REFERENCE",
                "packing_box_reference.json")
      .AddValue("lid-calibration-file", "[wrist] 뚜껑 XY·rz 보정 파일", "FR5_PACKING_LID_CALIBRATION",
                "packing_lid_calibration.txt")
      .AddValue("box-calibration-file", "[wrist] 박스 XY·rz 보정 파일", "FR5_PACKING_BOX_CALIBRATION",
                "packing_box_calibration.txt")
      .AddValue("lid-approach-pose", "[wrist] 뚜껑을 보는 접근 자세 이름 (--target=lid)", "",
                "lid_approach")
      .AddValue("grasp-pose", "[wrist] 집는 높이를 가져올 자세 이름 (align --target=lid 뒤 안내)", "",
                "lid_grasp")
      .AddValue("camera", "컬러 카메라 번호", "FR5_PACKING_CAMERA", "0")
      .AddValue("width", "카메라 가로 해상도 [px] (0 이면 카메라 기본값)", "FR5_PACKING_WIDTH", "640")
      .AddValue("height", "카메라 세로 해상도 [px] (0 이면 카메라 기본값)", "FR5_PACKING_HEIGHT",
                "480")
      .AddValue("camera-topic",
                "ROS 압축 영상 토픽 (주면 --camera 대신 이것을 읽는다. 예: /camera/camera/color/image_raw/compressed)",
                "FR5_PACKING_CAMERA_TOPIC", "")
      .AddValue("camera-timeout-ms", "--camera-topic: 첫 영상을 기다리는 시간 [ms]", "", "15000")
      .AddValue("min-area", "스티커로 볼 최소 덩어리 크기 [px]", "", "30")
      .AddValue("warmup-frames", "자동 노출이 자리 잡을 때까지 버리는 프레임 수", "", "5")
      .AddValue("slip-px", "뚜껑 스티커가 이만큼 움직이면 정지 [px] (실측해서 넣는다)",
                "FR5_PACKING_SLIP_PX", "4")
      .AddValue("camera-mount", "카메라 위치: wrist(손목, 뚜껑과 같이 움직임) 또는 fixed(고정)",
                "FR5_PACKING_CAMERA_MOUNT", "wrist")
      .AddValue("skew-px", "한 단계에서 좌우 스티커(고정: 뚜껑, 손목: 박스) 이동 차이 한도 [px]",
                "FR5_PACKING_SKEW_PX", "4")
      .AddValue("min-follow", "예상 이동 대비 최소 비율 (아래면 걸림·들림)", "", "0.5")
      .AddValue("max-follow", "예상 이동 대비 최대 비율 (위면 빠짐·밀림)", "", "1.8")
      .AddValue("tilt-deg", "한 단계에서 좌우 스티커 선이 도는 각도 한도 [deg]", "", "1")
      .AddValue("tilt-total-deg", "처음부터 누적된 각도 변화 한도 [deg]", "", "5")
      .AddValue("min-px-per-mm", "첫 단계에서 스티커가 보여야 하는 최소 이동 [px/mm]", "", "0.3")
      // 2026-11-30 실측: 뚜껑을 쥐고 box_approach 에서 lid_seat 까지 내려갈 때 한 단계 최대 0.17,
      // 처음부터 최대 0.12 N·m (공중 구간 0.07 / 0.12). 걸림을 일찍 잡도록 그 몇 배로 낮게 둔다.
      .AddValue("torque-step-nm", "[wrist] 한 단계에서 관절 토크 변화 한도 [N·m] (실측해서 넣는다)",
                "FR5_PACKING_TORQUE_STEP_NM", "0.3")
      .AddValue("torque-total-nm", "[wrist] 하강 시작부터 관절 토크 변화 한도 [N·m] (실측해서 넣는다)",
                "FR5_PACKING_TORQUE_TOTAL_NM", "0.6")
      .AddValue("torque-samples", "[wrist] 토크를 한 번 잴 때 평균 내는 횟수 (8 ms 간격)", "", "10")
      .AddValue("blind-mm", "[wrist] 안착 높이 위 이 거리 안에서는 박스 스티커가 가려져도 멈추지 않고 토크로만 본다 [mm]",
                "FR5_PACKING_BLIND_MM", "0")
      .AddValue("calibration-file", "[fixed] XY·rz 보정 파일", "FR5_PACKING_CALIBRATION",
                "packing_calibration.txt")
      .AddValue("cal-mm", "calibrate: X·Y 로 움직여 보는 거리 [mm]", "", "8")
      .AddValue("cal-deg", "calibrate: rz 로 돌려 보는 각도 [deg]", "", "1.5")
      .AddValue("measure-frames", "정렬 오차를 한 번 잴 때 읽는 프레임 수 (중앙값)", "", "15")
      .AddValue("align-tol-mm", "정렬 허용 오차 [mm] (align, 고정 카메라 descend 시작)", "", "0.5")
      .AddValue("align-tol-deg", "정렬 허용 오차 [deg]", "", "0.3")
      .AddValue("max-iterations", "align: 최대 보정 횟수", "", "5")
      .AddValue("align-max-mm", "접근 자세에서 보정으로 옮길 수 있는 XY 거리 [mm]", "", "30")
      .AddValue("align-max-deg", "접근 자세에서 보정으로 돌릴 수 있는 각도 [deg]", "", "8")
      .AddValue("step", "한 단계 하강량 [mm] (안착 높이 근처)", "", "10")
      .AddValue("coarse-step", "박스에서 먼 구간의 한 단계 하강량 [mm] (--step 보다 작으면 --step)", "", "10")
      .AddValue("fine-zone-mm", "안착 높이 위 이 거리 안에서는 --step 으로 내려간다 [mm]", "", "30")
      .AddValue("max-steps", "최대 하강 단계 수", "", "40")
      .AddValue("settle-ms", "한 단계 뒤 떨림이 잦아들기를 기다리는 시간 [ms]", "", "300")
      .AddValue("approach-pose", "수직 하강 경로의 기준 자세 이름", "", "box_approach")
      .AddValue("scan-pose", "[wrist] 박스 스티커를 보는 자세 이름 (비우면 접근 자세에서 본다)", "",
                "box_scan")
      .AddValue("lid-scan-pose", "[wrist] 뚜껑 스티커를 보는 자세 이름 (비우면 접근 자세에서 본다)",
                "", "lid_scan")
      .AddValue("max-joint-delta", "align: scan → 접근 자세 관절 이동에서 한 관절 최대 [deg]", "",
                "150")
      .AddValue("box-aligned-file", "[wrist] align --target=box 가 옮긴 자리를 남기는 파일", "",
                "packing_box_aligned.txt")
      .AddValue("aligned-max-age-s", "descend: 정렬 자리가 이보다 오래되면 시작하지 않는다 [s]",
                "", "600")
      .AddValue("depth-topic", "closure: 컬러에 정렬된 뎁스 토픽 (sensor_msgs/Image 16UC1)",
                "FR5_PACKING_DEPTH_TOPIC", "/camera/camera/aligned_depth_to_color/image_raw")
      .AddValue("depth-info-topic", "closure: 그 뎁스의 카메라 정보 토픽", "FR5_PACKING_DEPTH_INFO_TOPIC",
                "/camera/camera/aligned_depth_to_color/camera_info")
      .AddValue("closure-reference-file", "closure: 제대로 덮였을 때의 뚜껑 윗면 기준 파일",
                "FR5_PACKING_CLOSURE_REFERENCE", "packing_closure_reference.txt")
      .AddValue("closure-roi", "closure-reference: 뚜껑 윗면 영역 x,y,w,h [px] (비우면 창에서 드래그)", "", "")
      .AddValue("closure-frames", "closure: 평면을 맞출 때 모으는 뎁스 장 수", "", "5")
      .AddValue("seat-pose", "안착 높이를 가져올 자세 이름", "", "lid_seat")
      .AddValue("seat-z", "안착 높이를 직접 지정 [mm] (비우면 --seat-pose 의 z)", "", "")
      // 하강은 1~5 % 만 허용하므로 FR5_MOTION_VEL(기본 10)을 읽지 않는다.
      .AddValue("vel", "하강 속도 [%] (1~5)", "", "5")
      .AddValue("vel-max", "허용하는 최대 속도 [%] (안전 한도)", "FR5_MOTION_VEL_MAX", "30")
      .AddFlag("align-rz", "[fixed] 회전(rz)도 카메라로 보정한다 (고정 카메라는 회전을 약하게 봐서 기본은 끔, 손목은 늘 켬)")
      .AddFlag("show", "하강 중 카메라 화면을 띄운다")
      .AddFlag("closure-retry", "closure: 이미 한 번 다시 덮은 뒤의 확인 (불합격이면 RETRY_CLOSURE 대신 PACK_FAILED)")
      .AddFlag("ros", "진행 상태를 ROS 2 로 발행한다 (/packing_status, /packing/report)")
      .AddFlag("confirm-motion", "이동을 실제로 실행한다")
      .AddFlag("help", "도움말");
  if (!cli.Parse(argc, argv)) {
    std::cerr << "[오류] " << cli.error() << "\n";
    return 2;
  }
  if (cli.Flag("help") || cli.command().empty()) {
    std::cerr << "사용법: packing_tool reference [--target=lid|box]\n"
              << "        packing_tool calibrate [--target=lid|box] [--vel=5] [--confirm-motion]\n"
              << "        packing_tool align [--target=lid|box] [--vel=5] [--confirm-motion]\n"
              << "        packing_tool descend [--slip-px=<px>] [--vel=5] [--show] [--confirm-motion]\n"
              << "        packing_tool closure-reference --target=box   (제대로 덮인 상태에서 한 번)\n"
              << "        packing_tool closure --target=box [--ros] [--closure-retry]\n"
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
