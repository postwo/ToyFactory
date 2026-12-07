// 그리퍼 점검·제어 도구.
//
// 하위 명령:
//   info                                 설정·활성화·위치·속도·전류·전압·온도 읽기 (읽기 전용)
//   config <제조사> <모델> --apply          컨트롤러 그리퍼 설정 변경 (--apply 없으면 바꾸지 않고 안내만 출력)
//   act <0|1> --index N --confirm-motion   0 리셋, 1 활성화 (그리퍼가 움직일 수 있음)
//   move <위치 0~100> --index N --confirm-motion   그리퍼 이동
//   demo --index N --confirm-motion        위치 50, 60, 50, 40, 50 % 로 차례로 이동 (한 번이라도 실패하면 중단)
//
// 그리퍼가 안 움직이면 먼저 act 1 로 활성화한다 (활성화 상태가 0이면 move 에 반응하지 않는다).
// 설정은 옵션 또는 환경 변수로 준다 (옵션이 우선). 자세한 목록은 --help.
//
// 실행: ./build/gripper_tool info
#include <cstdlib>
#include <iostream>

#include "tool_main.hpp"
#include "command_line.hpp"
#include "gripper_controller.hpp"
#include "robot_session.hpp"
#include "packing_ros.hpp"

namespace {

bool InRange(int v, int lo, int hi) { return v >= lo && v <= hi; }

void Usage(const fr5::CommandLine& cli) {
  std::cerr << "사용법: gripper_tool info\n"
               "        gripper_tool config <제조사> <모델> --apply\n"
               "        gripper_tool act <0|1> --index N --confirm-motion\n"
               "        gripper_tool move <0~100> --index N --confirm-motion\n"
               "        gripper_tool demo --index N --confirm-motion\n"
            << cli.Help();
}

class GripperTool {
 public:
  explicit GripperTool(const fr5::CommandLine& cli) : cli_(cli) {}

  int Run() {
    const std::string& cmd = cli_.command();
    const bool motion = (cmd == "act" || cmd == "move" || cmd == "demo");
    if (cmd != "info" && cmd != "config" && !motion) {
      std::cerr << "[오류] 알 수 없는 명령: " << cmd << "\n";
      Usage(cli_);
      return 2;
    }

    // 연결하기 전에 인자와 안전 확인을 먼저 검사한다.
    const int index = cli_.GetInt("index");
    if (motion && (!InRange(index, 0, 15) || !cli_.Flag("confirm-motion"))) {
      std::cerr << "[오류] " << cmd << " 은 --index <0~15> 와 --confirm-motion(작업 영역 확인 후)이 필요합니다.\n";
      return 2;
    }
    const size_t need_args = (cmd == "act" || cmd == "move") ? 1 : (cmd == "config" ? 2 : 0);
    if (cli_.args().size() < need_args) {
      Usage(cli_);
      return 2;
    }

    fr5::GripperOptions options;  // 정수 해석 오류도 연결 전에 걸러낸다
    options.index = index;
    options.vel_percent = cli_.GetInt("vel");
    options.force_percent = cli_.GetInt("force");
    options.timeout_ms = cli_.GetInt("timeout-ms");

    fr5::RobotSession session(cli_.GetString("ip"));
    if (!session.Connect()) return 1;
    fr5::GripperController gripper(session.robot(), options);

    int rc = 0;
    if (cmd == "info") {
      gripper.PrintInfo();
    } else if (cmd == "config") {
      rc = Config(gripper);
    } else if (cmd == "act") {
      if (!gripper.Activate(std::atoi(cli_.args()[0].c_str()))) rc = 1;
      gripper.PrintInfo();
    } else if (cmd == "move") {
      if (!gripper.MoveAndWait(std::atoi(cli_.args()[0].c_str()))) rc = 1;
      gripper.PrintInfo();
      if (cli_.Flag("ros")) ReportGripper(gripper);
    } else if (cmd == "demo") {
      if (!gripper.Demo()) rc = 1;
    }
    session.Exit(rc);
  }

 private:
  int Config(fr5::GripperController& gripper) {
    const int company = std::atoi(cli_.args()[0].c_str());
    const int device = std::atoi(cli_.args()[1].c_str());
    std::cout << "[변경 전]\n";
    gripper.PrintConfig();
    if (!cli_.Flag("apply")) {
      std::cout << "--apply 가 없어서 바꾸지 않았습니다. 바꾸려는 값: 제조사 " << company << ", 모델 " << device << "\n";
      return 0;
    }
    const bool ok = gripper.ApplyConfig(company, device);
    std::cout << "[변경 후]\n";
    gripper.PrintConfig();
    return ok ? 0 : 1;
  }

  const fr5::CommandLine& cli_;

  // 함수를 벗어날 때 발행기가 전달을 마친다 (session.Exit 보다 먼저여야 한다).
  void ReportGripper(fr5::GripperController& gripper) {
    int position = 0, done = 0;
    if (!gripper.ReadSettled(position, done)) {
      std::cerr << "[경고] 그리퍼 상태를 읽지 못해 보내지 않습니다.\n";
      return;
    }
    fr5::PackingPublisher ros(true);
    if (!ros.active()) return;
    // 화면의 손가락이 먼저 좁아진 뒤에 덮개가 붙도록 값부터 보낸다.
    ros.PublishGripper(static_cast<float>(position));
    if (const auto report = packing::gripped_report(done)) ros.Publish(*report);
  }
};

}  // namespace

FR5_TOOL_MAIN(gripper_tool) {
  fr5::CommandLine cli;
  cli.AddValue("ip", "로봇 컨트롤러 IP", "FR5_IP", "")
      .AddValue("index", "그리퍼 번호 0~15 (이 장비는 1)", "FR5_GRIPPER_INDEX", "-1")
      .AddValue("vel", "그리퍼 속도 [%] 1~100", "FR5_GRIPPER_VEL", "30")
      .AddValue("force", "그리퍼 힘 [%] 1~100", "FR5_GRIPPER_FORCE", "30")
      .AddValue("timeout-ms", "이동 완료 대기 시간 [ms]", "FR5_GRIPPER_TIMEOUT_MS", "10000")
      .AddFlag("confirm-motion", "그리퍼 동작을 실제로 실행한다")
      .AddFlag("apply", "config 변경을 실제로 적용한다")
      .AddFlag("ros", "move 뒤의 열림 값을 /fr5/gripper_position 으로 보내고, 물체를 잡았으면 LID_GRIPPED 도 보낸다 (뚜껑 작업에만)")
      .AddFlag("help", "도움말");
  if (!cli.Parse(argc, argv)) {
    std::cerr << "[오류] " << cli.error() << "\n";
    return 2;
  }
  if (cli.Flag("help") || cli.command().empty()) {
    Usage(cli);
    return cli.Flag("help") ? 0 : 2;
  }
  try {
    return GripperTool(cli).Run();
  } catch (const std::exception& e) {
    std::cerr << "[오류] " << e.what() << "\n";
    return 2;
  }
}
