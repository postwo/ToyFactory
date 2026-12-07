// 티칭 자세 도구: 지금 자세를 이름 붙여 저장하고, 저장한 자세로 이동한다.
//
// 사람이 티치 펜던트나 웹 화면으로 로봇을 원하는 자리에 옮겨 놓은 뒤 save 로 남긴다.
//
// 하위 명령:
//   show                      현재 관절 각도, TCP 위치, 컨트롤러 상태를 출력만 한다 (읽기 전용)
//   save <이름>                현재 자세를 파일에 저장한다 (같은 이름이 있으면 덮어쓴다)
//   list                      저장된 자세 목록을 출력한다 (로봇 연결 불필요)
//   goto <이름> --confirm-motion   저장된 자세로 관절 이동한다 (로봇이 움직인다!)
//
// 설정은 옵션 또는 환경 변수로 준다 (옵션이 우선). 자세한 목록은 --help.
// 1-3 단계 이름 예: start, card, scan_center, scan_left, skewer
//
// 실행: ./build/pose_tool save scan_left
#include <iostream>

#include "tool_main.hpp"
#include "command_line.hpp"
#include "motion_controller.hpp"
#include "pose_store.hpp"
#include "robot_session.hpp"

namespace {

class PoseTool {
 public:
  explicit PoseTool(const fr5::CommandLine& cli) : cli_(cli), store_(cli.GetString("pose-file")) {}

  int Run() {
    const std::string& cmd = cli_.command();
    if (cmd == "list") return List();
    if (cmd == "show") return WithRobot([this](fr5::MotionController& m) { return Show(m); });
    if (cmd == "save" || cmd == "goto") {
      if (cli_.args().empty() || cli_.args().front().find(',') != std::string::npos) {
        std::cerr << "[오류] 쉼표가 없는 자세 이름을 알려 주세요. 예: pose_tool " << cmd << " scan_left\n";
        return 2;
      }
      name_ = cli_.args().front();
      if (cmd == "save") return WithRobot([this](fr5::MotionController& m) { return Save(m); });
      return Goto();
    }
    std::cerr << "[오류] 알 수 없는 명령: " << cmd << "\n";
    return 2;
  }

 private:
  int List() {
    store_.Load();
    for (const auto& p : store_.poses()) std::cout << p.ToCsv() << "\n";
    return 0;
  }

  // 로봇에 연결해 작업을 실행하고 연결을 닫은 뒤 종료 코드를 돌려준다.
  template <typename Task>
  int WithRobot(Task task) {
    fr5::RobotSession session(cli_.GetString("ip"));
    if (!session.Connect()) return 1;
    fr5::MotionController motion(session.robot());
    session.Exit(task(motion));
  }

  int Show(fr5::MotionController& motion) {
    fr5::TaughtPose now;
    if (!motion.ReadCurrent(now)) return 1;
    now.Print();
    motion.PrintState();
    return 0;
  }

  int Save(fr5::MotionController& motion) {
    if (!motion.RequireExpectedTool()) return 1;  // 다른 공구 기준 좌표를 저장하면 이후 모든 이동이 어긋난다
    fr5::TaughtPose now;
    if (!motion.ReadCurrent(now)) return 1;
    now.name = name_;
    now.Print();
    store_.Load();
    const bool replaced = store_.Upsert(now);
    if (!store_.Save()) return 1;
    std::cout << (replaced ? "덮어씀: " : "저장: ") << name_ << " -> " << store_.path() << "\n";
    return 0;
  }

  int Goto() {
    // 연결하기 전에 인자와 안전 확인을 먼저 검사한다.
    if (!cli_.Flag("confirm-motion")) {
      std::cerr << "[안내] goto 는 로봇을 움직입니다. 주변을 확인하고 --confirm-motion 을 붙여 다시 실행하세요.\n";
      return 2;
    }
    const int vel = cli_.GetInt("vel");
    const int vel_max = cli_.GetInt("vel-max");
    if (vel < 1 || vel > vel_max) {
      std::cerr << "[오류] --vel 은 1~" << vel_max << " 범위만 허용합니다.\n";
      return 2;
    }
    store_.Load();
    const fr5::TaughtPose* target = store_.Find(name_);
    if (!target) {
      std::cerr << "[오류] 저장된 자세가 없습니다: " << name_ << " (" << store_.path() << ")\n";
      return 1;
    }
    return WithRobot([&](fr5::MotionController& motion) {
      if (cli_.Flag("auto-mode") && !motion.SwitchToAutoMode()) return 1;
      if (!motion.MoveTo(*target, vel)) return 1;
      fr5::TaughtPose now;
      if (motion.ReadCurrent(now)) {
        std::cout << "도착. 현재 자세:\n";
        now.Print();
      }
      return 0;
    });
  }

  const fr5::CommandLine& cli_;
  fr5::PoseStore store_;
  std::string name_;
};

}  // namespace

FR5_TOOL_MAIN(pose_tool) {
  fr5::CommandLine cli;
  cli.AddValue("ip", "로봇 컨트롤러 IP", "FR5_IP", "")
      .AddValue("pose-file", "자세를 저장하는 CSV 파일", "FR5_POSE_FILE", "taught_poses.csv")
      .AddValue("vel", "goto 이동 속도 [%]", "FR5_MOTION_VEL", "10")
      .AddValue("vel-max", "goto 에 허용하는 최대 속도 [%] (안전 한도)", "FR5_MOTION_VEL_MAX", "30")
      .AddFlag("confirm-motion", "goto 이동을 실제로 실행한다")
      .AddFlag("auto-mode", "goto 전에 오류를 지우고 자동 모드로 바꾼다")
      .AddFlag("help", "도움말");
  if (!cli.Parse(argc, argv)) {
    std::cerr << "[오류] " << cli.error() << "\n";
    return 2;
  }
  if (cli.Flag("help") || cli.command().empty()) {
    std::cerr << "사용법: pose_tool show | save <이름> | list | goto <이름> --confirm-motion\n" << cli.Help();
    return cli.Flag("help") ? 0 : 2;
  }
  try {
    return PoseTool(cli).Run();
  } catch (const std::exception& e) {
    std::cerr << "[오류] " << e.what() << "\n";
    return 2;
  }
}
