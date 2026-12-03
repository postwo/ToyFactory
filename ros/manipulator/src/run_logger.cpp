#include "run_logger.hpp"

#include <fcntl.h>
#include <unistd.h>

#include <cerrno>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <limits.h>
#include <mutex>
#include <sstream>
#include <sys/stat.h>

namespace fr5 {

namespace {

std::mutex g_write_mutex;

bool IsDir(const std::string& p) {
  struct stat st {};
  return stat(p.c_str(), &st) == 0 && S_ISDIR(st.st_mode);
}

bool IsFile(const std::string& p) {
  struct stat st {};
  return stat(p.c_str(), &st) == 0 && S_ISREG(st.st_mode);
}

std::string ParentOf(const std::string& p) {
  const auto pos = p.find_last_of('/');
  return pos == std::string::npos || pos == 0 ? "/" : p.substr(0, pos);
}

// 실행 파일 위치에서 위로 올라가며 저장소 맨 위(analysis/ 와 ros/ 가 함께 있는 폴더)를 찾는다.
std::string FindRepoRoot() {
  char buf[PATH_MAX];
  const ssize_t n = readlink("/proc/self/exe", buf, sizeof(buf) - 1);
  if (n <= 0) return "";
  buf[n] = '\0';
  std::string dir = ParentOf(buf);
  for (int i = 0; i < 8 && dir != "/"; ++i, dir = ParentOf(dir))
    if (IsDir(dir + "/analysis") && IsDir(dir + "/ros")) return dir;
  return "";
}

std::string Trim(std::string s) {
  const char* ws = " \t\r\n";
  s.erase(0, s.find_first_not_of(ws));
  const auto end = s.find_last_not_of(ws);
  if (end == std::string::npos) return "";
  s.erase(end + 1);
  return s;
}

std::string ReadAll(const std::string& path) {
  std::ifstream f(path);
  std::stringstream ss;
  ss << f.rdbuf();
  return ss.str();
}

// meta.json 에서 "started_epoch": <숫자> 를 읽는다 (JSON 라이브러리를 들이지 않으려고 이 값 하나만 찾는다).
bool ReadStartedEpoch(const std::string& meta, double& out) {
  const auto key = meta.find("\"started_epoch\"");
  if (key == std::string::npos) return false;
  const auto colon = meta.find(':', key);
  if (colon == std::string::npos) return false;
  char* end = nullptr;
  out = std::strtod(meta.c_str() + colon + 1, &end);
  return end != meta.c_str() + colon + 1;
}

double EpochNow() {
  using namespace std::chrono;
  return duration<double>(system_clock::now().time_since_epoch()).count();
}

const char* EnvOr(const char* name, const char* fallback) {
  const char* v = std::getenv(name);
  return v && *v ? v : fallback;
}

}  // namespace

// ---- JsonLine ----

std::string JsonLine::Quote(const std::string& s) {
  std::string out = "\"";
  for (unsigned char c : s) {
    switch (c) {
      case '"': out += "\\\""; break;
      case '\\': out += "\\\\"; break;
      case '\n': out += "\\n"; break;
      case '\r': out += "\\r"; break;
      case '\t': out += "\\t"; break;
      default:
        if (c < 0x20) {
          char hex[8];
          std::snprintf(hex, sizeof(hex), "\\u%04x", c);
          out += hex;
        } else {
          out += char(c);
        }
    }
  }
  return out + "\"";
}

static std::string NumText(double v, int precision) {
  if (!std::isfinite(v)) return "null";
  char buf[64];
  std::snprintf(buf, sizeof(buf), "%.*f", precision, v);
  return buf;
}

std::string JsonLine::Arr(const double* v, int n, int precision) {
  std::string out = "[";
  for (int i = 0; i < n; ++i) out += (i ? "," : "") + NumText(v[i], precision);
  return out + "]";
}

JsonLine& JsonLine::Raw(const char* key, const std::string& json_value) {
  if (!body_.empty()) body_ += ",";
  body_ += Quote(key) + ":" + json_value;
  return *this;
}
JsonLine& JsonLine::Str(const char* key, const std::string& value) { return Raw(key, Quote(value)); }
JsonLine& JsonLine::Num(const char* key, double value, int precision) { return Raw(key, NumText(value, precision)); }
JsonLine& JsonLine::Int(const char* key, long value) { return Raw(key, std::to_string(value)); }

// ---- RunLogger ----

RunLogger& RunLogger::Get() {
  static RunLogger logger;
  return logger;
}

RunLogger::RunLogger() { Configure(program_invocation_short_name ? program_invocation_short_name : "fr5_tool"); }

void RunLogger::Configure(const std::string& tool) {
  tool_ = tool;
  active_ = false;
  log_dir_.clear();
  started_epoch_ = 0.0;
  // 기록하지 않는 요청 (2026-12-03): 라이브 화면이 0.5 초마다 자세를 읽는 것(kitting/arm_watch.py)이 키팅 실행 기록에 쌓이지 않게 한다.
  if (std::string(EnvOr("GLR_NO_RUNLOG", "")) == "1") return;

  std::string run_dir = EnvOr("GLR_RUN_DIR", "");
  if (run_dir.empty()) {
    std::string runs = EnvOr("GLR_RUNS_DIR", "");
    if (runs.empty()) {
      const std::string repo = FindRepoRoot();
      if (repo.empty()) return;
      runs = repo + "/runs";
    }
    const std::string name = Trim(ReadAll(runs + "/.fr5_current"));
    if (name.empty()) return;  // 실행 중이 아니다: 기록하지 않는다.
    run_dir = runs + "/" + name;
  }

  const std::string dir = run_dir + "/fr5_log";
  if (!IsFile(dir + "/meta.json")) {
    std::cerr << "[기록] 실행 폴더 " << run_dir << " 에 fr5_log/meta.json 이 없어 이번에는 기록하지 않습니다.\n";
    return;
  }
  if (!ReadStartedEpoch(ReadAll(dir + "/meta.json"), started_epoch_)) {
    std::cerr << "[기록] " << dir << "/meta.json 에 started_epoch 가 없어 이번에는 기록하지 않습니다.\n";
    return;
  }
  log_dir_ = dir;
  active_ = true;
}

double RunLogger::Now() const { return EpochNow() - started_epoch_; }

void RunLogger::Append(const std::string& file, const std::string& line) {
  // 한 줄을 한 번의 write 로 붙여 쓴다 (O_APPEND). 다른 도구가 같은 파일에 써도 줄이 섞이지 않는다.
  const std::string path = log_dir_ + "/" + file;
  const std::string data = line + "\n";
  std::lock_guard<std::mutex> lock(g_write_mutex);
  const int fd = open(path.c_str(), O_WRONLY | O_APPEND | O_CREAT | O_CLOEXEC, 0644);
  if (fd < 0) {
    std::cerr << "[기록] " << path << " 를 열지 못했습니다 (errno " << errno << ").\n";
    return;
  }
  const ssize_t w = write(fd, data.data(), data.size());
  if (w != ssize_t(data.size())) std::cerr << "[기록] " << path << " 쓰기가 끝까지 되지 않았습니다.\n";
  close(fd);
}

void RunLogger::Event(const std::string& default_step, JsonLine fields) {
  if (!active_) return;
  JsonLine head;
  head.Num("t", Now()).Str("tool", tool_).Str("step", EnvOr("GLR_STEP", default_step.c_str()));
  if (const char* item = std::getenv("GLR_ITEM"); item && *item) head.Str("item", item);
  if (const char* slot = std::getenv("GLR_SLOT"); slot && *slot) {
    char* end = nullptr;
    const long v = std::strtol(slot, &end, 10);
    if (end != slot && *end == '\0') head.Int("slot", v);
    else head.Str("slot", slot);
  }
  if (const char* att = std::getenv("GLR_ATTEMPT"); att && *att) head.Int("attempt", std::strtol(att, nullptr, 10));
  std::string body = fields.Done();
  std::string line = head.Done();
  if (body.size() > 2) line = line.substr(0, line.size() - 1) + "," + body.substr(1);
  Append("events.jsonl", line);
}

// ---- Sampler ----

RunLogger::Sampler::Sampler(FRRobot& robot) : robot_(robot) {
  if (RunLogger::Get().active()) thread_ = std::thread(&Sampler::Loop, this);
}

RunLogger::Sampler::~Sampler() {
  stop_ = true;
  if (thread_.joinable()) thread_.join();
}

void RunLogger::Sampler::Loop() {
  RunLogger& log = RunLogger::Get();
  auto next = std::chrono::steady_clock::now();
  bool last = false;
  while (!last) {
    last = stop_.load();  // 멈추라는 신호 뒤에 마지막 표본을 한 번 더 남긴다 (도착한 자세).
    ROBOT_STATE_PKG pkg{};
    if (robot_.GetRobotRealTimeState(&pkg) == 0) {
      // 실시간 상태의 그리퍼 완료 값. 이 그리퍼에서 실제로 본 값(2026-11-28 실행):
      // 열림 100 % 에서 1, 과일을 쥐고 60~76 % 에서 멈췄을 때 2. 로그 형식과 같다 (0 이동 중, 1 도착, 2 물체 잡음).
      // (예전에는 1 과 2 를 바꿔 적었다. 그 로그는 meta.log_version 이 없고 분석에서 상태 값을 쓰지 않는다.)
      const int g = pkg.gripper_motiondone;
      const int gripper_state = (g == 1 || g == 2) ? g : 0;
      JsonLine s;
      s.Num("t", log.Now(), 2)
          .Raw("joints", JsonLine::Arr(pkg.jt_cur_pos, 6))
          .Raw("tcp", JsonLine::Arr(pkg.tl_cur_pos, 6))
          .Int("gripper_pos", pkg.gripper_position)
          .Int("gripper_state", gripper_state)
          .Int("gripper_raw", g)
          .Int("error_code", pkg.main_code)
          .Int("sub_code", pkg.sub_code)
          .Int("robot_state", pkg.robot_state);
      log.Append("samples.jsonl", s.Done());
    }
    next += std::chrono::milliseconds(100);
    while (!stop_.load() && std::chrono::steady_clock::now() < next)
      std::this_thread::sleep_for(std::chrono::milliseconds(10));
  }
}

}  // namespace fr5
