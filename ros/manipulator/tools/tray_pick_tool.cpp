// 작업박스(트레이) 집기 도구 (키팅): 카메라가 구한 재료 위치(x, y)로 가서 재료를 집는다 (로봇이 움직인다!).
//
// pick_tool 을 바탕으로 키팅용으로 따로 만들었다. pick_tool 과 다른 점:
//   - 작업 범위를 코드에 두지 않고 설정(FR5_TRAY_X_MIN/MAX, FR5_TRAY_Y_MIN/MAX)에서 받는다. 없으면 움직이지 않는다.
//   - 그리퍼 방향(rz)의 기본값은 저장된 자세 scan_workbox 의 rz 다 (손목을 덜 돌린다). --yaw 로 바꿀 수 있다.
//   - 잡는 높이를 --grasp-z(절대 z)로 줄 수 있다. 키트박스 칸에 넣으려면 재료 윗부분을 잡아야 하기 때문이다.
//   - 꼬치 검사는 없다 (꼬치 자세를 쓰지 않는다).
//
// 하위 명령 (모두 --x=<mm> --y=<mm> 필요, 작업 좌표계 0 기준 재료 중심, --confirm-motion 필요):
//   approach   재료 위 hover 높이(바닥 + --hover-clear)까지 가서 멈춘다. 그리퍼는 수직, --open 만큼 연 상태.
//   grasp      approach 로 멈춰 있는 그 자리에서 내려가 그리퍼를 닫고, 잡았는지 확인한 뒤 hover 높이로 올라온다.
//   pick       approach + grasp 를 이어서 한다.
//
// 이동 순서(approach): 이동 높이를 닿는 한 가장 높은 값(250, 150, 100 mm)으로 정하고,
//   (필요하면 수직으로 올라간 뒤) 재료 위 이동 높이로 이동 → 수직으로 hover 높이까지 내려간다.
// 잡았는지 판단 (pick_tool 과 같다): 닫은 직후 상태가 2(물체 잡음)이고, 15 mm 들어 올린 뒤와 hover 도착 후에도
//   상태 2에 위치가 5% 안으로 같아야 성공. 아니면 그리퍼를 열고 hover 높이로 올라온 뒤 실패로 끝낸다.
//
// 안전 장치:
//   - 목표 x, y 가 작업 범위 안이어야 하고, 잡는 높이는 바닥 + 2 mm 보다 낮게 내려가지 않는다.
//   - 속도는 --vel (기본 20%), --vel-max 이하만 허용한다. 실패하면 거기서 멈춘다.
//   - grasp 는 현재 위치가 재료 위 hover 자리(x, y 3 mm, z 5 mm 이내, 수직)일 때만 내려간다.
//
// 실행 예: ./build/tray_pick_tool approach --x=666.3 --y=-66.1 --confirm-motion
//          ./build/tray_pick_tool grasp    --x=666.3 --y=-66.1 --grasp-z=-45 --confirm-motion
#include <chrono>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <thread>

#include "tool_main.hpp"
#include "command_line.hpp"
#include "gripper_controller.hpp"
#include "motion_controller.hpp"
#include "pose_store.hpp"
#include "robot_session.hpp"

namespace {

constexpr double kVerticalRx = -179.9;  // 수직(손가락이 아래)
constexpr double kMinGraspClear = 2.0;  // 잡는 높이는 바닥 + 이 값 아래로 내려가지 않는다
constexpr const char* kScanPose = "scan_workbox";

double ToDouble(const fr5::CommandLine& cli, const std::string& name) {
  const std::string& text = cli.GetString(name);
  try {
    size_t used = 0;
    double v = std::stod(text, &used);
    if (used != text.size()) throw std::invalid_argument(text);
    return v;
  } catch (const std::exception&) {
    throw std::invalid_argument("--" + name + " 는 숫자여야 합니다: '" + text + "'");
  }
}

struct Params {
  double x = 0, y = 0, yaw = 0, floor_z = -60, grasp_z = -54, hover_clear = 90;
  double x_min = 0, x_max = 0, y_min = 0, y_max = 0;
  int vel = 20, open_pct = 70;
  double hover_z() const { return floor_z + hover_clear; }
};

class TrayPickTool {
 public:
  explicit TrayPickTool(const fr5::CommandLine& cli) : cli_(cli) {}

