// 로봇 상태 감시 (읽기 전용).
// 통신 상태, 프로그램·로봇 상태, 비상정지, 안전정지, 에러 코드, 관절, 손끝, DI/DO를 읽기만 한다.
// 디지털 출력(DO)이나 이동 명령은 보내지 않는다.
//
// 실행: ./build/state_monitor [--ip <로봇 IP>] [--count 10] [--interval 1.0]
#include <chrono>
#include <iomanip>
#include <thread>

#include "fr5_conn.hpp"

static const char* StateName(int s) {
  switch (s) {
    case 1: return "STOPPED";
    case 2: return "RUNNING";
    case 3: return "PAUSED";
    case 4: return "DRAGGING";
    default: return "UNKNOWN";
  }
}

static bool Show(FRRobot& robot) {
  bool ok = true;
  int com = -1;
  ok &= fr5::Ok("GetSDKComState", robot.GetSDKComState(&com));
  uint8_t estop = 0, si0 = 0, si1 = 0, di0 = 0, do_h = 0, do_l = 0;
  int main_c = 0, sub_c = 0;
  ok &= fr5::Ok("GetRobotEmergencyStopState", robot.GetRobotEmergencyStopState(&estop));
  ok &= fr5::Ok("GetSafetyStopState", robot.GetSafetyStopState(&si0, &si1));
  ok &= fr5::Ok("GetRobotErrorCode", robot.GetRobotErrorCode(&main_c, &sub_c));
  JointPos jp(0, 0, 0, 0, 0, 0);
  DescPose tcp(0, 0, 0, 0, 0, 0);
  ok &= fr5::Ok("GetActualJointPosDegree", robot.GetActualJointPosDegree(0, &jp));
  ok &= fr5::Ok("GetActualTCPPose", robot.GetActualTCPPose(0, &tcp));
  ok &= fr5::Ok("GetDI", robot.GetDI(0, 0, &di0));
  ok &= fr5::Ok("GetDO", robot.GetDO(&do_h, &do_l));
  if (!ok) return false;

  ROBOT_STATE_PKG pkg_value;
  const ROBOT_STATE_PKG* pkg = fr5::Ok("GetRobotRealTimeState", robot.GetRobotRealTimeState(&pkg_value)) ? &pkg_value : nullptr;
  std::cout << std::string(56, '=') << "\n"
            << "SDK 통신          : " << (com == 0 ? "정상" : "이상") << "\n";
  if (pkg) {
    std::cout << "프로그램 상태     : " << StateName(pkg->program_state) << "\n"
              << "로봇 상태         : " << StateName(pkg->robot_state) << "\n"
              << "로봇 모드         : " << (pkg->robot_mode == 1 ? "수동" : "자동") << "\n"
              << "모션 완료         : " << pkg->motion_done << "  충돌 상태: " << int(pkg->collisionState) << "\n";
  }
  std::cout << "비상정지          : " << (estop == 1 ? "작동 중" : "정상") << "\n"
            << "안전정지 SI0, SI1 : " << int(si0) << " " << int(si1) << "\n"
            << "에러 코드 main/sub: " << main_c << " " << sub_c << "\n"
            << std::fixed << std::setprecision(3) << "관절 [deg]        :";
  for (double v : jp.jPos) std::cout << " " << v;
  std::cout << "\n손끝 XYZ [mm]     : " << tcp.tran.x << " " << tcp.tran.y << " " << tcp.tran.z
            << "\n손끝 RPY [deg]    : " << tcp.rpy.rx << " " << tcp.rpy.ry << " " << tcp.rpy.rz
            << "\nDI0               : " << int(di0) << "\nDO high/low byte  : 0x" << std::hex << std::uppercase
            << std::setw(2) << std::setfill('0') << int(do_h) << " 0x" << std::setw(2) << int(do_l) << std::dec
            << std::setfill(' ') << std::endl;
  return true;
}

int main(int argc, char** argv) {
  FRRobot robot;
  if (!fr5::Connect(robot, fr5::ParseIp(argc, argv))) return 1;
  const int count = fr5::ParseInt(argc, argv, "--count", 10);
  const double interval = fr5::ParseDouble(argc, argv, "--interval", 1.0);
  std::this_thread::sleep_for(std::chrono::milliseconds(500));  // 상태 패킷 수신 대기

  int rc = 0;
  for (int i = 0; i < count; ++i) {
    std::cout << "\n[" << (i + 1) << "/" << count << "]\n";
    if (!Show(robot)) { rc = 1; break; }
    std::this_thread::sleep_for(std::chrono::duration<double>(interval));
  }
  std::cout << "연결 종료" << std::endl;
  fr5::Exit(robot, rc);
}
