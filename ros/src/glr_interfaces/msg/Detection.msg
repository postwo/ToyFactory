# 카메라 기준 상대 3D (물체 3D - 카메라 기준 TCP 3D), 단위 m
string class_name           # apple, orange, ... box, lid
float32 confidence
geometry_msgs/Point relative_position
geometry_msgs/Vector3 hole_axis   # 구멍 축 (없으면 0,0,0)
bool has_hole_axis
