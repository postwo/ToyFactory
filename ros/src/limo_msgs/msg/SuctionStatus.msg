uint8 IDLE=0
uint8 BUSY=1
uint8 DONE=2
uint8 FAILED=3

uint8 MOVEIT=0
uint8 RL=1

builtin_interfaces/Time stamp
string request_id
uint8 status             # IDLE/BUSY/DONE/FAILED
string step               # LID_OFF, PICK_BOX, POUR, PLACE_BOX, LID_ON, HOME
uint8 planner             # MOVEIT/RL
float32 vacuum_kpa        # 현재 진공 압력
string fail_reason        # SUCTION_LOST, PLAN_FAILED, TIMEOUT
float32 pick_error_m      # 목표 흡착점과 실제 흡착 위치 거리, 모르면 NaN
