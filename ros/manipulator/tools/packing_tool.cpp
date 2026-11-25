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
#include <cmath>
#include <cstddef>
#include <iomanip>
#include <iostream>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <utility>

#include <opencv2/highgui.hpp>
#include <opencv2/imgproc.hpp>
#include <opencv2/videoio.hpp>

#include "command_line.hpp"
#include "motion_controller.hpp"
#include "packing_logic.hpp"
#include "packing_reference.hpp"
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

const char* SlipReason(const std::string& state) {
  if (state == "STOP_LID_SLIP") return "뚜껑이 걸려 화면에서 밀렸습니다";
  return "뚜껑 스티커를 놓쳤습니다 (검출 실패는 정지로 봅니다)";
}

class Camera {
 public:
  Camera(int index, int warmup_frames, bool show) : show_(show) {
    if (!capture_.open(index)) {
      throw std::invalid_argument("카메라를 열 수 없습니다 (--camera " + std::to_string(index) + ")");
    }
    if (show_) cv::namedWindow(kWindow);
    cv::Mat discarded;
    // 자동 노출이 자리를 잡기 전 프레임으로는 색을 판정하지 않는다.
    for (int i = 0; i < warmup_frames; ++i) capture_.read(discarded);
  }

  // 한 장 받아 HSV 로 바꾼다. 실패하면 false.
  bool Grab() {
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

    cv::VideoCapture capture(cli_.GetInt("camera"));
    if (!capture.isOpened()) {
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
          || cv::getWindowProperty(kWindow, cv::WND_PROP_VISIBLE) < 1) {
        std::cout << "저장하지 않고 끝냈습니다.\n";
        return 0;
      }
      if (key == 'c' || key == 'C') tracker.clear();
      if (key != 'r' && key != 'R') continue;
      if (!result.pose) {
        std::cout << "네 스티커가 모두 보일 때 R 을 누르세요.\n";
        continue;
      }
      fr5::TaughtPose now;
      if (!motion.ReadCurrent(now)) return 1;
      if (!tracker.capture(*result.pose, ToPackingTcp(now.tcp))) continue;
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
    packing::SlipMonitor monitor(slip_px);
    Camera camera(cli_.GetInt("camera"), cli_.GetInt("warmup-frames"), cli_.Flag("show"));

    fr5::RobotSession session(cli_.GetString("ip"));
    if (!session.Connect()) return 1;
    session.Exit(Descend(session, camera, tracker, monitor, *approach, *seat_z, step_mm, vel,
                         max_steps, slip_px));
  }

