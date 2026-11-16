// 로봇 연결 시험 (읽기 전용).
// SDK 버전, 컨트롤러 소프트웨어 버전, 관절 각도, 손끝(TCP) 위치만 읽는다.
// 로봇을 움직이거나 출력을 바꾸는 명령은 보내지 않는다.
//
// 실행: ./build/connect_test [--ip <로봇 IP>]
#include <iomanip>

#include "fr5_conn.hpp"

int main(int argc, char** argv) {
  FRRobot robot;
  if (!fr5::Connect(robot, fr5::ParseIp(argc, argv))) return 1;

  int rc = 0;
  char sdk[64] = {0};
  if (fr5::Ok("GetSDKVersion", robot.GetSDKVersion(sdk))) std::cout << "SDK 버전          : " << sdk << "\n";

  char model[64] = {0}, web[64] = {0}, ctrl[64] = {0};
  if (fr5::Ok("GetSoftwareVersion", robot.GetSoftwareVersion(model, web, ctrl)))
    std::cout << "컨트롤러          : " << model << " / 웹 " << web << " / 소프트웨어 " << ctrl << "\n";

  std::cout << std::fixed << std::setprecision(3);
  JointPos jp(0, 0, 0, 0, 0, 0);
  if (fr5::Ok("GetActualJointPosDegree", robot.GetActualJointPosDegree(0, &jp))) {
    std::cout << "관절 각도 [deg]   :";
    for (double v : jp.jPos) std::cout << " " << v;
    std::cout << "\n";
  } else rc = 1;

  DescPose tcp(0, 0, 0, 0, 0, 0);
  if (fr5::Ok("GetActualTCPPose", robot.GetActualTCPPose(0, &tcp))) {
    std::cout << "손끝 X Y Z [mm]   : " << tcp.tran.x << " " << tcp.tran.y << " " << tcp.tran.z << "\n"
              << "손끝 RX RY RZ[deg]: " << tcp.rpy.rx << " " << tcp.rpy.ry << " " << tcp.rpy.rz << "\n";
  } else rc = 1;

  std::cout << "연결 종료" << std::endl;
  fr5::Exit(robot, rc);
}
