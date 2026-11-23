# 1Hz heartbeat. /health/<name> 로 발행한다.
builtin_interfaces/Time stamp
string node_name            # main_server | camera_server | control
string instance_id          # 프로세스마다 고유값 (메인 서버 중복 실행 감지용)
uint8 status                # 0 OK, 1 DEGRADED, 2 ERROR
uint8 STATUS_OK=0
uint8 STATUS_DEGRADED=1
uint8 STATUS_ERROR=2
bool mock                   # true 면 가짜 데이터로 동작 중
float32 rate_hz             # 주 처리 주기 (카메라: 추론 FPS)
float32 latency_ms          # 입력→출력 지연 (카메라: 프레임 수신→발행)
string detail               # 사람이 읽는 한 줄 설명
