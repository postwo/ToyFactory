// FR5 상주 서버: 컨트롤러에 한 번만 접속해 두고, 로컬 소켓으로 받은 도구 명령을 같은 접속으로 실행한다.
//
// 왜: SDK 의 RPC 접속이 한 번에 약 4 초 걸린다 (RPC 안에서 2 초 대기 + 끊을 때 0.5 초 이상). 키팅은 재료 하나에
//     도구를 10~15 번 부르므로 접속만으로 1 분 가까이 걸렸다 (2026-11-29 실측).
// 어떻게: pose_tool, nudge_tool, tray_pick_tool, gripper_tool 의 코드를 그대로 이 실행 파일에 넣고
//     (FR5_SERVER_BUILD 에서 각 도구의 main 이 <이름>_main 이 된다. src/tool_main.hpp), 명령마다 그 함수를 부른다.
//     RobotSession 은 서버가 맺은 접속을 쓰고(UseShared), 도구의 Exit 는 프로세스 대신 종료 코드만 돌려준다.
//     그래서 도구 동작과 출력, 실행 로그(events/samples)는 도구를 따로 실행할 때와 같다.
// 2026-12-03 사용자 결정: FR5 접속은 무조건 이 서버가 맺고, 끊으라고 할 때까지(__quit, fr5_client.py stop) 유지한다.
//     키팅이 끝나도 끄지 않는다 (실행마다 켜고 끄면 직전 접속이 안 풀려 서버가 못 켜지고(12-02 35번 중 4번),
//     그때 도구마다 따로 접속하며 중간에 '로봇 연결 실패' 가 났다). 실행 기록(runs/<실행>/fr5_log)은 지금처럼 실행마다 따로다:
//     요청마다 RunLogger::Configure 가 지금 열린 실행(runs/.fr5_current)을 다시 찾는다.
//     처음 쓰는 쪽(fr5_client.py, 터미널의 pose_tool 등: src/server_link.cpp)이 서버가 없으면 켠다.
// 하나만: 서버는 평생 <소켓>.lock 을 잡는다 (flock). 이미 잡혀 있으면 종료 코드 3 으로 끝난다. 살아 있는지도 이것으로 본다.
// 서버에 없는 도구(skewer_tool, insert_tool, servo_tool, packing_tool, pick_tool)에는 접속을 빌려준다:
//     그 도구의 RobotSession::Connect 가 __lend 를 보내면 <소켓>.lent 에 "pid 도구" 를 쓰고 서버가 끝난다
//     (2026-12-03 실측: SDK CloseRPC 뒤에도 상태 수신 연결이 프로세스에 남아, 같은 프로세스에서 접속을 닫고 다시 맺는 방식은 멈췄다).
//     그 도구가 끝나면 서버를 다시 켠다. 그 도구가 살아 있는 동안은 서버가 켜지지 않아(종료 코드 4), 키팅 등은 움직이지 않고
//     FR5_BUSY 로 멈춘다 (두 프로그램이 팔을 함께 움직이지 않게). 도구가 돌려주지 않고 죽어도 다음에 쓸 때 서버가 다시 켜진다.
// 접속은 프로세스마다 한 번만 맺는다: 처음 접속 실패(종료 코드 1)나 도중 끊김이면 서버가 끝나고, 쓰는 쪽이 새 프로세스로 다시 켠다.
//     FR5 웹 화면은 빌려줄 수 없다: 웹 화면을 쓸 때는 서버를 끈다.
//
// 프로토콜 (요청마다 새 연결, 한 번에 한 요청):
//   요청: 줄마다 "ENV 이름=값" (GLR_*, FR5_* 만) 과 "ARG 값" (첫 ARG 가 도구 이름), 마지막 줄 "END"
//   응답: 첫 줄 "EXIT <종료 코드>", 그 뒤는 도구가 stdout/stderr 에 쓴 내용
//   특수 도구 이름: __ping (살아 있으면 0 과 상태 한 줄: connected / disconnected),
//                   __lend <pid> <도구> (접속을 넘겨주고 끝남), __quit (접속을 닫고 끝냄)
//
// 상태 발행 (2026-12-03, 디지털 트윈): 접속해 있는 동안 <소켓>.state 로 실시간 상태(관절·TCP·그리퍼)를 한 줄 JSON 으로
//     계속 보낸다 (기본 20 Hz, FR5_STATE_HZ). 명령 소켓과 따로 도는 스레드라 이동 명령 중에도 끊기지 않는다.
//     받는 쪽: ros/fr5_bridge/fr5_joint_bridge.py → /fr5/joint_states, /fr5/gripper_position → Unity. 형식: src/state_stream.hpp.
//     서버가 끝나면(빌려주기 포함) 연결이 닫히고, 받는 쪽은 새 서버가 켜질 때까지 기다렸다 다시 붙는다 (서버를 켜지는 않는다).
//
// 실행: ./build/fr5_server [--socket /tmp/fr5_server_<uid>.sock]   (ros/manipulator 에서, .env 를 불러온 셸)
//       보통은 직접 켜지 않는다. 상태·끄기: python3 ros/vision/kitting/fr5_client.py status | stop
#include <fcntl.h>
#include <signal.h>
#include <sys/file.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

