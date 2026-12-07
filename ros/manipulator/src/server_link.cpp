#include "server_link.hpp"

#include <fcntl.h>
#include <poll.h>
#include <sys/file.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <unistd.h>

#include <cerrno>
#include <chrono>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <signal.h>
#include <thread>

extern char** environ;

namespace fr5::server_link {

namespace {

std::string EnvOr(const char* name, const std::string& fallback) {
  const char* v = std::getenv(name);
  return (v && *v) ? std::string(v) : fallback;
}

bool WriteAll(int fd, const std::string& s) {
  size_t off = 0;
  while (off < s.size()) {
    const ssize_t n = write(fd, s.data() + off, s.size() - off);
    if (n <= 0) return false;
    off += size_t(n);
  }
  return true;
}

// 이 실행 파일과 같은 폴더의 fr5_server.
std::string ServerBinary() {
  char buf[4096];
  const ssize_t n = readlink("/proc/self/exe", buf, sizeof(buf) - 1);
  if (n <= 0) return "fr5_server";
  std::string self(buf, size_t(n));
  const size_t slash = self.rfind('/');
  return (slash == std::string::npos ? std::string(".") : self.substr(0, slash)) + "/fr5_server";
}

bool Ping() {
  const Reply r = Send({"__ping"}, {});
  return r.sent && r.code == 0;
}

bool PidAlive(pid_t pid) { return pid > 0 && (kill(pid, 0) == 0 || errno == EPERM); }

// 서버를 분리된 프로세스로 켠다 (이 도구·터미널이 끝나도 남는다). wait_pid 가 있으면 그 프로세스가 끝난 뒤 켠다
// (접속을 돌려줄 때: 도구 프로세스가 끝나야 그 연결이 확실히 닫힌다).
void Spawn(pid_t wait_pid) {
  const std::string bin = ServerBinary(), log = LogPath(), sock = SocketPath();
  const pid_t pid = fork();
  if (pid < 0) return;
  if (pid == 0) {
    setsid();
    if (fork() > 0) _exit(0);   // 손자가 서버가 된다 (init 이 거둔다)
    for (int i = 0; wait_pid && PidAlive(wait_pid) && i < 300; ++i) usleep(100 * 1000);
    if (wait_pid) usleep(500 * 1000);
    // 부모(도구)가 연 파일을 모두 닫는다: SDK 소켓은 exec 때 닫히지 않아, 접속을 돌려준 도구의 FR5 연결을 새 서버가 물려받아
    // 쥐고 있었고, 컨트롤러가 그 접속이 살아 있다고 보아 새 서버의 접속이 멈췄다 (2026-12-03 실측).
    const long max_fd = sysconf(_SC_OPEN_MAX);
    for (int fd = 3; fd < (max_fd > 0 ? max_fd : 4096); ++fd) close(fd);
    const int null = open("/dev/null", O_RDONLY);
    const int out = open(log.c_str(), O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (null >= 0) dup2(null, 0);
    if (out >= 0) {
      dup2(out, 1);
      dup2(out, 2);
    }
    if (null > 2) close(null);
    if (out > 2) close(out);
    execl(bin.c_str(), "fr5_server", "--socket", sock.c_str(), static_cast<char*>(nullptr));
    _exit(127);
  }
  waitpid(pid, nullptr, 0);
}

}  // namespace

std::string LentPath() { return SocketPath() + ".lent"; }

int LentOwner(std::string* who) {
  std::ifstream in(LentPath());
  long pid = 0;
  std::string name;
  if (!(in >> pid)) return 0;
  in >> name;
  if (!PidAlive(pid_t(pid))) return 0;
  if (who) *who = name;
  return pid_t(pid);
}

std::string SocketPath() { return EnvOr("FR5_SERVER_SOCK", "/tmp/fr5_server_" + std::to_string(getuid()) + ".sock"); }
std::string LockPath() { return SocketPath() + ".lock"; }
std::string LogPath() { return EnvOr("FR5_SERVER_LOG", "/tmp/fr5_server_" + std::to_string(getuid()) + ".log"); }
bool Disabled() { return EnvOr("FR5_NO_SERVER", "") == "1"; }

bool ServerAlive() {
  const int fd = open(LockPath().c_str(), O_RDONLY | O_CLOEXEC);
  if (fd < 0) return false;   // 서버를 켠 적이 없다
  const bool held = flock(fd, LOCK_SH | LOCK_NB) != 0 && errno == EWOULDBLOCK;
  close(fd);   // 잡았으면 놓는다
  return held;
}

std::vector<std::string> ToolEnv() {
  std::vector<std::string> out;
  for (char** e = environ; e && *e; ++e) {
    const std::string kv = *e;
    if ((kv.rfind("GLR_", 0) == 0 || kv.rfind("FR5_", 0) == 0) && kv.find('\n') == std::string::npos) out.push_back(kv);
  }
  return out;
}

Reply Send(const std::vector<std::string>& args, const std::vector<std::string>& env) {
  Reply r;
  const std::string path = SocketPath();
  sockaddr_un addr{};
  addr.sun_family = AF_UNIX;
  if (path.size() >= sizeof(addr.sun_path)) return r;
  std::strncpy(addr.sun_path, path.c_str(), sizeof(addr.sun_path) - 1);
  const int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
  if (fd < 0) return r;
  if (connect(fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0) {
    close(fd);
    return r;
  }
  std::string req;
  for (const auto& kv : env) req += "ENV " + kv + "\n";
  for (const auto& a : args) req += "ARG " + a + "\n";
  req += "END\n";
  if (!WriteAll(fd, req)) {
    close(fd);
    return r;
  }
  std::string data;
  char buf[65536];
  for (;;) {
    const ssize_t n = read(fd, buf, sizeof(buf));
    if (n < 0 && errno == EINTR) continue;
    if (n <= 0) break;
    data.append(buf, size_t(n));
  }
  close(fd);
  const size_t nl = data.find('\n');
  const std::string head = data.substr(0, nl);
  if (head.rfind("EXIT ", 0) != 0) return r;
  r.sent = true;
  r.code = std::atoi(head.c_str() + 5);
  r.body = nl == std::string::npos ? "" : data.substr(nl + 1);
  return r;
}

bool EnsureServer(std::string* err) {
  // 서버는 접속을 한 번만 시도하고 실패하면 끝난다 → 새 프로세스로 몇 번 다시 켠다 (직전 접속이 풀리는 데 길게는 20 초 넘게 걸렸다).
  constexpr int kTries = 8;
  for (int attempt = 1; attempt <= kTries; ++attempt) {
    if (ServerAlive()) {
      for (int i = 0; i < 100 && !Ping(); ++i) std::this_thread::sleep_for(std::chrono::milliseconds(100));
      return true;   // 긴 명령을 실행하는 중이면 Ping 이 늦을 수 있다: 살아 있으면 그대로 보낸다 (요청은 순서대로 처리된다)
    }
    std::string who;
    if (const pid_t owner = LentOwner(&who)) {
      if (err) *err = "FR5 접속을 " + who + " (pid " + std::to_string(owner) + ") 가 쓰는 중입니다 (FR5_BUSY). 그 도구가 끝난 뒤 다시 하세요";
      return false;
    }
    if (attempt == 1)
      std::cerr << "[연결] FR5 서버가 꺼져 있어 켭니다 (접속은 'python3 ros/vision/kitting/fr5_client.py stop' 으로 끊을 때까지 유지, 기록 "
                << LogPath() << ")\n";
    else
      std::cerr << "[연결] 서버가 접속하지 못함 → 3 초 뒤 다시 켬 (" << attempt << "/" << kTries << ")\n";
    if (attempt > 1) std::this_thread::sleep_for(std::chrono::seconds(3));
    Spawn(0);
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(15);
    while (std::chrono::steady_clock::now() < deadline) {
      std::this_thread::sleep_for(std::chrono::milliseconds(300));
      if (ServerAlive() && Ping()) {
        std::cerr << "[연결] FR5 서버 준비됨 (" << SocketPath() << ")\n";
        return true;
      }
      if (!ServerAlive() && std::chrono::steady_clock::now() > deadline - std::chrono::seconds(12)) break;   // 서버가 접속 실패로 끝남
    }
  }
  if (err) *err = "서버가 FR5 에 접속하지 못했습니다 (" + std::to_string(kTries) + "번). 웹 화면·다른 PC 가 접속 중인지 확인. 기록: " + LogPath();
  return false;
}

bool ForwardIfServer(const char* tool, int argc, char** argv, int* exit_code) {
  if (Disabled()) return false;
  if (argc <= 1) return false;   // 사용법 출력: 로봇이 필요 없다
  for (int i = 1; i < argc; ++i)
    if (std::strcmp(argv[i], "--help") == 0) return false;
  std::string err;
  if (!EnsureServer(&err)) {
    std::cerr << "[오류] FR5 서버를 켜지 못해 실행하지 않습니다: " << err << "\n"
              << "  (서버 없이 직접 접속하려면 FR5_NO_SERVER=1 을 붙여 실행)\n";
    *exit_code = 1;
    return true;
  }
  std::vector<std::string> args{tool};
  for (int i = 1; i < argc; ++i) args.emplace_back(argv[i]);
  const Reply r = Send(args, ToolEnv());
  if (!r.sent) {
    std::cerr << "[오류] FR5 서버에 명령을 보내지 못했습니다 (" << SocketPath() << ").\n";
    *exit_code = 1;
    return true;
  }
  std::cout << r.body << std::flush;
  *exit_code = r.code;
  return true;
}

bool Borrow(const std::string& who, bool* lent, std::string* err) {
  *lent = false;
  if (Disabled() || !ServerAlive()) return true;
  std::cout << "[연결] fr5_server 가 FR5 에 접속해 있어, " << who << " 가 끝날 때까지 접속을 넘겨받습니다." << std::endl;
  const Reply r = Send({"__lend", std::to_string(getpid()), who}, {});
  if (!r.sent || r.code != 0) {
    if (err) *err = r.sent ? r.body : "서버에 요청을 보내지 못했습니다 (" + SocketPath() + ")";
    return false;
  }
  *lent = true;
  for (int i = 0; i < 100 && ServerAlive(); ++i) std::this_thread::sleep_for(std::chrono::milliseconds(100));   // 서버가 끝나 연결이 닫힐 때까지
  return true;
}

void GiveBack() {
  std::string who;
  if (LentOwner(&who) == getpid()) unlink(LentPath().c_str());
  Spawn(getpid());   // 이 도구가 끝난 뒤 서버가 다시 접속한다
  std::cout << "[연결] 끝나면 fr5_server 가 다시 접속합니다." << std::endl;
}

}  // namespace fr5::server_link
