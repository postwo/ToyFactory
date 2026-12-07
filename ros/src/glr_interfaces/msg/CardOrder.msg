# perception/card_order. 카드 인식 결과 (꼬치 하나 = 주문 하나)
builtin_interfaces/Time stamp
string[] fruits             # 이번 주문 꼬치의 과일 (영어 ID, Detection.class_name 과 같음)
                            # 순서: 인덱스 0 = 막대기(손잡이) 쪽 재료, 인덱스가 커질수록 꼬치 끝 쪽.
                            # 꼬치에 꽂을 때 인덱스 0 부터 잡아서 꽂는다 (먼저 꽂은 재료가 막대기 쪽으로 간다).
float32 confidence          # 0~1. 카드를 확정하지 못하면 발행하지 않는다
# --- 2026-11-25 추가 (위 필드는 그대로, 이전 코드도 그대로 동작) ---
string card_id              # 카드 면 이름 (예: card_20_b, ros/vision/cards/card_orders.json 의 키). mock 은 mock_card_id 값
uint8 skewer                # fruits 가 카드의 어느 꼬치인지
uint8 SKEWER_UNKNOWN=0
uint8 SKEWER_FIRST=1        # 카드 번호 옆 꼬치 (사이클 1)
uint8 SKEWER_SECOND=2       # 다른 꼬치 (사이클 2)
string[] other_fruits       # 같은 카드의 나머지 꼬치 (fruits 와 같은 순서 규칙: 인덱스 0 = 막대기 쪽).
                            # 사이클 2 주문을 카드를 다시 읽지 않고 만들 때 쓴다. 모르면 빈 목록
string method               # 인식 방법: sift | color | mock
