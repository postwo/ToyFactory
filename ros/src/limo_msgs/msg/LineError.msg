builtin_interfaces/Time stamp

bool found                     # 이 프레임에서 라인을 찾았는지
float32 error                  # 화면 중앙 기준 라인 위치, -1(왼쪽 끝) ~ 1(오른쪽 끝). found=false면 0
float32 fail_ratio             # 최근 1초 동안 라인을 못 찾은 프레임 비율, 0~1
