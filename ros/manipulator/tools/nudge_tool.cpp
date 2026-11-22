// 미세 이동 도구: TCP 를 지금 자리에서 조금만 옮긴다 (로봇이 움직인다!).
//
// 스캔 자세를 카메라 화면을 보며 맞출 때 쓴다. 안전을 위해 한 번에 옮기는 양과 움직일 수 있는
// 범위를 제한한다. 이동 방향은 작업 좌표계(기본 0, 로봇 베이스 기준) 축이다.
//
// 하위 명령:
//   move --dx=<mm> --dy=<mm> --dz=<mm> --drx=<deg> --dry=<deg> --drz=<deg> --confirm-motion
//
// 음수는 `--dx=-10` 처럼 등호로 붙여 쓴다. 안 준 축은 0이다.
//
//   to --ax=<mm> --ay=<mm> --az=<mm> [--arx=<deg> --ary=<deg> --arz=<deg>] --confirm-motion
//       TCP 를 작업 좌표계의 절대 위치로 직선 이동한다. 안 준 값은 지금 값을 유지한다.
//       카메라로 구한 과일 위치 위로 손가락을 보내 볼 때 쓴다. 바닥에 닿지 않도록 --min-z 아래로는 가지 않는다.
//
// 안전 장치:
//   - 한 번에 --max-step mm, --max-rot deg 이하만 움직인다.
//   - 기준 자세(--anchor, 기본 scan_bottom)의 TCP 위치에서 x/y/z 가 --box-x/-y/-z 안일 때만 움직인다.
//   - 속도는 --vel (기본 10%), --vel-max 이하만 허용한다.
//   - --confirm-motion 이 없으면 계획만 출력하고 움직이지 않는다.
//
// 실행 예: ./build/nudge_tool move --dx=-10 --dy=5 --confirm-motion
#include <cmath>
#include <iomanip>
#include <iostream>

#include "command_line.hpp"
#include "motion_controller.hpp"
#include "pose_store.hpp"
#include "robot_session.hpp"

namespace {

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

double WrapDeg(double a) {
  while (a > 180.0) a -= 360.0;
  while (a <= -180.0) a += 360.0;
  return a;
}

class NudgeTool {
 public:
  explicit NudgeTool(const fr5::CommandLine& cli) : cli_(cli) {}

  int Run() {
    if (cli_.command() == "to") return RunTo();
    if (cli_.command() != "move") {
      std::cerr << "[오류] 알 수 없는 명령: " << cli_.command() << "\n";
      return 2;
    }
    const double d[6] = {ToDouble(cli_, "dx"),  ToDouble(cli_, "dy"),  ToDouble(cli_, "dz"),
                         ToDouble(cli_, "drx"), ToDouble(cli_, "dry"), ToDouble(cli_, "drz")};
    if (!CheckStep(d)) return 2;
    const int vel = cli_.GetInt("vel"), vel_max = cli_.GetInt("vel-max");
    if (vel < 1 || vel > vel_max) {
      std::cerr << "[오류] --vel 은 1~" << vel_max << " 범위만 허용합니다.\n";
      return 2;
    }
    fr5::PoseStore store(cli_.GetString("pose-file"));
    store.Load();
    const fr5::TaughtPose* anchor = store.Find(cli_.GetString("anchor"));
    if (!anchor) {
      std::cerr << "[오류] 기준 자세가 없습니다: " << cli_.GetString("anchor") << "\n";
      return 1;
    }
    const double box[3] = {ToDouble(cli_, "box-x"), ToDouble(cli_, "box-y"), ToDouble(cli_, "box-z")};

    fr5::RobotSession session(cli_.GetString("ip"));
    if (!session.Connect()) return 1;
    fr5::MotionController motion(session.robot());
    session.Exit(Move(motion, d, *anchor, box, vel));
  }

 private:
  // 절대 위치로 이동한다. 안 준 값은 지금 값을 유지한다.
  int RunTo() {
    const int vel = cli_.GetInt("vel"), vel_max = cli_.GetInt("vel-max");
    if (vel < 1 || vel > vel_max) {
      std::cerr << "[오류] --vel 은 1~" << vel_max << " 범위만 허용합니다.\n";
      return 2;
    }
    fr5::RobotSession session(cli_.GetString("ip"));
    if (!session.Connect()) return 1;
    fr5::MotionController motion(session.robot());
    session.Exit(MoveToAbsolute(motion, vel));
  }

