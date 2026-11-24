# perception/detections. stamp 는 영상 캡처 시각 (오래되면 제어는 쓰지 않는다)
builtin_interfaces/Time stamp
string frame_id                     # 좌표 축 기준 (카메라 광학 프레임: x 오른쪽, y 아래, z 앞)
bool tcp_relative                   # true 면 position 이 '물체 − TCP'(카메라 축), false 면 카메라 원점 기준
Detection[] detections
