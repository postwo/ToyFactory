builtin_interfaces/Time stamp

bool found
int8 marker_id                 # 스테이션 번호(1~3), 못 찾으면 -1
float32 x                      # 마커 기준 LIMO 위치, m (found=false면 NaN)
float32 y
float32 yaw                    # rad
float32 size_ratio             # 검출된 마커의 평균 변 길이 / 이미지 가로폭, 0~1 (found=false면 NaN).
                                # solvePnP 거리(y)는 근접 거리에서 부정확할 수 있어, 화면 내 마커
                                # 크기로 가까워짐을 판단하는 용도.
