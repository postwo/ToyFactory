// 집기 도구: 카메라가 구한 과일 위치(x, y)로 가서 과일을 집는다 (로봇이 움직인다!).
//
// 하위 명령 (모두 --x=<mm> --y=<mm> 필요, 작업 좌표계 0 기준 과일 중심, --confirm-motion 필요):
//   approach   과일 위 약 4 cm(바닥 + hover 높이)까지 가서 멈춘다. 그리퍼는 수직, 열린 상태.
//   grasp      approach 로 멈춰 있는 그 자리에서 내려가 그리퍼를 닫고, 잡았는지 확인한 뒤 hover 높이로 올라온다.
//   pick       approach + grasp 를 이어서 한다.
//   carry      과일을 잡은 채(그리퍼 상태 2) 꼬치 위 자세(저장된 skewer_above)까지 운반해 멈춘다.
//              --x, --y 는 필요 없다. 수직으로 올라간 뒤 수평으로 이동한다. 과일을 놓지 않는다.
//   place      잡은 과일을 지금 x, y 자리에 내려놓는다. 지금 자리 바로 아래 바닥 2 mm 위까지 수직으로 내려가
//              그리퍼를 천천히(속도 10%) 열고, 연 채로 hover 높이까지 올라온다. 높은 곳에서 놓아 쓰러지는 것을 막는다.
//              --x, --y 는 선택이다. 주면 지금 자리와 3 mm 안으로 같아야 한다 (엉뚱한 자리에 놓지 않게 확인).
//
// 이동 순서(approach): 이동 높이(travel z)를 닿는 한 가장 높은 값(250, 150, 100 mm)으로 정하고,
//   (필요하면 수직으로 올라간 뒤) 과일 위 travel z 로 이동 → 수직으로 hover 높이까지 내려간다.
//   높은 곳에서는 틀 먼 쪽(x -840 mm 근처)이 안 닿아서 낮은 이동 높이를 고른다.
// 잡았는지 판단: 닫은 직후 상태가 2(물체 잡음)이고, 15 mm 들어 올린 뒤와 hover 도착 후에도 상태 2에 위치가 5% 안으로 같아야 성공.
//   아니면 그리퍼를 열고 hover 높이로 올라온 뒤 실패로 끝낸다 (잡았다가 미끄러져 놓친 경우를 거른다).
//
// 안전 장치:
//   - 꼬치(저장된 자세 skewer) 근처(수평 80 mm 안)는 낮은 높이로 지나가지 않는다.
//   - 목표 x, y 가 작업 범위 안이어야 하고, 잡는 높이는 바닥 아래로 내려가지 않는다.
//   - 속도는 --vel (기본 20%), --vel-max 이하만 허용한다. 실패하면 거기서 멈춘다.
//   - grasp 는 현재 위치가 과일 위 hover 자리(x, y 3 mm, z 5 mm 이내, 수직)일 때만 내려간다.
//
// 실행 예: ./build/pick_tool approach --x=-675.3 --y=-59.6 --confirm-motion
//          ./build/pick_tool grasp    --x=-675.3 --y=-59.6 --confirm-motion
#include <algorithm>
#include <chrono>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <thread>
#include <vector>

#include "command_line.hpp"
#include "gripper_controller.hpp"
#include "motion_controller.hpp"
#include "pose_store.hpp"
#include "robot_session.hpp"

namespace {

constexpr double kVerticalRx = -179.9;  // 수직(손가락이 아래)
constexpr double kXRange[2] = {-950.0, -450.0};
constexpr double kYRange[2] = {-250.0, 450.0};
constexpr double kSkewerClearMm = 80.0;  // 꼬치 수평 거리가 이보다 가까우면 낮게 지나가지 않는다
constexpr double kSkewerLowAbove = 60.0;   // 꼬치 끝 위 이 높이보다 낮으면 '낮게'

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
  double x = 0, y = 0, yaw = 77, floor_z = -60, grasp_clear = 6, hover_clear = 90;
  int vel = 20, open_pct = 70;
  double hover_z() const { return floor_z + hover_clear; }
  double grasp_z() const { return floor_z + grasp_clear; }
};

class PickTool {
 public:
  explicit PickTool(const fr5::CommandLine& cli) : cli_(cli) {}