  int MoveToAbsolute(fr5::MotionController& motion, int vel) {
    fr5::TaughtPose now;
    if (!motion.ReadCurrent(now)) return 1;
    DescPose target = now.tcp;
    auto pick = [&](const char* name, double& field) {
      if (!cli_.GetString(name).empty()) field = ToDouble(cli_, name);
    };
    pick("ax", target.tran.x);
    pick("ay", target.tran.y);
    pick("az", target.tran.z);
    pick("arx", target.rpy.rx);
    pick("ary", target.rpy.ry);
    pick("arz", target.rpy.rz);
    const double min_z = ToDouble(cli_, "min-z");
    const double dist = std::sqrt(std::pow(target.tran.x - now.tcp.tran.x, 2) + std::pow(target.tran.y - now.tcp.tran.y, 2) +
                                  std::pow(target.tran.z - now.tcp.tran.z, 2));
    std::cout << std::fixed << std::setprecision(1) << "현재 TCP: x " << now.tcp.tran.x << " y " << now.tcp.tran.y << " z "
              << now.tcp.tran.z << " rx " << now.tcp.rpy.rx << " ry " << now.tcp.rpy.ry << " rz " << now.tcp.rpy.rz
              << "\n목표 TCP: x " << target.tran.x << " y " << target.tran.y << " z " << target.tran.z << " rx "
              << target.rpy.rx << " ry " << target.rpy.ry << " rz " << target.rpy.rz << "  (이동 거리 " << dist << " mm)\n";
    if (target.tran.z < min_z) {
      std::cerr << "[오류] 목표 z 가 --min-z(" << min_z << " mm)보다 낮습니다. 움직이지 않았습니다.\n";
      return 1;
    }
    if (dist > ToDouble(cli_, "max-travel")) {
      std::cerr << "[오류] 이동 거리가 --max-travel(" << ToDouble(cli_, "max-travel") << " mm)보다 깁니다.\n";
      return 1;
    }
    std::cout << "역운동학 해: " << (motion.HasIkSolution(target) ? "있음" : "없음 (닿지 않는 위치)") << "\n";
    if (!cli_.Flag("confirm-motion")) {
      std::cerr << "[안내] 계획만 출력했습니다. 움직이려면 --confirm-motion 을 붙이세요.\n";
      return 2;
    }
    if (cli_.Flag("auto-mode") && !motion.SwitchToAutoMode()) return 1;
    if (!motion.MoveLinearTo(target, vel)) return 1;
    fr5::TaughtPose after;
    if (motion.ReadCurrent(after)) {
      std::cout << "도착. 현재 자세:\n";
      after.Print();
    }
    return 0;
  }

  bool CheckStep(const double d[6]) const {
    const double max_step = ToDouble(cli_, "max-step"), max_rot = ToDouble(cli_, "max-rot");
    for (int i = 0; i < 3; ++i)
      if (std::fabs(d[i]) > max_step) {
        std::cerr << "[오류] 한 번에 " << max_step << " mm 이하만 움직일 수 있습니다.\n";
        return false;
      }
    for (int i = 3; i < 6; ++i)
      if (std::fabs(d[i]) > max_rot) {
        std::cerr << "[오류] 한 번에 " << max_rot << " 도 이하만 돌릴 수 있습니다.\n";
        return false;
      }
    return true;
  }

  int Move(fr5::MotionController& motion, const double d[6], const fr5::TaughtPose& anchor, const double box[3],
           int vel) {
    fr5::TaughtPose now;
    if (!motion.ReadCurrent(now)) return 1;
    DescPose target = now.tcp;
    target.tran.x += d[0];
    target.tran.y += d[1];
    target.tran.z += d[2];
    target.rpy.rx = WrapDeg(target.rpy.rx + d[3]);
    target.rpy.ry = WrapDeg(target.rpy.ry + d[4]);
    target.rpy.rz = WrapDeg(target.rpy.rz + d[5]);

    const double off[3] = {target.tran.x - anchor.tcp.tran.x, target.tran.y - anchor.tcp.tran.y,
                           target.tran.z - anchor.tcp.tran.z};
    std::cout << std::fixed << std::setprecision(1) << "현재 TCP: x " << now.tcp.tran.x << " y " << now.tcp.tran.y
              << " z " << now.tcp.tran.z << "\n목표 TCP: x " << target.tran.x << " y " << target.tran.y << " z "
              << target.tran.z << "  (기준 " << anchor.name << " 에서 " << off[0] << ", " << off[1] << ", " << off[2]
              << " mm)\n";
    for (int i = 0; i < 3; ++i)
      if (std::fabs(off[i]) > box[i]) {
        std::cerr << "[오류] 허용 범위를 벗어납니다 (기준 자세에서 축 " << "xyz"[i] << " 방향 ±" << box[i]
                  << " mm). 움직이지 않았습니다.\n";
        return 1;
      }
    if (!cli_.Flag("confirm-motion")) {
      std::cerr << "[안내] 계획만 출력했습니다. 움직이려면 --confirm-motion 을 붙이세요.\n";
      return 2;
    }
    if (cli_.Flag("auto-mode") && !motion.SwitchToAutoMode()) return 1;
    double global = 0;
    if (motion.GetGlobalSpeed(global)) std::cout << "전체 속도 배율(자동): " << global << " %\n";
    const std::string& want = cli_.GetString("global-speed");
    if (!want.empty()) {
      const int g = cli_.GetInt("global-speed"), g_max = cli_.GetInt("vel-max");
      if (g < 1 || g > g_max) {
        std::cerr << "[오류] --global-speed 는 1~" << g_max << " 범위만 허용합니다.\n";
        return 2;
      }
      if (!motion.SetGlobalSpeed(g)) return 1;
      std::cout << "전체 속도 배율을 " << g << " % 로 바꿨습니다.\n";
    }
    if (!motion.MoveLinearTo(target, vel)) return 1;
    fr5::TaughtPose after;
    if (motion.ReadCurrent(after)) {
      std::cout << "도착. 현재 자세:\n";
      after.Print();
    }
    return 0;
  }

