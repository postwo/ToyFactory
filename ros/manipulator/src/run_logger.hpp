// FR5 실행 로그 기록기. 팔·그리퍼 동작을 runs/<실행>/fr5_log/ 에 JSONL 로 남겨 AI 서버(Ollama)가 실패 원인을 분석하게 한다.
//
// 형식은 analysis/fake_fr5_log.py 맨 위 설명과 같다 (events.jsonl, samples.jsonl. meta.json 은 fr5_run.py 가 만든다).
// 실행 중이 아닐 때는 아무것도 쓰지 않는다. 실행은 analysis/fr5_run.py start 로 시작하고 end 로 끝낸다.
// 그 사이에 실행한 도구는 모두 같은 폴더에 이어 쓴다 (도구마다 다른 프로세스라도 한 줄씩 붙여 쓰므로 섞이지 않는다).
//
// 실행 폴더 찾기:
//   1. 환경 변수 GLR_RUN_DIR (실행 폴더 경로)
//   2. 없으면 실행 모음 폴더(GLR_RUNS_DIR, 없으면 저장소의 runs/)의 .fr5_current 에 적힌 폴더
// 단계 정보는 부르는 쪽이 환경 변수로 넘긴다: GLR_STEP(approach/grasp/carry/place/release 등), GLR_ITEM, GLR_SLOT, GLR_ATTEMPT.
// 넘기지 않으면 step 은 동작 종류(move, gripper)가 된다.
#pragma once

#include <atomic>
#include <string>
#include <thread>

#include "robot.h"

namespace fr5 {

// JSON 한 줄을 만드는 작은 도우미. 값은 이미 JSON 표현인 문자열로 받는다 (Str, Num, Arr 로 만든다).
class JsonLine {
 public:
  JsonLine& Raw(const char* key, const std::string& json_value);
  JsonLine& Str(const char* key, const std::string& value);
  JsonLine& Num(const char* key, double value, int precision = 3);
  JsonLine& Int(const char* key, long value);
  std::string Done() const { return "{" + body_ + "}"; }

  static std::string Quote(const std::string& s);
  static std::string Arr(const double* v, int n, int precision = 2);

 private:
  std::string body_;
};

class RunLogger {
 public:
  // 프로세스 하나에 하나. 처음 부를 때 실행 폴더를 찾는다.
  static RunLogger& Get();

  // 실행 폴더와 도구 이름을 다시 정한다. 상주 서버(fr5_server)가 명령마다 부른다
  // (서버가 켜져 있는 동안 실행이 시작·종료되고, 기록의 tool 은 서버가 아니라 부른 도구 이름이어야 한다).
  void Configure(const std::string& tool);

  bool active() const { return active_; }
  // 실행 시작(meta.json 의 started_epoch) 기준 초.
  double Now() const;

  // events.jsonl 에 한 줄. t, tool, step, item, slot, attempt 는 여기서 채운다.
  // default_step 은 GLR_STEP 이 없을 때 쓰는 이름이다.
  void Event(const std::string& default_step, JsonLine fields);

  // 이동·그리퍼 동작 동안 상태 표본을 약 10 Hz 로 samples.jsonl 에 남긴다.
  // 상태는 SDK 가 받아 둔 실시간 상태를 복사해 읽을 뿐이라 컨트롤러에 명령을 더 보내지 않는다.
  class Sampler {
   public:
    explicit Sampler(FRRobot& robot);
    ~Sampler();
    Sampler(const Sampler&) = delete;
    Sampler& operator=(const Sampler&) = delete;

   private:
    void Loop();
    FRRobot& robot_;
    std::atomic<bool> stop_{false};
    std::thread thread_;
  };

 private:
  RunLogger();
  void Append(const std::string& file, const std::string& line);
  friend class Sampler;

  bool active_ = false;
  std::string log_dir_;
  double started_epoch_ = 0.0;
  std::string tool_;
};

}  // namespace fr5
