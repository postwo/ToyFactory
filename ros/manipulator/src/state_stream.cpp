#include "state_stream.hpp"

#include <fcntl.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

#include <algorithm>
#include <cerrno>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>

namespace fr5 {

namespace {

void AppendNumber(std::string& out, double v, int decimals) {
  if (!std::isfinite(v)) {
    out += "null";
    return;
  }
  char buf[64];
  std::snprintf(buf, sizeof(buf), "%.*f", decimals, v);
  out += buf;
}

void AppendArray(std::string& out, const double* v, int n, int decimals) {
  out += '[';
  for (int i = 0; i < n; ++i) {
    if (i) out += ',';
    AppendNumber(out, v[i], decimals);
  }
  out += ']';
}

// 한 줄을 다 쓰면 true. 기다리지 않는다: 받는 쪽 버퍼가 차 있으면(EAGAIN) 일부만 쓰일 수 있어 false (그 구독자를 끊는다).
bool SendLine(int fd, const std::string& line) {
  size_t off = 0;
  while (off < line.size()) {
    const ssize_t n = send(fd, line.data() + off, line.size() - off, MSG_NOSIGNAL | MSG_DONTWAIT);
    if (n < 0 && errno == EINTR) continue;
    if (n <= 0) return false;
    off += size_t(n);
  }
  return true;
}

}  // namespace

std::string FormatStateLine(const StateSample& s) {
  std::string out;
  out.reserve(256);
  out += "{\"t\":";
  AppendNumber(out, s.t, 3);
  out += ",\"joints_deg\":";
  AppendArray(out, s.joints_deg, 6, 4);
  out += ",\"tcp\":";
  AppendArray(out, s.tcp, 6, 3);
  out += ",\"gripper_pos\":" + std::to_string(s.gripper_pos);
  out += ",\"gripper_state\":" + std::to_string(s.gripper_state);
  out += ",\"main_code\":" + std::to_string(s.main_code);
  out += ",\"sub_code\":" + std::to_string(s.sub_code);
  out += ",\"robot_state\":" + std::to_string(s.robot_state);
  out += "}\n";
  return out;
}

StateStream::StateStream(std::string socket_path, double rate_hz, Reader reader)
    : path_(std::move(socket_path)), rate_hz_(rate_hz > 0 ? rate_hz : 20.0), reader_(std::move(reader)) {}

StateStream::~StateStream() { Stop(); }

bool StateStream::Start(std::string* error) {
  sockaddr_un addr{};
  addr.sun_family = AF_UNIX;
  if (path_.size() >= sizeof(addr.sun_path)) {
    if (error) *error = "소켓 경로가 너무 깁니다: " + path_;
    return false;
  }
  std::strncpy(addr.sun_path, path_.c_str(), sizeof(addr.sun_path) - 1);
  listen_fd_ = socket(AF_UNIX, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
  unlink(path_.c_str());   // 서버는 잠금을 잡은 뒤 부른다: 남은 소켓은 죽은 서버의 것이다
  if (listen_fd_ < 0 || bind(listen_fd_, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0 ||
      listen(listen_fd_, 8) != 0) {
    if (error) *error = "소켓을 열지 못했습니다: " + path_ + " (" + std::strerror(errno) + ")";
    if (listen_fd_ >= 0) close(listen_fd_);
    listen_fd_ = -1;
    return false;
  }
  stop_ = false;
  thread_ = std::thread(&StateStream::Loop, this);
  return true;
}

void StateStream::Stop() {
  std::lock_guard<std::mutex> lock(stop_mutex_);
  stop_ = true;
  if (thread_.joinable()) thread_.join();
  if (listen_fd_ >= 0) {
    close(listen_fd_);
    listen_fd_ = -1;
    unlink(path_.c_str());
  }
}

void StateStream::AcceptPending(std::vector<int>& fds) {
  while (true) {
    const int fd = accept4(listen_fd_, nullptr, nullptr, SOCK_NONBLOCK | SOCK_CLOEXEC);
    if (fd < 0) return;   // EAGAIN: 기다리는 연결이 없다
    fds.push_back(fd);
  }
}

void StateStream::Loop() {
  using clock = std::chrono::steady_clock;
  const auto period = std::chrono::duration_cast<clock::duration>(std::chrono::duration<double>(1.0 / rate_hz_));
  std::vector<int> fds;
  auto next = clock::now();
  while (!stop_.load()) {
    AcceptPending(fds);
    if (!fds.empty()) {   // 보는 쪽이 없으면 읽지 않는다
      StateSample s;
      if (reader_ && reader_(&s)) {
        const std::string line = FormatStateLine(s);
        fds.erase(std::remove_if(fds.begin(), fds.end(),
                                 [&](int fd) {
                                   if (SendLine(fd, line)) return false;
                                   close(fd);
                                   return true;
                                 }),
                  fds.end());
      }
    }
    clients_ = int(fds.size());
    next += period;
    const auto now = clock::now();
    if (next < now) next = now;   // 늦었으면 밀린 주기를 몰아 보내지 않는다
    while (!stop_.load() && clock::now() < next) std::this_thread::sleep_for(std::chrono::milliseconds(5));
  }
  for (int fd : fds) close(fd);
  clients_ = 0;
}

}  // namespace fr5