  int Descend(fr5::RobotSession& session, Camera& camera, packing::StickerTracker& tracker,
              packing::SlipMonitor& monitor, const fr5::TaughtPose& approach, double seat_z,
              double step_mm, int vel, int max_steps, double slip_px) {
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
              << std::setprecision(2) << slip_px << " px\n";
    if (!(from_reference <= reference_tol)) {
      std::cerr << std::setprecision(1) << "[오류] 기준을 잡은 자세에서 " << reference_tol
                << " mm 안에 있어야 합니다. 기준 px 는 그 자리에서만 뜻이 있습니다.\n";
      return 1;
    }

    for (int step = 1; step <= max_steps; ++step) {
      // 촬영 → 판정: 움직이기 전에 지금 상태를 본다.
      if (!camera.Grab()) {
        std::cerr << "[오류] 카메라 영상이 끊겼습니다. 움직이지 않았습니다.\n";
        return 1;
      }
      const auto result = tracker.track(camera.hsv());
      const auto travel = tracker.lid_travel_px(result);
      const std::string slip = monitor.observe(travel);

      std::ostringstream travel_text;
      travel_text << std::fixed << std::setprecision(2);
      if (travel) travel_text << *travel << " px";
      else travel_text << "lost";

      std::ostringstream report;
      report << std::fixed << std::setprecision(1) << step << "단계  Z " << now.tcp.tran.z
             << " mm  뚜껑 이동 " << travel_text.str() << "  " << slip;
      if (const auto error = tracker.alignment_error(result.pose)) {
        report << std::setprecision(2) << "  (정렬 dX " << (*error)[0] << " dY " << (*error)[1]
               << " px, " << (*error)[2] << " deg)";
      } else if (!result.status.empty()) {
        report << "  (" << result.status << ")";
      }
      std::cout << report.str() << "\n";

      // cv::putText 는 한글을 못 그리므로 화면 글자는 영문으로 따로 만든다.
      std::ostringstream overlay;
      overlay << std::fixed << std::setprecision(1) << "step " << step << "  Z "
              << now.tcp.tran.z << " mm  lid travel " << travel_text.str() << "  " << slip;
      camera.Show(result, overlay.str());

      if (monitor.stopped()) {
        std::cerr << "[정지] " << SlipReason(slip) << " (" << slip << ", 최대 "
                  << std::setprecision(2) << monitor.worst_px() << " px).\n"
                  << "       올라오려면: ./build/nudge_tool box-step-up --vel=5 --confirm-motion\n";
        return 1;
      }

      // 다음 한 단계를 계획한다. XY·회전은 그대로 두고 Z 만 내린다.
      // XY 10 mm·높이 2 mm·각도 2° 는 nudge_tool box-step 과 같은 안전 범위이며,
      // packing_logic::check_on_approach_path 한 곳에서 판단한다.
      const packing::DescentLimits limits{step_mm, 10.0, 2.0, 2.0};
      const auto plan = packing::plan_descent_step(ToPackingTcp(now.tcp),
                                                   ToPackingTcp(approach.tcp), seat_z, limits);
      const std::string plan_state = plan.state;
      if (plan_state == "SEATED") {
        std::cout << std::setprecision(1) << "안착 높이 " << seat_z
                  << " mm 에 닿았습니다. 뚜껑 이동 최대 " << std::setprecision(2)
                  << monitor.worst_px() << " px.\n"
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
};

}  // namespace

int main(int argc, char** argv) {
  fr5::CommandLine cli;
  cli.AddValue("ip", "로봇 컨트롤러 IP", "FR5_IP", "")
      .AddValue("pose-file", "자세를 저장하는 CSV 파일", "FR5_POSE_FILE", "taught_poses.csv")
      .AddValue("reference-file", "정렬 기준 파일 (JSON)", "FR5_PACKING_REFERENCE",
                "packing_reference.json")
      .AddValue("camera", "컬러 카메라 번호", "FR5_PACKING_CAMERA", "0")
      .AddValue("min-area", "스티커로 볼 최소 덩어리 크기 [px]", "", "30")
      .AddValue("warmup-frames", "자동 노출이 자리 잡을 때까지 버리는 프레임 수", "", "5")
      .AddValue("slip-px", "뚜껑 스티커가 이만큼 움직이면 정지 [px] (실측해서 넣는다)", "", "4")
      .AddValue("step", "한 단계 하강량 [mm]", "", "10")
      .AddValue("max-steps", "최대 하강 단계 수", "", "40")
      .AddValue("settle-ms", "한 단계 뒤 떨림이 잦아들기를 기다리는 시간 [ms]", "", "300")
      .AddValue("approach-pose", "수직 하강 경로의 기준 자세 이름", "", "box_approach")
      .AddValue("seat-pose", "안착 높이를 가져올 자세 이름", "", "lid_seat")
      .AddValue("seat-z", "안착 높이를 직접 지정 [mm] (비우면 --seat-pose 의 z)", "", "")
      .AddValue("reference-tol-mm", "기준을 잡은 TCP 에서 허용하는 거리 [mm]", "", "10")
      // 하강은 1~5 % 만 허용하므로 FR5_MOTION_VEL(기본 10)을 읽지 않는다.
      .AddValue("vel", "하강 속도 [%] (1~5)", "", "5")
      .AddValue("vel-max", "허용하는 최대 속도 [%] (안전 한도)", "FR5_MOTION_VEL_MAX", "30")
      .AddFlag("show", "하강 중 카메라 화면을 띄운다")
      .AddFlag("confirm-motion", "이동을 실제로 실행한다")
      .AddFlag("help", "도움말");
  if (!cli.Parse(argc, argv)) {
    std::cerr << "[오류] " << cli.error() << "\n";
    return 2;
  }
  if (cli.Flag("help") || cli.command().empty()) {
    std::cerr << "사용법: packing_tool reference\n"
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