#include <algorithm>
#include <chrono>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <fstream>
#include <map>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#include "command_line.hpp"
#include "robot_session.hpp"
#include "run_logger.hpp"
#include "state_stream.hpp"

extern char** environ;

int pose_tool_main(int argc, char** argv);
int nudge_tool_main(int argc, char** argv);
int tray_pick_tool_main(int argc, char** argv);
int gripper_tool_main(int argc, char** argv);

namespace {

volatile sig_atomic_t g_stop = 0;
std::string g_socket_path;

void OnSignal(int) { g_stop = 1; }

// 서버를 켤 때의 GLR_*, FR5_* 환경 (요청마다 이 상태로 되돌린 뒤 요청의 값을 얹는다).
std::map<std::string, std::string> g_base_env;

bool IsToolVar(const std::string& name) { return name.rfind("GLR_", 0) == 0 || name.rfind("FR5_", 0) == 0; }

std::map<std::string, std::string> ToolVars() {
  std::map<std::string, std::string> out;
  for (char** e = environ; e && *e; ++e) {
    const std::string kv = *e;
    const size_t eq = kv.find('=');
    if (eq != std::string::npos && IsToolVar(kv.substr(0, eq))) out[kv.substr(0, eq)] = kv.substr(eq + 1);
  }
  return out;
}

struct Request {
  std::vector<std::string> env;   // "이름=값"
  std::vector<std::string> args;  // 첫 값 = 도구 이름
};

bool ReadRequest(int fd, Request& req) {
  std::string data;
  char buf[4096];
  while (data.find("\nEND\n") == std::string::npos && data.rfind("END\n", 0) != 0) {
    const ssize_t n = read(fd, buf, sizeof(buf));
    if (n <= 0) return false;
    data.append(buf, size_t(n));
    if (data.size() > (1 << 20)) return false;
  }
  std::istringstream in(data);
  std::string line;
  while (std::getline(in, line)) {
    if (line == "END") return !req.args.empty();
    if (line.rfind("ENV ", 0) == 0) req.env.push_back(line.substr(4));
    else if (line.rfind("ARG ", 0) == 0) req.args.push_back(line.substr(4));
  }
  return false;
}

void WriteAll(int fd, const std::string& s) {
  size_t off = 0;
  while (off < s.size()) {
    const ssize_t n = write(fd, s.data() + off, s.size() - off);
    if (n <= 0) return;
    off += size_t(n);
  }
}

// 요청한 환경으로 맞춘다. 먼저 GLR_*, FR5_* 를 서버를 켤 때 상태로 되돌린다: 앞 요청의 값(단계·재료·칸, 즉시 정지 파일,
// 실행 폴더 GLR_RUN_DIR 등)이 다음 요청에 남지 않게 (서버를 계속 켜 두므로 2026-12-03 에 모든 변수로 넓혔다).
void ApplyEnv(const Request& req) {
  for (const auto& [name, value] : ToolVars())
    if (!g_base_env.count(name)) unsetenv(name.c_str());
  for (const auto& [name, value] : g_base_env) setenv(name.c_str(), value.c_str(), 1);
  for (const std::string& kv : req.env) {
    const size_t eq = kv.find('=');
    if (eq == std::string::npos) continue;
    const std::string name = kv.substr(0, eq);
    if (name.rfind("GLR_", 0) != 0 && name.rfind("FR5_", 0) != 0) continue;
    if (name == "FR5_IP") continue;   // 접속은 서버가 이미 맺었다
    setenv(name.c_str(), kv.substr(eq + 1).c_str(), 1);
  }
}

int Dispatch(const std::string& tool, std::vector<char*>& argv) {
  const int argc = int(argv.size()) - 1;
  if (tool == "pose_tool") return pose_tool_main(argc, argv.data());
  if (tool == "nudge_tool") return nudge_tool_main(argc, argv.data());
  if (tool == "tray_pick_tool") return tray_pick_tool_main(argc, argv.data());
  if (tool == "gripper_tool") return gripper_tool_main(argc, argv.data());
  std::cerr << "[오류] 서버가 모르는 도구: " << tool << " (pose_tool, nudge_tool, tray_pick_tool, gripper_tool 만)\n";
  return 2;
}

// 도구 하나를 실행하고 (종료 코드, 출력) 을 돌려준다. 출력은 도구가 iostream 에 쓴 것을 모은다.
std::pair<int, std::string> RunTool(const Request& req) {
  ApplyEnv(req);
  fr5::RunLogger::Get().Configure(req.args.front());   // 실행 폴더와 기록의 tool 이름
  std::vector<std::string> args = req.args;
  std::vector<char*> argv;
  for (auto& a : args) argv.push_back(a.data());
  argv.push_back(nullptr);

  std::ostringstream captured;
  std::streambuf* old_out = std::cout.rdbuf(captured.rdbuf());
  std::streambuf* old_err = std::cerr.rdbuf(captured.rdbuf());
  int code = 2;
  try {
    code = Dispatch(req.args.front(), argv);
  } catch (const fr5::ToolExit& e) {
    code = e.code;
  } catch (const std::exception& e) {
    std::cerr << "[오류] " << e.what() << "\n";
    code = 2;
  }
  std::cout.flush();
  std::cerr.flush();
  std::cout.rdbuf(old_out);
  std::cerr.rdbuf(old_err);
  return {code, captured.str()};
}

bool ComOk(fr5::RobotSession& session) {
  int com = -1;
  return session.robot().GetSDKComState(&com) == 0 && com == 0;
}

// 실시간 상태 한 번 읽기 (상태 발행 스레드에서 부른다). GetRobotRealTimeState 는 SDK 가 받아 둔 상태를 복사할 뿐이라
// 명령 스레드의 이동 명령과 겹쳐도 된다 (실행 기록 Sampler 가 이동 중 같은 방식으로 읽어 왔다: src/run_logger.cpp).
bool ReadState(FRRobot& robot, fr5::StateSample* s) {
  int com = -1;
  if (robot.GetSDKComState(&com) != 0 || com != 0) return false;   // 끊겼으면 오래된 값을 보내지 않는다
  ROBOT_STATE_PKG pkg{};
  if (robot.GetRobotRealTimeState(&pkg) != 0) return false;
  s->t = std::chrono::duration<double>(std::chrono::system_clock::now().time_since_epoch()).count();
  for (int i = 0; i < 6; ++i) {
    s->joints_deg[i] = double(pkg.jt_cur_pos[i]);
    s->tcp[i] = double(pkg.tl_cur_pos[i]);
  }
  s->gripper_pos = int(pkg.gripper_position);
  const int g = int(pkg.gripper_motiondone);   // Sampler 와 같은 해석: 1 도착, 2 물체 잡음, 그 밖은 0
  s->gripper_state = (g == 1 || g == 2) ? g : 0;
  s->main_code = int(pkg.main_code);
  s->sub_code = int(pkg.sub_code);
  s->robot_state = int(pkg.robot_state);
  return true;
}

double StateRateHz() {
  const char* v = std::getenv("FR5_STATE_HZ");
  const double hz = v && *v ? std::atof(v) : 20.0;
  return hz > 0 && hz <= 100 ? hz : 20.0;
}

bool PidAlive(pid_t pid) { return pid > 0 && (kill(pid, 0) == 0 || errno == EPERM); }

std::string Now() {
  const std::time_t t = std::time(nullptr);
  char buf[32];
  std::strftime(buf, sizeof(buf), "%F %T", std::localtime(&t));
  return buf;
}

// 빌려 간 도구 표시 파일 (<소켓>.lent: "pid 도구"). 서버는 접속을 넘겨줄 때 이 파일을 쓰고 끝나며,
// 그 도구가 살아 있는 동안은 새 서버가 켜지지 않는다 (src/server_link.cpp, ros/vision/kitting/fr5_client.py 도 같은 규칙).
pid_t LentPid(const std::string& path, std::string* who) {
  std::ifstream in(path);
  long pid = 0;
  std::string name;
  if (!(in >> pid)) return 0;
  in >> name;
  if (who) *who = name;
  return pid_t(pid);
}

}  // namespace

