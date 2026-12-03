// 상주 서버(tools/fr5_server.cpp)와 이야기하는 쪽 (도구 프로세스용). 2026-12-03 사용자 결정:
//   - FR5 접속은 무조건 fr5_server 하나가 맺고, 접속을 끊으라고 할 때까지(fr5_client.py stop) 유지한다.
//   - pose_tool, nudge_tool, tray_pick_tool, gripper_tool 을 터미널에서 실행해도 서버로 보낸다 (서버가 없으면 켠다).
//   - 서버에 없는 도구(skewer_tool, insert_tool, servo_tool, packing_tool, pick_tool)는 접속할 때 서버에게
//     접속을 잠시 넘겨받고(__lend), 끝나면 돌려준다(__return). 이 처리는 RobotSession::Connect 안에 있어 도구 코드는 그대로다.
// 서버가 살아 있는지는 서버가 평생 잡고 있는 잠금 파일(<소켓>.lock, flock)로 본다: 서버가 긴 동작을 하는 중에는
// 소켓 질의(__ping)가 동작이 끝날 때까지 기다리므로, 응답 시간으로 판단하면 살아 있는 서버를 죽었다고 보고 하나 더 켜게 된다.
// 환경 변수 FR5_NO_SERVER=1 이면 이 모두를 건너뛰고 예전처럼 도구가 직접 접속한다 (시험·고장 찾기용).
#pragma once

#include <string>
#include <vector>

namespace fr5::server_link {

std::string SocketPath();   // FR5_SERVER_SOCK 또는 /tmp/fr5_server_<uid>.sock
std::string LockPath();     // <소켓>.lock
std::string LogPath();      // FR5_SERVER_LOG 또는 /tmp/fr5_server_<uid>.log (서버를 켤 때 출력을 이어 쓴다)
std::string LentPath();     // <소켓>.lent: 접속을 빌려 간 도구 "pid 이름" (서버가 넘겨주며 쓰고 끝난다)
// 접속을 빌려 간 도구가 살아 있으면 그 pid (이름은 who 에). 없거나 이미 끝났으면 0.
int LentOwner(std::string* who);
bool Disabled();            // FR5_NO_SERVER=1

// 서버 프로세스가 살아 있는가 (잠금 파일을 누가 잡고 있는가).
bool ServerAlive();

struct Reply {
  bool sent = false;   // 서버와 주고받기를 마쳤다
  int code = 1;        // 서버가 돌려준 종료 코드
  std::string body;
};
// 요청 하나 (프로토콜은 tools/fr5_server.cpp 설명). env 는 "이름=값" (GLR_*, FR5_* 만 보낸다).
Reply Send(const std::vector<std::string>& args, const std::vector<std::string>& env);

// 이 프로세스 환경의 GLR_*, FR5_* 변수 ("이름=값").
std::vector<std::string> ToolEnv();

// 서버가 없으면 켠다 (분리된 프로세스: 이 도구가 끝나도 남는다). 준비되면 true. 실패하면 이유를 err 에.
bool EnsureServer(std::string* err);

// 서버에 있는 도구(pose_tool 등)의 main 앞에서 부른다. 서버로 보냈으면 true 와 종료 코드.
// false 면 이 프로세스에서 직접 실행한다 (FR5_NO_SERVER=1, 또는 --help 처럼 로봇이 필요 없는 경우).
bool ForwardIfServer(const char* tool, int argc, char** argv, int* exit_code);

// 서버에 없는 도구가 직접 접속하기 전에: 서버가 접속을 내려놓게 한다.
// 서버가 없으면 true (넘겨받을 것이 없음, lent=false). 서버가 넘겨주지 않으면 false 와 이유.
bool Borrow(const std::string& who, bool* lent, std::string* err);
// 다 쓴 뒤: 이 프로세스가 끝나면 서버를 다시 켠다 (프로세스가 끝나야 연결이 확실히 닫힌다).
// 돌려주지 않고 죽어도 다음에 쓰는 쪽(EnsureServer, fr5_client)이 표시 파일의 pid 가 사라진 것을 보고 서버를 켠다.
void GiveBack();

}  // namespace fr5::server_link