  int Run() {
    const std::string& cmd = cli_.command();
    if (cmd == "carry") return RunCarry();
    if (cmd == "place") return RunPlace();
    if (cmd != "approach" && cmd != "grasp" && cmd != "pick") {
      std::cerr << "[오류] 알 수 없는 명령: " << cmd << "\n";
      return 2;
    }
    if (!ReadParams()) return 2;
    if (!cli_.Flag("confirm-motion")) {
      std::cerr << "[안내] " << cmd << " 은 로봇을 움직입니다. 주변을 확인하고 --confirm-motion 을 붙이세요.\n"
                << "      목표: x " << p_.x << " y " << p_.y << " (hover z " << p_.hover_z() << ", 잡는 z " << p_.grasp_z()
                << ")\n";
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
  // 잡은 과일을 skewer_above 까지 운반한다.
  int RunCarry() {
    const int vel = cli_.GetInt("vel"), vel_max = cli_.GetInt("vel-max");
    if (vel < 1 || vel > vel_max) {
      std::cerr << "[오류] --vel 은 1~" << vel_max << " 범위만 허용합니다.\n";
      return 2;
    }
    fr5::PoseStore store(cli_.GetString("pose-file"));
    store.Load();
    const fr5::TaughtPose* above = store.Find("skewer_above");
    if (!above) {
      std::cerr << "[오류] 저장된 자세 skewer_above 가 없습니다.\n";
      return 1;
    }
    if (!cli_.Flag("confirm-motion")) {
      std::cerr << "[안내] carry 는 로봇을 움직입니다. 주변을 확인하고 --confirm-motion 을 붙이세요.\n"
                << "      목표: skewer_above x " << above->tcp.tran.x << " y " << above->tcp.tran.y << " z "
                << above->tcp.tran.z << "\n";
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
    int rc = 1;
    do {
      int position = -1, state = -1;
      if (!gripper.ReadStatus(position, state)) break;
      if (state != 2 || position < 20 || position > 95) {
        std::cerr << "[오류] 과일을 잡고 있지 않습니다 (그리퍼 위치 " << position << "%, 동작 상태 " << state
                  << "). 움직이지 않았습니다.\n";
        break;
      }
      std::cout << "과일을 잡고 있습니다 (그리퍼 위치 " << position << "%).\n";
      fr5::TaughtPose now;
      if (!motion.ReadCurrent(now)) break;
      if (cli_.Flag("auto-mode") && !motion.SwitchToAutoMode()) break;
      if (now.tcp.tran.z < above->tcp.tran.z - 5.0) {
        DescPose up = now.tcp;
        up.tran.z = above->tcp.tran.z;
        std::cout << "[이동] 수직으로 올라가기: z " << up.tran.z << std::endl;
        if (!motion.MoveLinearTo(up, vel)) break;
      }
      std::cout << "[이동] 꼬치 위로: x " << above->tcp.tran.x << " y " << above->tcp.tran.y << " z " << above->tcp.tran.z
                << std::endl;
      if (!motion.MoveLinearTo(above->tcp, vel)) break;
      int p2 = -1, s2 = -1;
      if (!gripper.ReadStatus(p2, s2)) break;
      std::cout << "꼬치 위에 도착했습니다. 그리퍼 위치 " << p2 << "%, 동작 상태 " << s2 << "\n";
      if (s2 != 2) {
        std::cerr << "[경고] 운반 중 과일을 놓친 것 같습니다.\n";
        break;
      }
      rc = 0;
    } while (false);
    session.Exit(rc);
  }

  // 잡은 과일을 지금 자리 바로 아래 바닥에 내려놓는다.
  int RunPlace() {
    Params p;
    p.floor_z = ToDouble(cli_, "floor-z");
    p.hover_clear = ToDouble(cli_, "hover-clear");
    p.vel = cli_.GetInt("vel");
    const double place_clear = ToDouble(cli_, "place-clear");
    const int release_vel = cli_.GetInt("release-vel");
    const int release_open = cli_.GetInt("release-open");
    const int vel_max = cli_.GetInt("vel-max");
    if (p.vel < 1 || p.vel > vel_max) {
      std::cerr << "[오류] --vel 은 1~" << vel_max << " 범위만 허용합니다.\n";
      return 2;
    }
    if (place_clear < 2 || place_clear > 30) {
      std::cerr << "[오류] --place-clear 는 2~30 mm 입니다 (바닥에 닿지 않게 2 mm 이상).\n";
      return 2;
    }
    if (release_vel < 1 || release_vel > 30 || release_open < 70 || release_open > 100) {
      std::cerr << "[오류] --release-vel 은 1~30, --release-open 은 70~100 입니다.\n";
      return 2;
    }
    const double release_z = p.floor_z + place_clear;
    const double hover_z = p.hover_z();
    if (hover_z < release_z + 20.0) {
      std::cerr << "[오류] --hover-clear 는 --place-clear 보다 20 mm 넘게 커야 합니다.\n";
      return 2;
    }
    if (!cli_.Flag("confirm-motion")) {
      std::cerr << "[안내] place 는 로봇을 움직입니다. 주변을 확인하고 --confirm-motion 을 붙이세요.\n"
                << "      지금 자리에서 z " << release_z << " 까지 내려가 속도 " << release_vel << "% 로 " << release_open
                << "% 까지 열고, z " << hover_z << " 까지 올라옵니다.\n";
      return 2;
    }
    fr5::RobotSession session(cli_.GetString("ip"));
    if (!session.Connect()) return 1;
    fr5::MotionController motion(session.robot());
    fr5::GripperOptions go;
    go.index = cli_.GetInt("index");
    go.vel_percent = release_vel;  // 놓을 때는 느리게 연다
    go.force_percent = cli_.GetInt("force");
    fr5::GripperController gripper(session.robot(), go);
    int rc = 1;
    do {
      int position = -1, state = -1;
      if (!gripper.ReadStatus(position, state)) break;
      if (state != 2 || position < 20 || position > 95) {
        std::cerr << "[오류] 과일을 잡고 있지 않습니다 (그리퍼 위치 " << position << "%, 동작 상태 " << state
                  << "). 움직이지 않았습니다.\n";
        break;
      }
      fr5::TaughtPose now;
      if (!motion.ReadCurrent(now)) break;
      const bool vertical = std::fabs(std::fabs(now.tcp.rpy.rx) - 180.0) < 2.0 && std::fabs(now.tcp.rpy.ry) < 2.0;
      if (!vertical) {
        std::cerr << "[오류] 그리퍼가 수직이 아닙니다 (rx " << now.tcp.rpy.rx << " ry " << now.tcp.rpy.ry
                  << "). 움직이지 않았습니다.\n";
        break;
      }
      if (!cli_.GetString("x").empty() || !cli_.GetString("y").empty()) {
        const double tx = ToDouble(cli_, "x"), ty = ToDouble(cli_, "y");
        if (std::hypot(now.tcp.tran.x - tx, now.tcp.tran.y - ty) > 3.0) {
          std::cerr << "[오류] 지금 자리(x " << now.tcp.tran.x << " y " << now.tcp.tran.y << ")가 --x, --y 와 3 mm 넘게 다릅니다. "
                    << "움직이지 않았습니다.\n";
          break;
        }
      }
      fr5::PoseStore store(cli_.GetString("pose-file"));
      store.Load();
      if (const fr5::TaughtPose* sk = store.Find("skewer")) {
        if (std::hypot(now.tcp.tran.x - sk->tcp.tran.x, now.tcp.tran.y - sk->tcp.tran.y) < kSkewerClearMm) {
          std::cerr << "[오류] 꼬치에서 수평 " << kSkewerClearMm << " mm 안입니다. 여기에는 내려놓지 않습니다.\n";
          break;
        }
      }
      if (now.tcp.tran.z < release_z - 1.0) {
        std::cerr << "[오류] 지금 z " << now.tcp.tran.z << " 가 놓는 높이 " << release_z << " 보다 낮습니다. 움직이지 않았습니다.\n";
        break;
      }
      if (cli_.Flag("auto-mode") && !motion.SwitchToAutoMode()) break;
      std::cout << std::fixed << std::setprecision(1) << "[이동] 내려놓을 높이로: z " << release_z << " (현재 z " << now.tcp.tran.z
                << ")" << std::endl;
      DescPose down = now.tcp;
      down.tran.z = release_z;
      if (now.tcp.tran.z > release_z + 0.5 && !motion.MoveLinearTo(down, p.vel)) break;

      std::cout << "그리퍼를 속도 " << release_vel << "% 로 엽니다.\n";
      gripper.MoveAndWait(release_open);
      int open_pos = -1, open_state = -1;
      if (!gripper.ReadStatus(open_pos, open_state)) break;
      std::cout << "연 뒤 그리퍼 위치 " << open_pos << "%, 동작 상태 " << open_state << "\n";
      if (open_pos < release_open - 5) {
        std::cerr << "[실패] 그리퍼가 충분히 열리지 않았습니다. 과일을 끌고 올라가지 않도록 여기서 멈춥니다.\n";
        break;
      }
      DescPose up = down;
      up.tran.z = hover_z;
      std::cout << "[이동] 연 채로 올라오기: z " << up.tran.z << std::endl;
      if (!motion.MoveLinearTo(up, p.vel)) break;
      std::cout << "내려놓기 성공: x " << now.tcp.tran.x << " y " << now.tcp.tran.y << " 에 놓고 hover 높이로 올라왔습니다.\n";
      rc = 0;
    } while (false);
    session.Exit(rc);
  }

  bool ReadParams() {
    p_.x = ToDouble(cli_, "x");
    p_.y = ToDouble(cli_, "y");
    p_.yaw = ToDouble(cli_, "yaw");
    p_.floor_z = ToDouble(cli_, "floor-z");
    p_.grasp_clear = ToDouble(cli_, "grasp-clear");
    p_.hover_clear = ToDouble(cli_, "hover-clear");
    p_.vel = cli_.GetInt("vel");
    p_.open_pct = cli_.GetInt("open");
    const int vel_max = cli_.GetInt("vel-max");
    if (p_.vel < 1 || p_.vel > vel_max) {
      std::cerr << "[오류] --vel 은 1~" << vel_max << " 범위만 허용합니다.\n";
      return false;
    }
    if (p_.x < kXRange[0] || p_.x > kXRange[1] || p_.y < kYRange[0] || p_.y > kYRange[1]) {
      std::cerr << "[오류] 목표 x, y 가 작업 범위 밖입니다 (x " << kXRange[0] << "~" << kXRange[1] << ", y " << kYRange[0]
                << "~" << kYRange[1] << ").\n";
      return false;
    }
    if (p_.grasp_clear < 2 || p_.hover_clear <= p_.grasp_clear + 20) {
      std::cerr << "[오류] --grasp-clear 는 2 mm 이상, --hover-clear 는 그보다 20 mm 넘게 커야 합니다.\n";
      return false;
    }
    if (p_.open_pct < 20 || p_.open_pct > 100) {
      std::cerr << "[오류] --open 은 20~100 입니다.\n";
      return false;
    }
    // 꼬치 위치는 저장된 자세에서 읽는다 (없으면 꼬치 검사를 건너뛴다).
    fr5::PoseStore store(cli_.GetString("pose-file"));
    store.Load();
    if (const fr5::TaughtPose* sk = store.Find("skewer")) {
      has_skewer_ = true;
      skewer_ = sk->tcp.tran;
      if (std::hypot(p_.x - skewer_.x, p_.y - skewer_.y) < kSkewerClearMm) {
        std::cerr << "[오류] 목표가 꼬치에서 수평 " << kSkewerClearMm << " mm 안입니다. 움직이지 않았습니다.\n";
        return false;
      }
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

  // 현재 → 목표 직선이 꼬치 근처를 낮게 지나가면 true.
  bool PassesSkewerLow(const DescPose& from, const DescPose& to) const {
    if (!has_skewer_) return false;
    for (int i = 0; i <= 50; ++i) {
      const double t = i / 50.0;
      const double x = from.tran.x + (to.tran.x - from.tran.x) * t;
      const double y = from.tran.y + (to.tran.y - from.tran.y) * t;
      const double z = from.tran.z + (to.tran.z - from.tran.z) * t;
      if (z < skewer_.z + kSkewerLowAbove && std::hypot(x - skewer_.x, y - skewer_.y) < kSkewerClearMm) return true;
    }
    return false;
  }

  bool MoveTo(fr5::MotionController& motion, const DescPose& target, const char* what) {
    fr5::TaughtPose now;
    if (!motion.ReadCurrent(now)) return false;
    if (PassesSkewerLow(now.tcp, target)) {
      std::cerr << "[오류] " << what << ": 이동 경로가 꼬치 근처를 낮게 지나갑니다. 움직이지 않았습니다.\n";
      return false;
    }
    std::cout << std::fixed << std::setprecision(1) << "[이동] " << what << ": x " << target.tran.x << " y " << target.tran.y
              << " z " << target.tran.z << " (현재 z " << now.tcp.tran.z << ")" << std::endl;
    return motion.MoveLinearTo(target, p_.vel);
  }

  bool Approach(fr5::MotionController& motion, fr5::GripperController& gripper) {
    fr5::TaughtPose now;
    if (!motion.ReadCurrent(now)) return false;
    // 이동 높이: 닿는 가장 높은 값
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
    if (!found || !motion.HasIkSolution(Pose(p_.x, p_.y, p_.hover_z()))) {
      std::cerr << "[오류] 목표 위에 수직 자세로 닿지 않습니다 (역운동학 해 없음). 움직이지 않았습니다.\n";
      return false;
    }
    std::cout << "이동 높이 z " << travel_z << ", hover z " << p_.hover_z() << ", 잡는 z " << p_.grasp_z() << "\n";
    if (!gripper.EnsureActive() || !gripper.MoveAndWait(p_.open_pct)) return false;

    if (now.tcp.tran.z < travel_z - 5.0) {  // 낮은 자리에서 시작하면 먼저 수직으로 올라간다 (자세 유지)
      DescPose up = now.tcp;
      up.tran.z = travel_z;
      if (!MoveTo(motion, up, "수직으로 올라가기")) return false;
    }
    if (!MoveTo(motion, Pose(p_.x, p_.y, travel_z), "과일 위로")) return false;
    if (travel_z > p_.hover_z() + 1.0 && !MoveTo(motion, Pose(p_.x, p_.y, p_.hover_z()), "hover 높이로 내려가기")) return false;
    std::cout << "과일 위 hover 높이에 도착했습니다.\n";
    return true;
  }

  bool Grasp(fr5::MotionController& motion, fr5::GripperController& gripper) {
    fr5::TaughtPose now;
    if (!motion.ReadCurrent(now)) return false;
    const bool near_xy = std::hypot(now.tcp.tran.x - p_.x, now.tcp.tran.y - p_.y) < 3.0;
    const bool near_z = std::fabs(now.tcp.tran.z - p_.hover_z()) < 5.0;
    const bool vertical = std::fabs(std::fabs(now.tcp.rpy.rx) - 180.0) < 2.0 && std::fabs(now.tcp.rpy.ry) < 2.0;
    if (!near_xy || !near_z || !vertical) {
      std::cerr << "[오류] 과일 위 hover 자리에 있지 않습니다 (현재 x " << now.tcp.tran.x << " y " << now.tcp.tran.y << " z "
                << now.tcp.tran.z << " rx " << now.tcp.rpy.rx << " ry " << now.tcp.rpy.ry
                << "). 먼저 approach 로 가세요. 내려가지 않았습니다.\n";
      return false;
    }
    if (!gripper.EnsureActive()) return false;
    if (p_.grasp_z() < p_.floor_z - 8.0) {  // 바닥 아래로 내려가지 않는다 (grasp-clear 가 작을 때 대비)
      std::cerr << "[오류] 잡는 높이가 바닥보다 낮습니다.\n";
      return false;
    }
    DescPose down = now.tcp;
    down.tran.z = p_.grasp_z();
    if (!MoveTo(motion, down, "잡는 높이로 내려가기")) return false;

    std::cout << "그리퍼를 닫습니다.\n";
    gripper.MoveAndWait(0);  // 물체를 잡으면 상태 2 로 끝난다. 반환값 대신 상태를 직접 읽는다.
    int position = -1, state = -1;
    if (!gripper.ReadStatus(position, state)) return false;
    bool grasped = (state == 2);
    std::cout << "그리퍼 위치 " << position << "%, 동작 상태 " << state << " -> " << (grasped ? "물체 잡음" : "물체를 못 잡음") << "\n";

    DescPose up = down;
    up.tran.z = p_.hover_z();
    if (grasped) {
      // 잡은 채 조금(15 mm) 들어 본다. 미끄러지면 그리퍼 상태가 바뀌거나 더 닫힌다.
      DescPose lift = down;
      lift.tran.z = down.tran.z + 15.0;
      if (!MoveTo(motion, lift, "15 mm 들어 보기")) return false;
      std::this_thread::sleep_for(std::chrono::milliseconds(500));
      int pos2 = -1, state2 = -1;
      if (!gripper.ReadStatus(pos2, state2)) return false;
      std::cout << "들어 올린 뒤 그리퍼 위치 " << pos2 << "%, 동작 상태 " << state2 << "\n";
      grasped = (state2 == 2 && std::abs(pos2 - position) <= 5);
      if (!grasped) std::cerr << "[실패] 들어 올리자 그리퍼 상태가 바뀌었습니다 (잡았다가 놓친 것으로 판단).\n";
    }
    if (!grasped) {
      std::cerr << "[실패] 물체를 잡지 못했습니다. 그리퍼를 열고 올라갑니다.\n";
      gripper.MoveAndWait(p_.open_pct);
    }
    if (!MoveTo(motion, up, "hover 높이로 올라오기")) return false;
    if (grasped) {
      int pos3 = -1, state3 = -1;
      if (!gripper.ReadStatus(pos3, state3)) return false;
      std::cout << "hover 도착 후 그리퍼 위치 " << pos3 << "%, 동작 상태 " << state3 << "\n";
      grasped = (state3 == 2 && std::abs(pos3 - position) <= 5);
      if (!grasped) std::cerr << "[실패] 올라오는 동안 놓쳤습니다.\n";
    }
    if (grasped) std::cout << "집기 성공: 과일을 잡고 hover 높이에 있습니다.\n";
    return grasped;
  }

  const fr5::CommandLine& cli_;
  Params p_;
  bool has_skewer_ = false;
  DescTran skewer_{0, 0, 0};
};

}  // namespace

int main(int argc, char** argv) {
  fr5::CommandLine cli;
  cli.AddValue("ip", "로봇 컨트롤러 IP", "FR5_IP", "")
      .AddValue("pose-file", "자세를 저장하는 CSV 파일 (꼬치 위치를 읽는다)", "FR5_POSE_FILE", "taught_poses.csv")
      .AddValue("vel", "이동 속도 [%]", "FR5_MOTION_VEL", "20")
      .AddValue("vel-max", "허용하는 최대 속도 [%] (안전 한도)", "FR5_MOTION_VEL_MAX", "30")
      .AddValue("x", "과일 중심 x [mm]", "", "")
      .AddValue("y", "과일 중심 y [mm]", "", "")
      .AddValue("yaw", "그리퍼 rz [deg]", "", "77")
      .AddValue("floor-z", "바닥 z [mm]", "FR5_FLOOR_Z", "-60")
      .AddValue("grasp-clear", "잡는 높이 = 바닥 + 이 값 [mm]", "", "6")
      .AddValue("hover-clear", "hover 높이 = 바닥 + 이 값 [mm]", "", "90")
      .AddValue("open", "집기 전 그리퍼 열림 [%]", "FR5_PICK_OPEN", "70")
      .AddValue("place-clear", "place: 놓는 높이 = 바닥 + 이 값 [mm] (2 이상)", "FR5_PLACE_CLEAR", "2")
      .AddValue("release-vel", "place: 그리퍼를 여는 속도 [%] (느리게)", "FR5_RELEASE_VEL", "10")
      .AddValue("release-open", "place: 놓을 때 그리퍼 열림 [%]", "FR5_RELEASE_OPEN", "100")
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
    std::cerr << "사용법: pick_tool approach|grasp|pick --x=<mm> --y=<mm> --confirm-motion | carry|place --confirm-motion\n"
              << cli.Help();
    return cli.Flag("help") ? 0 : 2;
  }
  try {
    return PickTool(cli).Run();
  } catch (const std::exception& e) {
    std::cerr << "[오류] " << e.what() << "\n";
    return 2;
  }
}
