// 상주 서버(fr5_server)의 상태 발행: 실시간 상태(관절·TCP·그리퍼)를 로컬 소켓으로 계속 흘려보낸다.
//
// 왜 (2026-12-03): FR5 는 한 곳에서만 접속을 받고, 접속은 fr5_server 가 계속 쥔다. 그래서 디지털 트윈 브리지
//     (ros/fr5_bridge/fr5_joint_bridge.py)가 따로 접속할 수 없다. 서버의 명령 소켓으로 자세를 물으면
//     이동 명령이 끝날 때까지 답이 없어(서버는 명령을 하나씩 실행한다) 팔이 움직이는 동안 Unity 가 멈춘다.
// 어떻게: 별도 스레드가 주기마다 reader 로 상태를 읽어 <명령 소켓>.state 에 붙은 모두에게 한 줄 JSON 으로 보낸다.
//     reader 는 서버가 넘긴다 (SDK 의 GetRobotRealTimeState: SDK 가 받아 둔 상태를 복사할 뿐 컨트롤러에 명령을 보내지 않는다.
//     실행 기록 Sampler 가 이동 중 다른 스레드에서 같은 함수를 써 왔다). 이 파일은 SDK 를 모른다 (SDK 없이 시험한다).
//     명령 스레드를 막지 않는다: 쓰기는 기다리지 않고, 받는 쪽이 밀려 한 줄을 다 못 쓰면 그 구독자만 끊는다.
//
// 한 줄 형식 (끝은 '\n'):
//   {"t":<유닉스 초>,"joints_deg":[6],"tcp":[x,y,z,rx,ry,rz],"gripper_pos":<%, 100 열림>,
//    "gripper_state":<0 이동 중·모름, 1 도착, 2 물체 잡음>,"main_code":<n>,"sub_code":<n>,"robot_state":<n>}
#pragma once

#include <atomic>
#include <functional>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace fr5 {

struct StateSample {
  double t = 0;              // 읽은 시각 (유닉스 초, 시스템 시계)
  double joints_deg[6] = {};
  double tcp[6] = {};        // mm, deg
  int gripper_pos = 0;       // %
  int gripper_state = 0;
  int main_code = 0;
  int sub_code = 0;
  int robot_state = 0;
};

// 한 줄 JSON ('\n' 포함). 유한하지 않은 값은 null 로 쓴다 (받는 쪽이 그 줄을 버린다).
std::string FormatStateLine(const StateSample& s);

class StateStream {
 public:
  // 읽으면 true. false 면 그 주기는 보내지 않는다 (통신 끊김 등).
  using Reader = std::function<bool(StateSample*)>;

  StateStream(std::string socket_path, double rate_hz, Reader reader);
  ~StateStream();
  StateStream(const StateStream&) = delete;
  StateStream& operator=(const StateStream&) = delete;

  // 소켓을 열고 스레드를 시작한다. 실패하면 false 와 이유.
  bool Start(std::string* error);
  // 스레드를 멈추고 기다린 뒤 소켓을 닫고 지운다. 여러 번 불러도 된다.
  void Stop();

  const std::string& socket_path() const { return path_; }
  int client_count() const { return clients_.load(); }

 private:
  void Loop();
  void AcceptPending(std::vector<int>& fds);

  std::string path_;
  double rate_hz_;
  Reader reader_;
  int listen_fd_ = -1;
  std::thread thread_;
  std::atomic<bool> stop_{false};
  std::atomic<int> clients_{0};
  std::mutex stop_mutex_;
};

}  // namespace fr5