  int Run() {
    const std::string& cmd = cli_.command();
    if (cmd != "approach" && cmd != "grasp" && cmd != "pick") {
      std::cerr << "[오류] 알 수 없는 명령: " << cmd << "\n";
      return 2;
    }
    if (!ReadParams()) return 2;
    std::cout << std::fixed << std::setprecision(1) << "목표: x " << p_.x << " y " << p_.y << " rz " << p_.yaw
              << " (hover z " << p_.hover_z() << ", 잡는 z " << p_.grasp_z << ")\n";
    if (!cli_.Flag("confirm-motion")) {
      std::cerr << "[안내] " << cmd << " 은 로봇을 움직입니다. 주변을 확인하고 --confirm-motion 을 붙이세요.\n";
      return 2;
    }
    fr5::RobotSession session(cli_.GetString("ip"));
    if (!session.Connect()) return 1;
    fr5::MotionController motion(session.robot());
    fr5::GripperOptions go;
    go.index = cli_.GetInt("index");
    go.vel_percent = cli_.GetInt("gripper-vel");
    go.force_percent = cli_.GetInt("force");
    fr5::GripperController gripper(session.robot(), go);
    int rc = 0;
    if (cli_.Flag("auto-mode") && !motion.SwitchToAutoMode()) rc = 1;
    if (rc == 0 && (cmd == "approach" || cmd == "pick") && !Approach(motion, gripper)) rc = 1;
    if (rc == 0 && (cmd == "grasp" || cmd == "pick") && !Grasp(motion, gripper)) rc = 1;
    session.Exit(rc);
  }

 private:
  bool ReadRange() {
    for (const char* name : {"tray-x-min", "tray-x-max", "tray-y-min", "tray-y-max"}) {
      if (cli_.GetString(name).empty()) {
        std::cerr << "[오류] 작업 범위가 없습니다 (--" << name << ", 환경 변수 FR5_TRAY_X_MIN 등). "
                  << ".env 에 작업박스 범위를 넣으세요. 움직이지 않았습니다.\n";
        return false;
      }
    }
    p_.x_min = ToDouble(cli_, "tray-x-min");
    p_.x_max = ToDouble(cli_, "tray-x-max");
    p_.y_min = ToDouble(cli_, "tray-y-min");
    p_.y_max = ToDouble(cli_, "tray-y-max");
    if (p_.x_min >= p_.x_max || p_.y_min >= p_.y_max) {
      std::cerr << "[오류] 작업 범위의 최소가 최대보다 작아야 합니다.\n";
      return false;
    }
    return true;
  }

  bool ReadParams() {
    if (cli_.GetString("x").empty() || cli_.GetString("y").empty()) {
      std::cerr << "[오류] --x, --y 가 필요합니다.\n";
      return false;
    }
    p_.x = ToDouble(cli_, "x");
    p_.y = ToDouble(cli_, "y");
    p_.floor_z = ToDouble(cli_, "floor-z");
    p_.hover_clear = ToDouble(cli_, "hover-clear");
    p_.grasp_z = cli_.GetString("grasp-z").empty() ? p_.floor_z + ToDouble(cli_, "grasp-clear") : ToDouble(cli_, "grasp-z");
    p_.vel = cli_.GetInt("vel");
    p_.open_pct = cli_.GetInt("open");
    const int vel_max = cli_.GetInt("vel-max");
    if (p_.vel < 1 || p_.vel > vel_max) {
      std::cerr << "[오류] --vel 은 1~" << vel_max << " 범위만 허용합니다.\n";
      return false;
    }
    if (!ReadRange()) return false;
    if (p_.x < p_.x_min || p_.x > p_.x_max || p_.y < p_.y_min || p_.y > p_.y_max) {
      std::cerr << "[오류] 목표 x, y 가 작업 범위 밖입니다 (x " << p_.x_min << "~" << p_.x_max << ", y " << p_.y_min << "~"
                << p_.y_max << "). 움직이지 않았습니다.\n";
      return false;
    }
    if (p_.grasp_z < p_.floor_z + kMinGraspClear) {
      std::cerr << "[오류] 잡는 높이 z " << p_.grasp_z << " 가 바닥 + " << kMinGraspClear << " mm 보다 낮습니다.\n";
      return false;
    }
    if (p_.hover_z() < p_.grasp_z + 20.0) {
      std::cerr << "[오류] hover 높이(바닥 + --hover-clear)가 잡는 높이보다 20 mm 넘게 높아야 합니다.\n";
      return false;
    }
    if (p_.open_pct < 20 || p_.open_pct > 100) {
      std::cerr << "[오류] --open 은 20~100 입니다.\n";
      return false;
    }
    if (!cli_.GetString("yaw").empty()) {
      p_.yaw = ToDouble(cli_, "yaw");
    } else {
      fr5::PoseStore store(cli_.GetString("pose-file"));
      store.Load();
      const fr5::TaughtPose* scan = store.Find(kScanPose);
      if (!scan) {
        std::cerr << "[오류] --yaw 가 없고 저장된 자세 " << kScanPose << " 도 없습니다.\n";
        return false;
      }
      p_.yaw = scan->tcp.rpy.rz;
    }
    return true;
  }

