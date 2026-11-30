"""카드 인식 노드의 ROS 와 무관한 부분 (시험하기 쉽게 분리).

- find_cards_dir: card_id.py 가 있는 폴더 찾기
- confidence: 인식 결과(CardResult) → 0~1 신뢰도
- Vote: 여러 프레임의 결과를 모아 같은 카드가 need 번 나오면 확정
- order_fields: 카드 결과 + 꼬치 번호 → CardOrder 필드 값
- card_page_json: 카드 결과 → Unity 가 받는 JSON (/perception/card_page)
- create_order: 메인 서버에 주문 생성 (HTTP)
"""
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

# confidence: 확정 기준에 딱 걸리면 0.5, 여유가 이 비율 이상이면 1.0 (그 사이는 선형).
# 기준값은 card_id.py 의 MIN_MARGIN(1.5), COLOR_MIN_RATIO(1.3) 와 같다.
SIFT_RATIO_FULL = 3.0    # SIFT: 1등/2등 inlier 비율
COLOR_RATIO_FULL = 2.0   # 색 대조: 2등/1등 색 거리 비율 (2026-11-25 D435 시험에서 정답은 1.56~2.31)


def find_cards_dir(param: str) -> Path | None:
    """card_id.py·card_orders.json·refs/ 가 있는 폴더. 파라미터 → GLR_CARDS_DIR → 소스 트리 순으로 찾는다."""
    cands = [Path(param)] if param else []
    if os.environ.get('GLR_CARDS_DIR'):
        cands.append(Path(os.environ['GLR_CARDS_DIR']))
    for parent in Path(__file__).resolve().parents:
        cands += [parent / 'ros' / 'vision' / 'cards', parent / 'vision' / 'cards']
    for c in cands:
        if (c / 'card_id.py').is_file():
            return c
    return None


def _ramp(ratio: float, at_threshold: float, full: float) -> float:
    if full <= at_threshold:
        return 1.0
    return float(min(1.0, max(0.5, 0.5 + 0.5 * (ratio - at_threshold) / (full - at_threshold))))


def confidence(result, min_margin: float, color_min_ratio: float) -> float:
    """확정된 CardResult → 0~1. 확정 못 했으면 0."""
    if not result.confident:
        return 0.0
    if result.method == 'color':
        return _ramp(result.color_ratio, color_min_ratio, COLOR_RATIO_FULL)
    ratio = result.inliers / max(result.runner_up_inliers, 1)
    return _ramp(ratio, min_margin, SIFT_RATIO_FULL)


class Vote:
    """프레임마다 결과를 넣는다. 같은 카드가 need 번 확정되면 done. 다른 카드가 하나라도 확정되면 conflict."""

    def __init__(self, need: int) -> None:
        self.need = need
        self.counts: dict[str, int] = {}
        self.best = {}          # 카드 → 가장 신뢰도 높은 결과 (결과, 신뢰도)
        self.frames = 0

    def add(self, result, conf: float) -> None:
        self.frames += 1
        if not result.confident:
            return
        self.counts[result.card] = self.counts.get(result.card, 0) + 1
        if result.card not in self.best or conf > self.best[result.card][1]:
            self.best[result.card] = (result, conf)

    @property
    def conflict(self) -> bool:
        return len(self.counts) > 1

    @property
    def done(self) -> bool:
        return not self.conflict and any(n >= self.need for n in self.counts.values())

    def winner(self):
        """(결과, 신뢰도). done 일 때만 부른다."""
        card = max(self.counts, key=self.counts.get)
        return self.best[card]


def order_fields(result, skewer: int) -> dict:
    """CardOrder 필드. skewer 1 = 번호 옆 꼬치(first), 2 = 다른 꼬치(second).

    card_orders.json 과 CardOrder.fruits 는 같은 규칙 (인덱스 0 = 막대기 쪽, 0 부터 꽂는다) 이라 뒤집지 않는다.
    """
    if skewer not in (1, 2):
        raise ValueError(f'skewer 는 1 또는 2 (받은 값 {skewer})')
    first, second = list(result.first), list(result.second)
    fruits, other = (first, second) if skewer == 1 else (second, first)
    return {'card_id': result.card, 'skewer': skewer, 'fruits': fruits, 'other_fruits': other,
            'method': result.method}


def card_page_json(info: dict, stamp_s: float) -> str:
    """/perception/card_page (std_msgs/String) 의 JSON. Unity 가 card_id 로 맞는 카드를 보여준다.

    card_id 는 card_orders.json 의 키 그대로 (예: card_20_b). 재료 순서는 /perception/card_order 에 있으니 넣지 않는다.
    """
    return json.dumps({'card_id': info['card_id'], 'skewer': int(info['skewer']),
                       'confidence': float(info['confidence']), 'stamp': round(stamp_s, 3)}, ensure_ascii=False)


def create_order(base_url: str, fruits: list[str], timeout_s: float = 3.0) -> dict:
    """메인 서버 POST /orders. 과일 순서를 직접 넣는다 (최신 카드 캐시를 쓰지 않아 다른 카드와 섞일 일이 없다).

    성공하면 주문 dict, 실패하면 RuntimeError (메시지에 HTTP 코드와 서버 설명).
    """
    body = json.dumps({'fruits': fruits, 'source': 'card'}).encode('utf-8')
    req = urllib.request.Request(base_url.rstrip('/') + '/orders', data=body, method='POST',
                                 headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            return json.loads(r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        detail = e.read().decode('utf-8', 'replace')
        raise RuntimeError(f'주문 생성 실패 HTTP {e.code}: {detail}') from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise RuntimeError(f'메인 서버 연결 실패 ({base_url}): {e}') from e
