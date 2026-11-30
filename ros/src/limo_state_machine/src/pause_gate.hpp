// 작업자의 정지·재개를 기억한다. 주행 상태(DRIVING 등)는 바꾸지 않고 "지금 붙잡고 있는가"만 본다.
// ROS 와 무관한 순수 C++.
#pragma once

namespace limo_state_machine
{
// 대시보드에 알릴 것. 실제로 움직이던(움직이려던) 것을 붙잡았을 때만 알린다.
enum class Announce { NONE, PAUSED, RESUMED };

class PauseGate
{
public:
  bool held() const {return held_;}

  // active: 대기(IDLE)가 아님. moving: 주행이나 후진 중.
  // 대기 중의 정지는 무시한다 — 기억해 두면 다음 출발이 이유 없이 막힌다.
  // 도착해 서 있을 때의 정지는 조용히 붙잡아, 다음 후진이 시작되지 않게 한다.
  Announce pause(bool active, bool moving)
  {
    if (!active) {
      return Announce::NONE;
    }
    held_ = true;
    return moving ? announce() : Announce::NONE;
  }

  // 붙잡은 상태에서 움직일 차례가 되었을 때 (도착해 있다가 후진 신호를 받음)
  Announce wants_to_move() {return held_ ? announce() : Announce::NONE;}

  // ready: 이어서 움직여도 되는 입력이 들어오고 있음. 아니면 붙잡은 채로 둔다.
  Announce resume(bool ready)
  {
    if (!held_ || !ready) {
      return Announce::NONE;
    }
    const bool was_announced = announced_;
    clear();
    return was_announced ? Announce::RESUMED : Announce::NONE;
  }

  void clear()
  {
    held_ = false;
    announced_ = false;
  }

private:
  Announce announce()
  {
    if (announced_) {
      return Announce::NONE;
    }
    announced_ = true;
    return Announce::PAUSED;
  }

  bool held_ = false;
  bool announced_ = false;
};
}  // namespace limo_state_machine
