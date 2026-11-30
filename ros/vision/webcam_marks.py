"""아래에서 올려다본 웹캠 화면에 표시할 점을 찾는다: 꼬챙이 막대 끝, 과일 구멍 중심.

보기 전용이다. 영역·색 기준은 2026-11-29 카메라 배치에서 정했고, 카메라를 옮기면 RODS 를 다시 맞춘다.
"""
import cv2
import numpy as np

# 이름: (막대 끝을 찾는 영역 x0, x1, y0, y1), 몸통이 뻗는 x 방향
RODS = {"1": ((0, 270, 160, 310), -1), "2": ((1080, 1280, 0, 140), 1)}
HOLE_REACH_PX = 300                  # 막대 끝에서 이 거리 안의 구멍만 표시한다
HOLE_RADIUS_PX = (20.0, 55.0)        # 지름 12 mm 구멍, 약 6 px/mm
LOCK_FRAMES = 10                     # 이만큼 같은 자리면 막대 끝으로 기억한다
SAME_PX = 6.0
RED, GREEN = (0, 0, 255), (0, 255, 0)


def find_tip(hsv, box, body_sign):
    """나무색 덩어리에서 막대 끝과 축 방향을 구한다. 없으면 None."""
    x0, x1, y0, y1 = box
    part = hsv[y0:y1, x0:x1]
    wood = ((part[..., 0] >= 8) & (part[..., 0] <= 32) & (part[..., 1] > 20) & (part[..., 2] > 70)).astype(np.uint8)
    wood = cv2.morphologyEx(wood, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(wood)
    if count < 2:
        return None
    largest = max(range(1, count), key=lambda i: stats[i, cv2.CC_STAT_AREA])
    vs, us = np.nonzero(labels == largest)
    if len(us) < 800:
        return None
    points = np.column_stack([us + x0, vs + y0]).astype(float)
    mean = points.mean(0)
    axis = np.linalg.svd(points - mean, full_matrices=False)[2][0]
    if abs(axis[0]) < 0.85:          # 막대는 화면에서 거의 가로다. 아니면 과일에 가려 잘못 잡은 것
        return None
    if axis[0] * body_sign < 0:
        axis = -axis
    normal = np.array([-axis[1], axis[0]])
    along, side = (points - mean) @ axis, (points - mean) @ normal
    width = np.percentile(side, 98) - np.percentile(side, 2)
    end = np.percentile(along, 0.5)
    middle = np.median(side[along < end + width])
    return mean + axis * (end + width * 0.25) + normal * middle, axis


def _hole_masks(hsv):
    """구멍 후보를 뽑는 이진 영상 (mask, 밝기 대비 최소값)."""
    hue, saturation, value = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    # 밝은 과일: 구멍이 주변보다 어둡다
    for level in range(60, 181, 12):
        yield (value < level).astype(np.uint8), 20.0
    # 짙은 색 과일(딸기의 초록 면): 밝기는 비슷하고, 안쪽 나무가 어두운 갈색으로 보인다
    brown = (((hue <= 25) | (hue >= 160)) & (value < 135) & (saturation > 35)).astype(np.uint8)
    yield cv2.morphologyEx(brown, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)), -255.0


