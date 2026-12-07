// motion_pause.hpp 를 실제 로봇과 요청 파일에 잇는다.
// 환경 변수 FR5_PAUSE_FILE 이 없으면 아무것도 하지 않는다 (평소 동작 그대로).
//   <파일>        요청: run / pause / stop (ros/vision/kitting/pause_switch.py 가 쓴다)
//   <파일>.state  보고: moving / paused / idle
// FR5_PAUSE_OWNER (요청 파일을 쓰는 프로세스 번호, run_kitting) 가 있고 그 프로세스가 사라졌으면 요청을 '그만' 으로 본다.
//   2026-12-03: fr5_server 를 계속 켜 두게 되어, run_kitting 이 'pause' 를 남긴 채 죽으면 서버 안의 도구가 영원히 기다릴 수 있었다.
#pragma once

#include <signal.h>

#include <atomic>
#include <chrono>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <memory>
#include <string>
#include <thread>

#include "motion_pause.hpp"
#include "robot.h"

namespace fr5 {

inline std::unique_ptr<MotionPause> MakeMotionPause(FRRobot& robot) {
  const char* env = std::getenv("FR5_PAUSE_FILE");
  if (!env || !*env) return nullptr;
  const std::string path = env;
  const char* owner_env = std::getenv("FR5_PAUSE_OWNER");
  const long owner = owner_env ? std::strtol(owner_env, nullptr, 10) : 0;
  PauseIo io;
  io.request = [path, owner] {
    if (owner > 0 && kill(pid_t(owner), 0) != 0 && errno == ESRCH) return std::string();   // 주인이 사라짐 → 그만
    std::ifstream in(path);
    std::string word;
    in >> word;
    return word;
  };
  io.report = [path](const char* word) {
    const std::string target = path + ".state", temp = target + ".tmp";
    {
      std::ofstream out(temp);
      out << word << "\n";
    }
    std::rename(temp.c_str(), target.c_str());   // 반쯤 쓴 파일을 읽지 않게 바꿔치기
  };
  io.pause = [&robot] { return robot.PauseMotion() == 0; };
  io.resume = [&robot] { return robot.ResumeMotion() == 0; };
  io.stop = [&robot] { return robot.StopMotion() == 0; };
  io.joints = [&robot](Joints& out) {
    JointPos now{};
    if (robot.GetActualJointPosDegree(1, &now) != 0) return false;
    for (int i = 0; i < 6; ++i) out[i] = now.jPos[i];
    return true;
  };
  io.wait = [] { std::this_thread::sleep_for(std::chrono::milliseconds(100)); };
  return std::make_unique<MotionPause>(std::move(io));
}

// 블로킹 이동 명령이 돌아오기를 기다리는 동안 요청을 지켜본다. pause 가 없으면 아무것도 하지 않는다.
class PauseWatcher {
 public:
  explicit PauseWatcher(MotionPause* pause) {
    if (!pause) return;
    thread_ = std::thread([this, pause] {
      while (!done_) {
        pause->Tick();
        std::this_thread::sleep_for(std::chrono::milliseconds(100));
      }
    });
  }
  ~PauseWatcher() {
    done_ = true;
    if (thread_.joinable()) thread_.join();
  }
  PauseWatcher(const PauseWatcher&) = delete;
  PauseWatcher& operator=(const PauseWatcher&) = delete;

 private:
  std::atomic<bool> done_{false};
  std::thread thread_;
};

}  // namespace fr5
