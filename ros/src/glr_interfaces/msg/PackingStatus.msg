# 패킹(뚜껑 닫기) 진행 상태. FR5 패킹 도구(ros/manipulator/tools/packing_tool)가 발행한다.
#
# 판정 자체는 ros/manipulator/src/packing/packing_logic.hpp 가 한다. 이 메시지는 그 결과를
# 그대로 나르기만 하므로, 상태 이름을 바꿀 때는 그 헤더와 여기를 같은 PR 에서 함께 고친다.
#
# 숫자 칸은 아직 재지 못했을 때 NaN 이다. 0 으로 보내면 "틈 0 mm" 처럼 정상으로 보인다.

# phase
string ALIGN=ALIGN        # 뚜껑 정렬 (내려가기 전)
string DESCEND=DESCEND    # 하강하며 밀림 감시
string CLOSURE=CLOSURE    # 다 내려간 뒤 틈·기울기 판정

builtin_interfaces/Time stamp

string phase
# packing_logic 이 낸 상태 이름. 단계에 따라 다음 중 하나다.
#   ALIGN    ALIGNED, CORRECT, HOLD_ALIGNMENT, ...
#   DESCEND  LID_HELD, DESCENT_STEP, SEATED,
#            STOP_LID_SLIP, STOP_LID_LOST, STOP_LID_SKEW, STOP_LID_TILT, STOP_LID_STALLED,
#            ON_PATH, OFF_PATH_XY, OFF_PATH_HEIGHT, OFF_PATH_ANGLE, INVALID_POSE
#            손목 카메라(박스를 본다): BOX_HELD, BOX_HIDDEN,
#            STOP_BOX_SLIP, STOP_BOX_LOST, STOP_BOX_SKEW, STOP_BOX_TILT, STOP_BOX_STALLED,
#            STOP_TORQUE_STEP, STOP_TORQUE_TOTAL, STOP_TORQUE_UNREAD
#   CLOSURE  KIT_READY, RETRY_CLOSURE, PACK_FAILED, HOLD_CLOSURE_CHECK
string state
# 밀림 감시가 정지로 걸렸나. 한 번 걸리면 reset 전까지 유지된다.
bool stopped

# CLOSURE 판정에 쓰는 값. 기준은 틈 5 mm, 기울기 4° (packing_logic.cpp assess_closure)
float64 gap_mm
float64 tilt_deg

# DESCEND 중에 보는 값
float64 descended_mm      # 이번 동작에서 내려온 거리
float64 travel_px         # 뚜껑 스티커가 기준 프레임에서 움직인 거리 (고정 카메라만, 손목은 NaN)
float64 skew_px           # 좌우 스티커가 기대 이동에서 어긋난 차이 (FollowMonitor)
float64 follow_ratio      # 실제 이동 / 기대 이동 (FollowMonitor)
