// FR5 상주 서버: 컨트롤러에 한 번만 접속해 두고, 로컬 소켓으로 받은 도구 명령을 같은 접속으로 실행한다.
//
// 왜: SDK 의 RPC 접속이 한 번에 약 4 초 걸린다 (RPC 안에서 2 초 대기 + 끊을 때 0.5 초 이상). 키팅은 재료 하나에
//     도구를 10~15 번 부르므로 접속만으로 1 분 가까이 걸렸다 (2026-11-29 실측).
// 어떻게: pose_tool, nudge_tool, tray_pick_tool, gripper_tool 의 코드를 그대로 이 실행 파일에 넣고
//     (FR5_SERVER_BUILD 에서 각 도구의 main 이 <이름>_main 이 된다. src/tool_main.hpp), 명령마다 그 함수를 부른다.
//     RobotSession 은 서버가 맺은 접속을 쓰고(UseShared), 도구의 Exit 는 프로세스 대신 종료 코드만 돌려준다.
//     그래서 도구 동작과 출력, 실행 로그(events/samples)는 도구를 따로 실행할 때와 같다.
// 주의: 로봇은 한 곳에서만 접속할 수 있다. 서버가 켜져 있는 동안 도구를 따로 실행하면 접속에 실패한다
//     (키팅 Python 쪽은 FR5_SERVER_SOCK 이 있으면 서버로 보낸다: ros/vision/kitting/fr5_client.py).
//
// 프로토콜 (요청마다 새 연결, 한 번에 한 요청):
//   요청: 줄마다 "ENV 이름=값" (GLR_*, FR5_* 만) 과 "ARG 값" (첫 ARG 가 도구 이름), 마지막 줄 "END"
//   응답: 첫 줄 "EXIT <종료 코드>", 그 뒤는 도구가 stdout/stderr 에 쓴 내용
//   특수 도구 이름: __ping (살아 있는지), __quit (접속을 닫고 끝냄)
//
// 실행: ./build/fr5_server [--socket /tmp/fr5_server_<uid>.sock]   (ros/manipulator 에서, .env 를 불러온 셸)
//       보통은 ros/vision/kitting/run_kitting.py 가 시작할 때 켜고 끝날 때 끈다.
#include <signal.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

#include <cstdlib>
#include <cstring>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#include "command_line.hpp"
#include "robot_session.hpp"
#include "run_logger.hpp"

int pose_tool_main(int argc, char** argv);
int nudge_tool_main(int argc, char** argv);
int tray_pick_tool_main(int argc, char** argv);
int gripper_tool_main(int argc, char** argv);

namespace {

volatile sig_atomic_t g_stop = 0;
std::string g_socket_path;

void OnSignal(int) { g_stop = 1; }

const char* const kStepVars[] = {"GLR_STEP", "GLR_ITEM", "GLR_SLOT", "GLR_ATTEMPT"};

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

// 요청한 단계 정보로 환경을 맞춘다. 단계 변수는 요청에 없으면 지운다 (앞 요청의 값이 남지 않게).
void ApplyEnv(const Request& req) {
  for (const char* v : kStepVars) unsetenv(v);
  unsetenv("FR5_PAUSE_FILE");   // 즉시 정지를 켠 실행의 요청에만 적용한다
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

}  // namespace

int main(int argc, char** argv) {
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

  fr5::RobotSession session(cli.GetString("ip"));
  if (!session.Connect()) return 1;

  const int srv = socket(AF_UNIX, SOCK_STREAM, 0);
  sockaddr_un addr{};
  addr.sun_family = AF_UNIX;
  if (g_socket_path.size() >= sizeof(addr.sun_path)) {
    std::cerr << "[오류] 소켓 경로가 너무 깁니다: " << g_socket_path << "\n";
    session.Exit(2);
  }
  std::strncpy(addr.sun_path, g_socket_path.c_str(), sizeof(addr.sun_path) - 1);
  unlink(g_socket_path.c_str());
  if (srv < 0 || bind(srv, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0 || listen(srv, 4) != 0) {
    std::cerr << "[오류] 소켓을 열지 못했습니다: " << g_socket_path << " (" << std::strerror(errno) << ")\n";
    session.Exit(1);
  }
  struct sigaction sa{};
  sa.sa_handler = OnSignal;   // SA_RESTART 없음: accept 가 신호로 깨어나 끝낼 수 있다
  sigaction(SIGTERM, &sa, nullptr);
  sigaction(SIGINT, &sa, nullptr);
  signal(SIGPIPE, SIG_IGN);

  // 여기부터 도구 함수들이 새로 접속하지 않고 이 접속을 쓴다.
  fr5::RobotSession::UseShared(&session.robot());
  std::cout << "준비됨: " << g_socket_path << std::endl;

  while (!g_stop) {
    const int fd = accept(srv, nullptr, nullptr);
    if (fd < 0) continue;
    Request req;
    if (!ReadRequest(fd, req)) {
      close(fd);
      continue;
    }
    const std::string& tool = req.args.front();
    if (tool == "__ping") {
      WriteAll(fd, ComOk(session) ? "EXIT 0\nok\n" : "EXIT 1\n통신 상태 나쁨\n");
      close(fd);
      continue;
    }
    if (tool == "__quit") {
      WriteAll(fd, "EXIT 0\n끝냄\n");
      close(fd);
      break;
    }
    std::string head;
    if (!ComOk(session)) {   // 끊겼으면 다시 맺는다 (2026-11-29 하루에도 여러 번 RPC=-2)
      fr5::RobotSession::UseShared(nullptr);
      const bool ok = session.Reconnect();
      fr5::RobotSession::UseShared(&session.robot());
      if (!ok) {
        WriteAll(fd, "EXIT 1\n[오류] 로봇 연결 실패 (서버 다시 접속 실패).\n");
        close(fd);
        continue;
      }
      head = "[연결] 서버가 다시 접속했습니다.\n";
    }
    std::cout << "명령: " << tool << (req.args.size() > 1 ? " " + req.args[1] : "") << std::endl;
    const auto [code, out] = RunTool(req);
    WriteAll(fd, "EXIT " + std::to_string(code) + "\n" + head + out);
    close(fd);
    std::cout << "  종료 코드 " << code << std::endl;
  }

  close(srv);
  unlink(g_socket_path.c_str());
  fr5::RobotSession::UseShared(nullptr);
  std::cout << "끝냄" << std::endl;
  session.Exit(0);
}
