"""화면 표시 (OpenCV는 한글을 못 그려서 영어로 표시)."""
import cv2

from .detector import HAND_CONNECTIONS

WHITE = (255, 255, 255)
YELLOW = (0, 255, 255)
GREEN = (0, 255, 0)
RED = (0, 0, 255)


class Overlay:
    def __init__(self, line_height=25, background_alpha=0.55):
        self.line_height = line_height
        self.background_alpha = background_alpha

    def hand(self, frame, hand):
        if hand is None:
            return
        h, w = frame.shape[:2]
        pts = [(int(x * w), int(y * h)) for x, y, _ in hand.landmarks]
        for a, b in HAND_CONNECTIONS:
            cv2.line(frame, pts[a], pts[b], GREEN, 2)
        for p in pts:
            cv2.circle(frame, p, 3, RED, -1)

    def text(self, frame, text, row, color=WHITE, scale=0.6):
        """반투명 검은 띠 위에 글씨를 씀 (테두리 방식은 작은 글씨에서 글자끼리 번져 겹쳐 보임)."""
        font, thickness = cv2.FONT_HERSHEY_SIMPLEX, 1
        (w, h), base = cv2.getTextSize(text, font, scale, thickness)
        x, y = 10, 25 + row * self.line_height
        x0, y0 = max(x - 4, 0), max(y - h - 4, 0)
        x1, y1 = min(x + w + 4, frame.shape[1]), min(y + base + 2, frame.shape[0])
        if x1 > x0 and y1 > y0:
            roi = frame[y0:y1, x0:x1]
            roi[:] = (roi * (1 - self.background_alpha)).astype(roi.dtype)
        cv2.putText(frame, text, (x, y), font, scale, color, thickness, cv2.LINE_AA)


class Window:
    """cv2 창과 키 입력."""

    def __init__(self, name):
        self.name = name
        # 툴바 없이 원본 크기 그대로 표시 (툴바가 있으면 이미지를 창에 맞춰 줄여 글씨가 뭉개짐)
        cv2.namedWindow(name, cv2.WINDOW_AUTOSIZE | cv2.WINDOW_GUI_NORMAL)

    def show(self, frame):
        """화면을 갱신하고 눌린 키를 돌려줌. 창의 X 버튼을 누르면 'q'."""
        cv2.imshow(self.name, frame)
        key = cv2.waitKey(1) & 0xFF
        try:
            if cv2.getWindowProperty(self.name, cv2.WND_PROP_VISIBLE) < 1:
                return "q"
        except cv2.error:
            return "q"
        return chr(key) if key < 128 else ""

    def close(self):
        try:
            cv2.destroyWindow(self.name)
        except cv2.error:
            pass  # 이미 닫힌 창

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
