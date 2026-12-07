"""영상 처리 공통 상수·보조 함수. 색 검출(color_detector)과 색 검증(fruit_color)이 함께 쓴다."""

BASE_WIDTH = 848  # 색·크기 임곗값(px)은 폭 848 기준이다. 더 큰 사진에서는 그만큼 키운다.


def odd(n: float) -> int:
    """커널 크기로 쓸 수 있게 1 이상의 홀수로 맞춘다."""
    n = max(1, int(round(n)))
    return n if n % 2 else n + 1