int main(int argc, char** argv) {
  fr5::RobotSession::MarkServerProcess();   // 서버 자신은 접속을 넘겨받으려 하지 않는다
  fr5::CommandLine cli;
  const std::string default_sock = "/tmp/fr5_server_" + std::to_string(getuid()) + ".sock";
  cli.AddValue("ip", "로봇 컨트롤러 IP", "FR5_IP", "")
      .AddValue("socket", "로컬 소켓 경로", "FR5_SERVER_SOCK", default_sock)
      .AddFlag("help", "도움말");
  if (!cli.Parse(argc, argv)) {
    std::cerr << "[오류] " << cli.error() << "\n";
    return 2;
  }
  if (cli.Flag("help")) {
    std::cerr << "사용법: fr5_server [--socket 경로]\n" << cli.Help();
    return 0;
  }
  g_socket_path = cli.GetString("socket");

  // 하나만 켠다. 다른 프로세스가 살아 있는지 확인하느라 잠깐 공유 잠금을 잡을 수 있어 2 초 동안 다시 시도한다.
  const std::string lock_path = g_socket_path + ".lock", lent_path = g_socket_path + ".lent";
  const int lock_fd = open(lock_path.c_str(), O_RDWR | O_CREAT | O_CLOEXEC, 0644);
  bool locked = false;
  for (int i = 0; i < 20 && lock_fd >= 0 && !locked; ++i) {
    locked = flock(lock_fd, LOCK_EX | LOCK_NB) == 0;
    if (!locked) std::this_thread::sleep_for(std::chrono::milliseconds(100));
  }
  if (!locked) {
    std::cerr << Now() << " [알림] fr5_server 가 이미 켜져 있습니다 (" << lock_path << "). 이 서버는 끝냅니다.\n";
    return 3;
  }
  std::string lent_to;
  if (const pid_t lent = LentPid(lent_path, &lent_to); lent && PidAlive(lent)) {
    std::cerr << Now() << " [알림] FR5 접속을 " << lent_to << " (pid " << lent << ") 가 쓰는 중이라 켜지 않습니다 (FR5_BUSY).\n";
    return 4;
  }
  unlink(lent_path.c_str());   // 빌려 간 도구가 돌려주지 않고 끝났다
  g_base_env = ToolVars();

  struct sigaction sa{};
  sa.sa_handler = OnSignal;   // SA_RESTART 없음: accept 가 신호로 깨어나 끝낼 수 있다
  sigaction(SIGTERM, &sa, nullptr);
  sigaction(SIGINT, &sa, nullptr);
  signal(SIGPIPE, SIG_IGN);
  signal(SIGHUP, SIG_IGN);   // 켠 터미널이 닫혀도 남는다

  // 접속은 이 프로세스에서 한 번만 시도한다. 2026-12-03 실측: CloseRPC 뒤에도 상태 수신 연결(포트 20005)이 프로세스에 남고,
  // 같은 프로세스에서 다시 RPC 를 맺다가 멈췄다. 그래서 실패·끊김·빌려주기 때는 서버가 끝나고, 쓰는 쪽이 새 프로세스로 다시 켠다
  // (몇 번 다시 시도하는 것도 쓰는 쪽: fr5_client.ensure_server, server_link::EnsureServer).
  fr5::RobotSession session(cli.GetString("ip"));
  std::cout << Now() << " fr5_server 시작 (pid " << getpid() << ")" << std::endl;
  if (!session.Connect()) {
    std::cerr << Now() << " [오류] FR5 에 접속하지 못해 서버를 끝냅니다.\n";
    std::cerr.flush();
    std::_Exit(1);
  }

  const int srv = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
  sockaddr_un addr{};
  addr.sun_family = AF_UNIX;
  if (g_socket_path.size() >= sizeof(addr.sun_path)) {
    std::cerr << "[오류] 소켓 경로가 너무 깁니다: " << g_socket_path << "\n";
    session.Exit(2);
  }
  std::strncpy(addr.sun_path, g_socket_path.c_str(), sizeof(addr.sun_path) - 1);
  unlink(g_socket_path.c_str());   // 잠금을 잡았으니 남은 소켓은 죽은 서버의 것이다
  if (srv < 0 || bind(srv, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0 || listen(srv, 8) != 0) {
    std::cerr << "[오류] 소켓을 열지 못했습니다: " << g_socket_path << " (" << std::strerror(errno) << ")\n";
    session.Exit(1);
  }
  // 여기부터 도구 함수들이 새로 접속하지 않고 이 접속을 쓴다.
  fr5::RobotSession::UseShared(&session.robot());

  // 상태 발행: 못 열어도 서버(명령)는 계속한다 (트윈만 안 보인다).
  FRRobot& robot = session.robot();
  fr5::StateStream state(g_socket_path + ".state", StateRateHz(), [&robot](fr5::StateSample* s) { return ReadState(robot, s); });
  std::string state_error;
  if (state.Start(&state_error))
    std::cout << Now() << " 상태 발행: " << state.socket_path() << " (" << StateRateHz() << " Hz)" << std::endl;
  else
    std::cerr << Now() << " [경고] 상태 발행을 켜지 못했습니다 (디지털 트윈이 안 보임): " << state_error << std::endl;
  std::cout << Now() << " 접속됨. 준비됨: " << g_socket_path << std::endl;

  std::string why_end = "끝냄";
  while (!g_stop) {
    const int fd = accept4(srv, nullptr, nullptr, SOCK_CLOEXEC);
    if (fd < 0) continue;
    Request req;
    if (!ReadRequest(fd, req)) {
      close(fd);
      continue;
    }
    const std::string& tool = req.args.front();
    if (tool == "__ping") {
      WriteAll(fd, std::string("EXIT 0\n") + (ComOk(session) ? "connected" : "disconnected") + "\n");
      close(fd);
      continue;
    }
    if (tool == "__quit") {
      WriteAll(fd, "EXIT 0\n끝냄\n");
      close(fd);
      break;
    }
    if (tool == "__lend") {   // 서버에 없는 도구에 접속을 넘겨준다: 표시 파일을 쓰고 끝난다 (프로세스가 끝나야 연결이 확실히 닫힌다)
      const std::string pid = req.args.size() > 1 ? req.args[1] : "0", who = req.args.size() > 2 ? req.args[2] : "?";
      std::ofstream(lent_path) << pid << " " << who << "\n";
      WriteAll(fd, "EXIT 0\nlent\n");
      close(fd);
      why_end = "접속을 " + who + " (pid " + pid + ") 에 넘겨주고 끝냄 (그 도구가 끝나면 다시 켜진다)";
      break;
    }
    if (!ComOk(session)) {   // 끊겼다 (2026-11-29 하루에도 여러 번 RPC=-2): 이 프로세스에서 다시 맺지 않고 끝난다 → 다음 요청이 새 서버를 켠다
      WriteAll(fd, "EXIT 1\n[오류] 로봇 연결 실패 (서버의 접속이 끊김. 새 서버로 다시 접속합니다).\n");
      close(fd);
      why_end = "접속이 끊겨 끝냄";
      break;
    }
    // GLR_NO_RUNLOG=1 (라이브 화면이 0.5 초마다 자세를 읽음, kitting/arm_watch.py): 서버 기록에도 남기지 않는다 (한 시간에 수천 줄).
    const bool quiet = std::find(req.env.begin(), req.env.end(), "GLR_NO_RUNLOG=1") != req.env.end();
    if (!quiet) std::cout << Now() << " 명령: " << tool << (req.args.size() > 1 ? " " + req.args[1] : "") << std::endl;
    const auto [code, out] = RunTool(req);
    WriteAll(fd, "EXIT " + std::to_string(code) + "\n" + out);
    close(fd);
    if (!quiet || code != 0) std::cout << (quiet ? Now() + " 명령(조용히): " + tool + "\n" : std::string()) << "  종료 코드 " << code << std::endl;
  }

  state.Stop();   // 접속을 닫기 전에 상태 스레드를 멈춘다 (닫힌 접속을 읽지 않게)
  close(srv);
  unlink(g_socket_path.c_str());
  fr5::RobotSession::UseShared(nullptr);
  std::cout << Now() << " " << why_end << std::endl;
  session.Exit(0);   // 접속을 닫고 프로세스를 끝낸다 (잠금은 프로세스가 끝나며 풀린다)
}