  const fr5::CommandLine& cli_;
};

}  // namespace

int main(int argc, char** argv) {
  fr5::CommandLine cli;
  cli.AddValue("ip", "로봇 컨트롤러 IP", "FR5_IP", "")
      .AddValue("pose-file", "자세를 저장하는 CSV 파일", "FR5_POSE_FILE", "taught_poses.csv")
      .AddValue("vel", "이동 속도 [%]", "FR5_MOTION_VEL", "10")
      .AddValue("vel-max", "허용하는 최대 속도 [%] (안전 한도)", "FR5_MOTION_VEL_MAX", "30")
      .AddValue("global-speed", "컨트롤러의 자동 모드 전체 속도 배율 [%] (비우면 바꾸지 않음)", "", "")
      .AddValue("ax", "to: 목표 x [mm] (비우면 현재 값)", "", "")
      .AddValue("ay", "to: 목표 y [mm]", "", "")
      .AddValue("az", "to: 목표 z [mm]", "", "")
      .AddValue("arx", "to: 목표 rx [deg]", "", "")
      .AddValue("ary", "to: 목표 ry [deg]", "", "")
      .AddValue("arz", "to: 목표 rz [deg]", "", "")
      .AddValue("min-z", "to: 이 z 아래로는 가지 않는다 [mm] (바닥은 약 -60)", "", "0")
      .AddValue("max-travel", "to: 한 번에 움직일 수 있는 최대 거리 [mm]", "", "450")
      .AddValue("dx", "x 이동량 [mm]", "", "0")
      .AddValue("dy", "y 이동량 [mm]", "", "0")
      .AddValue("dz", "z 이동량 [mm]", "", "0")
      .AddValue("drx", "rx 회전량 [deg]", "", "0")
      .AddValue("dry", "ry 회전량 [deg]", "", "0")
      .AddValue("drz", "rz 회전량 [deg]", "", "0")
      .AddValue("max-step", "한 번에 움직일 수 있는 최대 거리 [mm]", "", "20")
      .AddValue("max-rot", "한 번에 돌릴 수 있는 최대 각도 [deg]", "", "3")
      .AddValue("anchor", "움직일 수 있는 범위의 기준 자세 이름", "FR5_NUDGE_ANCHOR", "scan_bottom")
      .AddValue("box-x", "기준 자세에서 x 허용 범위 ± [mm]", "", "60")
      .AddValue("box-y", "기준 자세에서 y 허용 범위 ± [mm]", "", "100")
      .AddValue("box-z", "기준 자세에서 z 허용 범위 ± [mm]", "", "40")
      .AddFlag("confirm-motion", "이동을 실제로 실행한다")
      .AddFlag("auto-mode", "이동 전에 오류를 지우고 자동 모드로 바꾼다")
      .AddFlag("help", "도움말");
  if (!cli.Parse(argc, argv)) {
    std::cerr << "[오류] " << cli.error() << "\n";
    return 2;
  }
  if (cli.Flag("help") || cli.command().empty()) {
    std::cerr << "사용법: nudge_tool move --dx=<mm> ... --confirm-motion | to --ax=<mm> --ay=<mm> --az=<mm> ... --confirm-motion\n"
              << cli.Help();
    return cli.Flag("help") ? 0 : 2;
  }
  try {
    return NudgeTool(cli).Run();
  } catch (const std::exception& e) {
    std::cerr << "[오류] " << e.what() << "\n";
    return 2;
  }
}
