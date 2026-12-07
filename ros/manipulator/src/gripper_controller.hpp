// 그리퍼 점검·제어 클래스.
//
// 이 장비의 그리퍼 번호는 1 이다 (0은 활성화 상태가 변하지 않았음). 위치 100% 가 열림이다.
// 이동은 비블로킹으로 보내고 GetGripperMotionDone 을 조회한다.
// 동작 상태: 1 목표 도달, 2 물체 잡음, 3 물체 놓침, 0 시간 초과.
// 제조사: 1 Robotiq, 2 Huiling, 3 Tianji, 4 Dahuan, 5 Zhixing. 모델: Dahuan 0 = PGI-140.
#pragma once
#include "robot.h"

namespace fr5 {

constexpr int kObjectCaught = 2;  // 동작 상태: 물체 잡음

struct GripperOptions {
  int index = 1;          // 그리퍼 번호 0~15
  int vel_percent = 30;   // 속도 1~100
  int force_percent = 30; // 힘 1~100
  int timeout_ms = 10000; // 이동 완료 대기 시간
};

class GripperController {
 public:
  GripperController(FRRobot& robot, GripperOptions options) : robot_(robot), options_(options) {}

  void PrintConfig();
  void PrintInfo();  // 설정·활성화·위치·속도·전류·전압·온도 읽기 (읽기 전용)

  bool ApplyConfig(int company, int device);
  bool Activate(int state);          // 0 리셋, 1 활성화
  bool EnsureActive();               // 활성화 상태가 0이면 활성화한다
  bool ReadStatus(int& position, int& done_state);  // 현재 위치 [%], 동작 상태(1 도달, 2 물체 잡음, 3 놓침, 0 시간 초과)
  // 값이 멈출 때까지 다시 읽는다. 닫은 직후 첫 조회는 갱신 전 값이 나올 수 있다 (2026-11-26 확인).
  bool ReadSettled(int& position, int& done_state);
  bool MoveAndWait(int position);    // 0~100 %, 목표 도달·물체 잡음이면 true
  bool Demo();                       // 위치 50, 60, 50, 40, 50 % 로 차례로 이동

 private:
  FRRobot& robot_;
  GripperOptions options_;
};

}  // namespace fr5
