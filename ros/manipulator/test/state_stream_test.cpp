// 상주 서버의 상태 발행(src/state_stream.cpp)을 로봇 없이 확인한다: 한 줄 형식, 구독자 여럿, 끊긴 구독자 정리, 멈춤.
#include <poll.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

#include <atomic>
#include <chrono>
#include <cmath>
#include <cstring>
#include <iostream>
#include <string>
#include <thread>

#include "state_stream.hpp"

namespace {

int failures = 0;
void Check(bool ok, const std::string& what) {
  if (!ok) {
    std::cerr << "[실패] " << what << "\n";
    ++failures;
  }
}

int Connect(const std::string& path) {
  const int fd = socket(AF_UNIX, SOCK_STREAM, 0);
  sockaddr_un addr{};
  addr.sun_family = AF_UNIX;
  std::strncpy(addr.sun_path, path.c_str(), sizeof(addr.sun_path) - 1);
  if (connect(fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0) {
    close(fd);
    return -1;
  }
  return fd;
}

// 한 줄을 읽는다 (timeout_ms 안에 못 받으면 빈 문자열). 끊기면 "EOF".
std::string ReadLine(int fd, int timeout_ms) {
  std::string line;
  const auto end = std::chrono::steady_clock::now() + std::chrono::milliseconds(timeout_ms);
  while (std::chrono::steady_clock::now() < end) {
    pollfd p{fd, POLLIN, 0};
    if (poll(&p, 1, 20) <= 0) continue;
    char c;
    const ssize_t n = read(fd, &c, 1);
    if (n <= 0) return "EOF";
    if (c == '\n') return line;
    line += c;
  }
  return "";
}

void TestFormat() {
  fr5::StateSample s;
  s.t = 1764750000.1234;
  for (int i = 0; i < 6; ++i) s.joints_deg[i] = -90.0 + i;
  s.tcp[0] = -615.8;
  s.gripper_pos = 100;
  s.gripper_state = 1;
  const std::string line = fr5::FormatStateLine(s);
  Check(line.back() == '\n', "형식: 줄 끝");
  Check(line.find("\"t\":1764750000.123") != std::string::npos, "형식: 시각 " + line);
  Check(line.find("\"joints_deg\":[-90.0000,-89.0000,-88.0000,-87.0000,-86.0000,-85.0000]") != std::string::npos,
        "형식: 관절 " + line);
  Check(line.find("\"tcp\":[-615.800,") != std::string::npos, "형식: TCP " + line);
  Check(line.find("\"gripper_pos\":100,\"gripper_state\":1") != std::string::npos, "형식: 그리퍼 " + line);
  s.joints_deg[2] = NAN;
  Check(fr5::FormatStateLine(s).find("-89.0000,null,") != std::string::npos, "형식: NaN 은 null");
}

void TestStream() {
  const std::string path = "/tmp/fr5_state_stream_test_" + std::to_string(getpid()) + ".sock.state";
  std::atomic<int> reads{0};
  std::atomic<bool> ok{true};
  fr5::StateStream stream(path, 50.0, [&](fr5::StateSample* s) {
    ++reads;
    s->t = 1.0;
    s->joints_deg[0] = reads.load();
    return ok.load();
  });
  std::string error;
  Check(stream.Start(&error), "시작: " + error);

  std::this_thread::sleep_for(std::chrono::milliseconds(100));
  Check(reads.load() == 0, "구독자가 없으면 읽지 않는다");

  const int a = Connect(path), b = Connect(path);
  Check(a >= 0 && b >= 0, "구독자 둘이 붙는다");
  const std::string la = ReadLine(a, 1000), lb = ReadLine(b, 1000);
  Check(la.rfind("{\"t\":1.000,", 0) == 0, "구독자 a 가 받는다: " + la);
  Check(lb.rfind("{\"t\":1.000,", 0) == 0, "구독자 b 가 받는다: " + lb);

  close(b);   // 끊긴 구독자는 정리되고 남은 구독자는 계속 받는다
  std::this_thread::sleep_for(std::chrono::milliseconds(200));
  Check(stream.client_count() == 1, "끊긴 구독자 정리 (" + std::to_string(stream.client_count()) + ")");
  Check(!ReadLine(a, 500).empty(), "남은 구독자는 계속 받는다");

  ok = false;   // 읽기 실패 주기는 보내지 않는다
  std::this_thread::sleep_for(std::chrono::milliseconds(100));
  while (!ReadLine(a, 50).empty()) {
  }
  Check(ReadLine(a, 200).empty(), "읽기 실패면 보내지 않는다");
  ok = true;

  // 읽지 않는 구독자 때문에 멈추지 않는다 (버퍼가 차면 그 구독자만 끊는다)
  const int slow = Connect(path);
  const auto t0 = std::chrono::steady_clock::now();
  stream.Stop();
  const double stop_s = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
  Check(stop_s < 1.0, "멈춤이 빠르다 (" + std::to_string(stop_s) + " s)");
  std::string last;
  for (int i = 0; i < 100 && last != "EOF"; ++i) last = ReadLine(a, 200);   // 남은 줄을 비운 뒤 끊김을 본다
  Check(last == "EOF", "멈추면 구독자 연결이 닫힌다");
  Check(access(path.c_str(), F_OK) != 0, "멈추면 소켓 파일을 지운다");
  Check(Connect(path) < 0, "멈춘 뒤에는 붙을 수 없다");
  close(a);
  close(slow);
  stream.Stop();   // 두 번 불러도 된다
}

void TestSlowClient() {
  const std::string path = "/tmp/fr5_state_stream_slow_" + std::to_string(getpid()) + ".sock.state";
  fr5::StateStream stream(path, 1000.0, [](fr5::StateSample* s) {
    s->t = 1.0;
    return true;
  });
  std::string error;
  Check(stream.Start(&error), "시작(느린 구독자): " + error);
  const int slow = Connect(path);   // 읽지 않는다
  int buf = 4096;
  setsockopt(slow, SOL_SOCKET, SO_RCVBUF, &buf, sizeof(buf));
  bool dropped = false;
  for (int i = 0; i < 300 && !dropped; ++i) {   // 최대 3 초
    std::this_thread::sleep_for(std::chrono::milliseconds(10));
    dropped = stream.client_count() == 0;
  }
  Check(dropped, "읽지 않는 구독자는 버퍼가 차면 끊긴다");
  const int fresh = Connect(path);
  Check(!ReadLine(fresh, 500).empty() && ReadLine(fresh, 500) != "EOF", "그 뒤 새 구독자는 정상으로 받는다");
  close(fresh);
  close(slow);
  stream.Stop();
}

}  // namespace

int main() {
  TestFormat();
  TestStream();
  TestSlowClient();
  if (failures) {
    std::cerr << failures << "개 실패\n";
    return 1;
  }
  std::cout << "state_stream_test: 모두 통과\n";
  return 0;
}