  DescPose Pose(double x, double y, double z) const {
    DescPose d;
    d.tran.x = x;
    d.tran.y = y;
    d.tran.z = z;
    d.rpy.rx = kVerticalRx;
    d.rpy.ry = 0.0;
    d.rpy.rz = p_.yaw;
    return d;
  }

  bool MoveTo(fr5::MotionController& motion, const DescPose& target, const char* what) {
    fr5::TaughtPose now;
    if (!motion.ReadCurrent(now)) return false;
    std::cout << std::fixed << std::setprecision(1) << "[이동] " << what << ": x " << target.tran.x << " y " << target.tran.y
              << " z " << target.tran.z << " (현재 z " << now.tcp.tran.z << ")" << std::endl;
    return motion.MoveLinearTo(target, p_.vel);
  }

  // 그리퍼 위치·상태를 값이 멈출 때까지 다시 읽는다. 닫은 직후 첫 조회는 갱신 전 값(목표 위치 0%)이 나올 수 있다
  // (2026-11-26: 블루베리를 잡고 있는데 0% → 실제 75% 로 읽혀 놓친 것으로 잘못 판단). 100 ms 간격으로 같은 값이
  // 두 번 이어 나오면 그 값을 쓰고, 1.5 초 안에 멈추지 않으면 마지막 값을 쓴다.
  bool ReadSettled(fr5::GripperController& gripper, int& position, int& state) {
    int last_pos = -1, last_state = -1;
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(1500);
    std::this_thread::sleep_for(std::chrono::milliseconds(200));
    while (true) {
      if (!gripper.ReadStatus(position, state)) return false;
      if ((position == last_pos && state == last_state) || std::chrono::steady_clock::now() >= deadline) return true;
      last_pos = position;
      last_state = state;
      std::this_thread::sleep_for(std::chrono::milliseconds(100));
    }
  }

  bool Approach(fr5::MotionController& motion, fr5::GripperController& gripper) {
    fr5::TaughtPose now;
    if (!motion.ReadCurrent(now)) return false;
    double travel_z = 0;
    bool found = false;
    for (double z : {250.0, 150.0, 100.0}) {
      if (z < p_.hover_z()) continue;
      if (motion.HasIkSolution(Pose(p_.x, p_.y, z))) {
        travel_z = z;
        found = true;
        break;
      }
    }
    if (!found || !motion.HasIkSolution(Pose(p_.x, p_.y, p_.hover_z())) ||
        !motion.HasIkSolution(Pose(p_.x, p_.y, p_.grasp_z))) {
      std::cerr << "[오류] 목표 위에 수직 자세로 닿지 않습니다 (역운동학 해 없음). 움직이지 않았습니다.\n";
      return false;
    }
    std::cout << "이동 높이 z " << travel_z << ", hover z " << p_.hover_z() << ", 잡는 z " << p_.grasp_z << "\n";
    if (!gripper.EnsureActive() || !gripper.MoveAndWait(p_.open_pct)) return false;

    if (now.tcp.tran.z < travel_z - 5.0) {  // 낮은 자리에서 시작하면 먼저 수직으로 올라간다 (자세 유지)
      DescPose up = now.tcp;
      up.tran.z = travel_z;
      if (!MoveTo(motion, up, "수직으로 올라가기")) return false;
    }
    if (!MoveTo(motion, Pose(p_.x, p_.y, travel_z), "재료 위로")) return false;
    if (travel_z > p_.hover_z() + 1.0 && !MoveTo(motion, Pose(p_.x, p_.y, p_.hover_z()), "hover 높이로 내려가기")) return false;
    std::cout << "재료 위 hover 높이에 도착했습니다.\n";
    return true;
  }