def find_holes(hsv, centers):
    """centers 근처에서 과일(색 있는 것, 흰 것)에 둘러싸인 둥근 구멍 [(u, v, r)]. 막대가 조금 가린 것도 받는다."""
    saturation, value = hsv[..., 1], hsv[..., 2]
    height, width = value.shape
    low, high = HOLE_RADIUS_PX
    found = []
    for mask, min_contrast in _hole_masks(hsv):
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            area = cv2.contourArea(contour)
            if not 0.7 * np.pi * low ** 2 <= area <= np.pi * high ** 2:
                continue
            hull = cv2.convexHull(contour)
            # 원 모양 판정은 볼록 껍질로 한다. 막대가 가린 자국이 중심을 밀지 않게
            if area < 0.82 * cv2.contourArea(hull) or 4 * np.pi * cv2.contourArea(hull) / cv2.arcLength(hull, True) ** 2 < 0.82:
                continue
            (u, v), radius = cv2.minEnclosingCircle(hull)
            if not low <= radius <= high or cv2.contourArea(hull) < 0.7 * np.pi * radius ** 2:
                continue
            if not any(np.hypot(u - c[0], v - c[1]) <= HOLE_REACH_PX for c in centers):
                continue
            reach = int(radius * 1.5) + 1
            x0, y0 = max(0, int(u) - reach), max(0, int(v) - reach)
            x1, y1 = min(width, int(u) + reach), min(height, int(v) + reach)
            ys, xs = np.mgrid[y0:y1, x0:x1]
            distance = np.hypot(xs - u, ys - v)
            inside, ring = distance < radius * 0.6, (distance > radius * 1.1) & (distance < radius * 1.4)
            if not inside.any() or not ring.any():
                continue
            patch_v, patch_s, patch_m = value[y0:y1, x0:x1], saturation[y0:y1, x0:x1], mask[y0:y1, x0:x1]
            contrast = np.median(patch_v[ring]) - np.median(patch_v[inside])
            colored = np.mean((patch_s[ring] > 45) & (patch_v[ring] > 60) & (patch_m[ring] == 0))
            filled = np.mean(patch_m[inside])
            # 흰 과일(용과): 색이 없으므로 둘레가 거의 전부 밝은 흰색이고 대비가 커야 한다
            white = np.mean((patch_s[ring] <= 45) & (patch_v[ring] > 140))
            on_white = white > 0.92 and contrast > 55
            if on_white:
                colored = white
            if (on_white or (contrast > min_contrast and colored > 0.65)) and filled > 0.8:
                found.append((float(u), float(v), float(radius), float(colored * filled)))
    holes = []
    for hole in sorted(found, key=lambda h: -h[3]):
        if all(np.hypot(hole[0] - k[0], hole[1] - k[1]) > high for k in holes):
            holes.append(hole[:3])
    return holes


class Marker:
    """프레임마다 막대 끝과 구멍을 찾아 그린다.

    과일이 막대 끝을 가리면 검출이 틀리므로, 한 번 안정되게 잡은 끝 위치를 기억해 둔다.
    기억한 값을 쓸 때는 속이 빈 원으로 그린다.
    """

    def __init__(self):
        self._tips = {}      # 이름: 기억한 (끝, 축)
        self._seen = {}      # 이름: (최근 위치, 연속 횟수)

    def _update_tip(self, name, found, holes):
        """지금 쓸 (끝, 축, 이번 프레임에서 본 값인가) 또는 None."""
        locked = self._tips.get(name)
        if found is not None:
            last, count = self._seen.get(name, (found[0], 0))
            count = count + 1 if np.linalg.norm(found[0] - last) < SAME_PX else 1
            self._seen[name] = (found[0], count)
            if locked is not None and np.linalg.norm(found[0] - locked[0]) < SAME_PX:
                return found[0], found[1], True
            covered = any(np.hypot(h[0] - found[0][0], h[1] - found[0][1]) < 150 for h in holes)
            # 처음이거나, 가린 것이 없는데 오래 다른 자리면(카메라·막대 이동) 새로 기억한다
            if count >= (LOCK_FRAMES if locked is None else LOCK_FRAMES * 6) and not covered:
                self._tips[name] = found
                return found[0], found[1], True
        if locked is not None:
            return locked[0], locked[1], False
        return None if found is None else (found[0], found[1], True)

    def draw(self, frame):
        """표시를 그린 복사본을 돌려준다. frame 은 바꾸지 않는다."""
        shown = frame.copy()
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        found = {name: find_tip(hsv, box, sign) for name, (box, sign) in RODS.items()}
        centers = [self._tips[n][0] if n in self._tips else
                   ((box[0] + box[1]) / 2, (box[2] + box[3]) / 2) for n, (box, _) in RODS.items()]
        holes = find_holes(hsv, centers)
        for name in RODS:
            tip = self._update_tip(name, found[name], holes)
            if tip is None:
                continue
            point, axis, live = tip
            cv2.line(shown, tuple((point - axis * 120).astype(int)), tuple((point + axis * 110).astype(int)),
                     GREEN, 1, cv2.LINE_AA)
            cv2.circle(shown, tuple(point.astype(int)), 6, RED, -1 if live else 2, cv2.LINE_AA)
            cv2.putText(shown, name, (int(point[0]) - 10, int(point[1]) + 60), 0, 1.0, RED, 2, cv2.LINE_AA)
        for u, v, radius in holes:
            center = (int(u), int(v))
            cv2.circle(shown, center, int(radius), (0, 255, 255), 1, cv2.LINE_AA)
            cv2.circle(shown, center, 6, RED, -1, cv2.LINE_AA)
        return shown
