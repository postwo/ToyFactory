# 카메라 기준 상대 3D (물체 3D - 카메라 기준 TCP 3D), 단위 m
string class_name           # 영어 ID: strawberry, watermelon, blueberry, dragonfruit, lemon, grape, orange, pineapple, kiwi, starfruit
float32 confidence
geometry_msgs/Point relative_position
geometry_msgs/Vector3 hole_axis   # 구멍 축 (없으면 0,0,0)
bool has_hole_axis                  # 구멍 축을 알 때 (TCP 자세가 필요해 지금은 false)
bool hole_visible                   # 위에서 구멍이 보이면 true (= 구멍이 위를 향함)
geometry_msgs/Point hole_position   # 구멍 중심, position 과 같은 기준·단위 [m] (hole_visible 일 때만 유효)
# YOLO 경로에서만 채운다 (색 검출 경로·mock 은 빈 문자열). class_name 은 최종 종류(영어 ID)다.
string yolo_class                   # YOLO 가 말한 종류
string color_class                  # 색으로 본 가장 가까운 종류
string color_status                 # ok | warn | corrected | uncertain (uncertain 이면 제어는 이 과일을 쓰지 않는다)