  bool Grasp(fr5::MotionController& motion, fr5::GripperController& gripper) {
    fr5::TaughtPose now;
    if (!motion.ReadCurrent(now)) return false;
    const bool near_xy = std::hypot(now.tcp.tran.x - p_.x, now.tcp.tran.y - p_.y) < 3.0;
    const bool near_z = std::fabs(now.tcp.tran.z - p_.hover_z()) < 5.0;
    const bool vertical = std::fabs(std::fabs(now.tcp.rpy.rx) - 180.0) < 2.0 && std::fabs(now.tcp.rpy.ry) < 2.0;
    if (!near_xy || !near_z || !vertical) {
      std::cerr << "[오류] 재료 위 hover 자리에 있지 않습니다 (현재 x " << now.tcp.tran.x << " y " << now.tcp.tran.y << " z "
                << now.tcp.tran.z << " rx " << now.tcp.rpy.rx << " ry " << now.tcp.rpy.ry
                << "). 먼저 approach 로 가세요. 내려가지 않았습니다.\n";
      return false;
    }
    if (!gripper.EnsureActive()) return false;
    DescPose down = now.tcp;
    down.tran.z = p_.grasp_z;
    if (!MoveTo(motion, down, "잡는 높이로 내려가기")) return false;

    std::cout << "그리퍼를 닫습니다.\n";
    gripper.MoveAndWait(0);  // 물체를 잡으면 상태 2 로 끝난다. 반환값 대신 상태를 직접 읽는다.
    int position = -1, state = -1;
    if (!ReadSettled(gripper, position, state)) return false;
    bool grasped = (state == 2);
    std::cout << "그리퍼 위치 " << position << "%, 동작 상태 " << state << " -> " << (grasped ? "물체 잡음" : "물체를 못 잡음") << "\n";

    DescPose up = down;
    up.tran.z = p_.hover_z();
    if (grasped) {
      DescPose lift = down;  // 잡은 채 조금(15 mm) 들어 본다. 미끄러지면 그리퍼 상태가 바뀌거나 더 닫힌다.
      lift.tran.z = down.tran.z + 15.0;
      if (!MoveTo(motion, lift, "15 mm 들어 보기")) return false;
      std::this_thread::sleep_for(std::chrono::milliseconds(300));
      int pos2 = -1, state2 = -1;
      if (!ReadSettled(gripper, pos2, state2)) return false;
      std::cout << "들어 올린 뒤 그리퍼 위치 " << pos2 << "%, 동작 상태 " << state2 << "\n";
      grasped = (state2 == 2 && std::abs(pos2 - position) <= 5);
      if (!grasped) std::cerr << "[실패] 들어 올리자 그리퍼 상태가 바뀌었습니다 (잡았다가 놓친 것으로 판단).\n";
    }
    if (!grasped) {
      // 끝까지(100%) 연다. --open 값은 재료보다 좁을 수 있어 그만큼만 열면 놓지 않는다
      // (2026-11-26: 블루베리를 잡은 위치가 75% 라 70% 명령으로는 열리지 않음).
      std::cerr << "[실패] 물체를 잡지 못했습니다. 그리퍼를 끝까지 열고 올라갑니다.\n";
      gripper.MoveAndWait(100);
    }
    if (!MoveTo(motion, up, "hover 높이로 올라오기")) return false;
    if (grasped) {
      int pos3 = -1, state3 = -1;
      if (!ReadSettled(gripper, pos3, state3)) return false;
      std::cout << "hover 도착 후 그리퍼 위치 " << pos3 << "%, 동작 상태 " << state3 << "\n";
      grasped = (state3 == 2 && std::abs(pos3 - position) <= 5);
      if (!grasped) std::cerr << "[실패] 올라오는 동안 놓쳤습니다.\n";
    }
    if (grasped) std::cout << "집기 성공: 재료를 잡고 hover 높이에 있습니다.\n";
    return grasped;
  }

