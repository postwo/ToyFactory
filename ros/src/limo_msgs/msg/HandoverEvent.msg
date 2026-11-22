uint8 HANDED_OVER=0
uint8 CANCELLED=1

builtin_interfaces/Time stamp
uint8 event             # HANDED_OVER: 박스를 LIMO 적재함에 올려 전달 완료. CANCELLED: 전달 취소
string cancel_reason    # NO_OBJECT, OUT_OF_ZONE, TIMEOUT, NOT_READY (event=CANCELLED일 때만 의미 있음)
