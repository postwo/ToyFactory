// 도구 진입점. 보통 빌드에서는 main 이고, 상주 서버 빌드(FR5_SERVER_BUILD)에서는 <이름>_main 함수가 되어
// tools/fr5_server.cpp 가 같은 도구 코드를 접속 하나로 여러 번 부른다 (도구 동작·출력은 그대로).
#pragma once

#ifdef FR5_SERVER_BUILD
#define FR5_TOOL_MAIN(name) int name##_main(int argc, char** argv)
#else
#define FR5_TOOL_MAIN(name) int main(int argc, char** argv)
#endif