  const fr5::CommandLine& cli_;
  Params p_;
};

}  // namespace

FR5_TOOL_MAIN(tray_pick_tool) {
  fr5::CommandLine cli;
  cli.AddValue("ip", "로봇 컨트롤러 IP", "FR5_IP", "")
      .AddValue("pose-file", "자세 CSV (scan_workbox 의 rz 를 읽는다)", "FR5_POSE_FILE", "taught_poses.csv")
      .AddValue("vel", "이동 속도 [%]", "FR5_MOTION_VEL", "20")
      .AddValue("vel-max", "허용하는 최대 속도 [%] (안전 한도)", "FR5_MOTION_VEL_MAX", "30")
      .AddValue("x", "재료 중심 x [mm]", "", "")
      .AddValue("y", "재료 중심 y [mm]", "", "")
      .AddValue("yaw", "그리퍼 rz [deg] (비우면 scan_workbox 의 rz)", "FR5_TRAY_YAW", "")
      .AddValue("tray-x-min", "작업박스 범위 x 최소 [mm]", "FR5_TRAY_X_MIN", "")
      .AddValue("tray-x-max", "작업박스 범위 x 최대 [mm]", "FR5_TRAY_X_MAX", "")
      .AddValue("tray-y-min", "작업박스 범위 y 최소 [mm]", "FR5_TRAY_Y_MIN", "")
      .AddValue("tray-y-max", "작업박스 범위 y 최대 [mm]", "FR5_TRAY_Y_MAX", "")
      .AddValue("floor-z", "작업박스 바닥 z [mm] (손가락 끝을 바닥에 대 보고 잰 값)", "FR5_TRAY_FLOOR_Z", "-72")
      .AddValue("grasp-clear", "잡는 높이 = 바닥 + 이 값 [mm] (--grasp-z 가 없을 때)", "", "6")
      .AddValue("grasp-z", "잡는 높이 z [mm] (주면 --grasp-clear 대신 쓴다)", "", "")
      .AddValue("hover-clear", "hover 높이 = 바닥 + 이 값 [mm]", "", "90")
      .AddValue("open", "집기 전 그리퍼 열림 [%]", "FR5_PICK_OPEN", "70")
      .AddValue("index", "그리퍼 번호 (이 장비는 1)", "FR5_GRIPPER_INDEX", "1")
      .AddValue("gripper-vel", "그리퍼 속도 [%]", "FR5_GRIPPER_VEL", "30")
      .AddValue("force", "그리퍼 힘 [%]", "FR5_GRIPPER_FORCE", "30")
      .AddFlag("confirm-motion", "이동을 실제로 실행한다")
      .AddFlag("auto-mode", "이동 전에 오류를 지우고 자동 모드로 바꾼다")
      .AddFlag("help", "도움말");
  if (!cli.Parse(argc, argv)) {
    std::cerr << "[오류] " << cli.error() << "\n";
    return 2;
  }
  if (cli.Flag("help") || cli.command().empty()) {
    std::cerr << "사용법: tray_pick_tool approach|grasp|pick --x=<mm> --y=<mm> [--grasp-z=<mm>] --confirm-motion\n"
              << cli.Help();
    return cli.Flag("help") ? 0 : 2;
  }
  try {
    return TrayPickTool(cli).Run();
  } catch (const std::exception& e) {
    std::cerr << "[오류] " << e.what() << "\n";
    return 2;
  }
}
