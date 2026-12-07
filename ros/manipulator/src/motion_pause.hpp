// 이동 중 즉시 일시정지·재개의 판단. SDK 와 파일에 의존하지 않는 순수 C++ (PauseIo 로 받는다).
//
// 요청: "run" 계속, "pause" 멈춤, 그 밖(빈 값 포함)은 모두 "그만" — 요청을 알 수 없으면 움직이지 않는다.
// 보고: "moving" 움직이는 중, "paused" 이동 중에 멈춘 것을 관절 값으로 확인함, "idle" 움직이지 않음.
// 이어 가는 것이 안전하다고 확인하지 못하면 재개하지 않고 동작을 끝낸다(도구가 실패로 끝남):
//   멈춰 있는 동안 팔이 옮겨짐, 정지·재개 명령 실패, 정지 상태로 이동 명령이 돌아왔는데 목표에 못 감.
#pragma once

#include <array>
#include <cmath>
#include <functional>
#include <string>

namespace fr5 {

using Joints = std::array<double, 6>;

struct PauseIo {
  std::function<std::string()> request;
  std::function<void(const char*)> report;
  std::function<bool()> pause, resume, stop;   // 컨트롤러에 보내기. 보냈으면 true
  std::function<bool(Joints&)> joints;
  std::function<void()> wait;                  // 한 주기 쉼
};

inline double MaxJointDiff(const Joints& a, const Joints& b) {
  double worst = 0.0;
  for (std::size_t i = 0; i < a.size(); ++i) worst = std::fmax(worst, std::fabs(a[i] - b[i]));
  return worst;
}

class MotionPause {
 public:
  static constexpr double kStillDeg = 0.05;   // 한 주기에 이보다 적게 변하면 서 있다고 본다
  static constexpr double kMovedDeg = 0.5;    // 서 있던 자세에서 이보다 벗어나면 누가 옮긴 것으로 본다
  static constexpr int kStillTicks = 3;

  explicit MotionPause(PauseIo io) : io_(std::move(io)) {}
  ~MotionPause() { io_.report("idle"); }
  MotionPause(const MotionPause&) = delete;
  MotionPause& operator=(const MotionPause&) = delete;

  // 새 동작을 보내기 직전. 정지 요청이면 재개될 때까지 기다린다. 보내면 안 되면 false.
  bool BeforeMove() {
    for (;;) {
      io_.report("moving");   // 요청을 읽기 전에 알려야, 받는 쪽이 '서 있음'으로 잘못 보지 않는다
      std::string request = io_.request();
      if (request == "run") return true;
      io_.report("idle");
      if (request != "pause") return false;
      Joints before{}, after{};
      if (!io_.joints(before)) return false;
      while ((request = io_.request()) == "pause") io_.wait();
      if (request != "run" || !io_.joints(after) || MaxJointDiff(before, after) > kMovedDeg) return false;
    }
  }

  // 이동 명령이 끝나기를 기다리는 동안 주기적으로 부른다 (다른 스레드).
  void Tick() {
    if (stopped_) return;
    const std::string request = io_.request();
    if (!paused_) {
      if (request == "run") return;
      if (request != "pause" || !io_.joints(last_)) return Stop();
      paused_ = true;
      settled_ = false;
      still_ = 0;
      if (!io_.pause()) Stop();
      return;
    }
    Joints now{};
    if (!io_.joints(now)) return Stop();
    if (request == "pause") {
      if (MaxJointDiff(now, last_) > kStillDeg) {
        // 아직 움직인다: 감속 중이거나, 동작이 시작되기 전에 정지가 도착해 무시된 경우 → 다시 보낸다.
        still_ = 0;
        settled_ = false;
        if (!io_.pause()) return Stop();
      } else if (!settled_ && ++still_ >= kStillTicks) {
        settled_ = true;
        rest_ = now;
        io_.report("paused");
      }
      last_ = now;
      return;
    }
    if (request != "run" || (settled_ && MaxJointDiff(now, rest_) > kMovedDeg) || !io_.resume()) return Stop();
    paused_ = false;
    io_.report("moving");
  }

  // 이동 명령이 돌아온 뒤. arrived: 목표에 도착했는지. 돌려주는 값이 false 면 동작 실패.
  bool AfterMove(bool moved, bool arrived) {
    if (stopped_) return false;
    if (!paused_) return moved;
    // 정지가 걸린 채로 명령이 끝났다. 남은 동작이 컨트롤러에 남지 않게 지운다.
    const bool done = moved && arrived;
    Stop();
    return done;
  }

  bool stopped() const { return stopped_; }

 private:
  void Stop() {
    io_.stop();
    stopped_ = true;
  }

  PauseIo io_;
  bool paused_ = false, settled_ = false, stopped_ = false;
  int still_ = 0;
  Joints last_{}, rest_{};
};

}  // namespace fr5
