"""카메라 영상에서 과일 모형 10개가 어디 있는지(로봇 기준 x, y 미터) 찾는다.

방법
  1) 종류 구분: 모형을 만든 원본 컷아웃 사진(fruit_pieces_hq.zip)의 색(색조·채도) 분포를 과일마다 기억해 두고,
     영상에서 그 색 분포와 닮은 덩어리(blob)를 과일마다 하나씩 찾는다.
  2) 위치 변환: 보정(캘리브레이션)으로 구한 호모그래피로 영상 좌표를 바닥 좌표(로봇 기준 x, y 미터)로 바꾼다.
  결과는 skewer_card.py 의 --positions 형식({"strawberry": [x, y], ...}) 그대로다.

사용법
  python3 fruit_locator.py --selftest                  # MuJoCo 가상 카메라 영상으로 인식 정확도 점검 (카메라 필요 없음)
  python3 fruit_locator.py --calibrate pts.json        # 보정 파일(camera_calib.json) 만들기 (아래 형식)
  python3 fruit_locator.py 사진.png --calib camera_calib.json            # 사진에서 과일 위치 찾기 → 표 출력
  python3 fruit_locator.py 사진.png --calib camera_calib.json --out pos.json --show   # pos.json 저장, 결과 그림 확인
  python3 skewer_card.py card_07 --fruit-image 사진.png --calib camera_calib.json    # 위치 인식 → 5개 꿰기까지 한 번에

pts.json 형식 (보정용 대응점: 바닥 위 점 4개 이상, 같은 점의 영상 좌표와 로봇 기준 좌표)
  {"pixels": [[u, v], ...], "world": [[x, y], ...], "roi_world": [[x0, y0], [x1, y1]]}     # roi_world 는 선택
  - 대응점은 모형 몸통 중간 높이(약 1.7cm)쯤의 평면에서 재는 것이 좋다. 바닥에서 재면 모형 높이만큼 오차가 생긴다.
  - 점은 작업 영역을 넓게 덮도록 흩어 놓을수록 정확하다. (예: 영역의 네 모서리 + 가운데)
  - roi_world 를 주면 그 사각형 밖(로봇 팔, 꼬챙이 받침대 등)은 무시한다.

한계 (중요)
  - 이 PC 에는 카메라가 없어 실제 카메라 영상은 시험하지 못했다. 정확도는 MuJoCo 가상 카메라로만 쟀다 (--selftest).
  - 색으로 구분하므로 조명이 크게 바뀌거나 배경색이 과일과 비슷하면 틀린다. 특히 흰 과자(cracker)는 흰 바닥에서는 못 찾는다.
    과일이 잘 보이는 어두운 단색 매트 바닥을 권한다.
  - 과일의 방향(회전각) 추정은 아직 쓸 수 없다 (poses() 는 실험적이며 가상 카메라 시험에서 부정확했다). 위치(x, y)만 믿을 것.
  - 로봇 팔이 시야를 가리면 안 된다. 촬영할 때는 팔을 시야 밖으로 빼 둘 것.
  - 로봇이 집으려면 위치가 수 mm 안에 맞아야 한다. 호모그래피 한 장으로 얻는 위치는 보정 품질에 크게 좌우된다 (--selftest 에서 오차 확인).
"""
import argparse
import json
import os
import sys
from dataclasses import dataclass

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
H_BINS, S_BINS = 30, 32          # 색조·채도 히스토그램 칸 수
BLUR = 5                          # 역투영 결과 흐림 (잡티 제거)


@dataclass
class Detection:
    name: str
    centroid: tuple               # 덩어리 무게중심 (u, v) 픽셀
    bottom: tuple                 # 덩어리 아래쪽 가운데 (u, v) 픽셀
    area: float                   # 픽셀 수
    score: float                  # 색 일치도 (0~255)
    pts: object = None            # 덩어리에 속한 픽셀 좌표 (N, 2) — 방향 추정에 사용


class Calibration:
    """영상 좌표(픽셀) → 바닥 좌표(로봇 기준 x, y 미터) 호모그래피."""

    def __init__(self, H, roi_world=None, rms=None, offsets=None):
        self.H, self.roi_world, self.rms = np.asarray(H, np.float64), roi_world, rms
        self.offsets = {k: tuple(v) for k, v in (offsets or {}).items()}   # 과일별 치우침 {이름: (dx, dy)} 미터. 위치에서 뺀다

    @classmethod
    def fit(cls, pixels, world, roi_world=None):
        pixels, world = np.float32(pixels), np.float32(world)
        if len(pixels) < 4 or len(pixels) != len(world):
            raise ValueError("대응점이 4개 이상, 같은 개수여야 합니다.")
        H, _ = cv2.findHomography(pixels, world, 0)          # 최소제곱 (점이 4개여도 됨)
        if H is None:
            raise ValueError("호모그래피를 구하지 못했습니다. 점이 한 직선 위에 있지 않은지 확인하세요.")
        c = cls(H, roi_world)
        c.rms = float(np.sqrt(np.mean(np.sum((c.pixel_to_world(pixels) - world) ** 2, axis=1))))
        return c

    def pixel_to_world(self, pts):
        p = np.float32(pts).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(p, self.H).reshape(-1, 2)

    def world_to_pixel(self, pts):
        p = np.float32(pts).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(p, np.linalg.inv(self.H)).reshape(-1, 2)

    def roi_mask(self, shape):
        """roi_world 사각형을 영상 위 다각형 마스크로 바꾼다. 없으면 None."""
        if not self.roi_world:
            return None
        (x0, y0), (x1, y1) = self.roi_world
        poly = self.world_to_pixel([[x0, y0], [x1, y0], [x1, y1], [x0, y1]]).astype(np.int32)
        mask = np.zeros(shape[:2], np.uint8)
        cv2.fillConvexPoly(mask, poly, 255)
        return mask

    def save(self, path):
        json.dump({"H": self.H.tolist(), "roi_world": self.roi_world, "rms_m": self.rms,
                   "fruit_offsets": {k: list(v) for k, v in self.offsets.items()}}, open(path, "w"), indent=1)

    @classmethod
    def load(cls, path):
        d = json.load(open(path))
        return cls(d["H"], d.get("roi_world"), d.get("rms_m"), d.get("fruit_offsets"))


class FruitLocator:
    def __init__(self, cutouts_src=None, min_area=120, rel_thr=0.35, abs_thr=25):
        """min_area: 이보다 작은 덩어리는 무시(픽셀). rel_thr/abs_thr: 역투영 최댓값 대비 비율/절대값 이상만 과일로 본다."""
        from make_cards import load_cutouts
        self.min_area, self.rel_thr, self.abs_thr = min_area, rel_thr, abs_thr
        self.hist = {}
        for name, im in load_cutouts(cutouts_src).items():
            rgba = np.array(im)
            bgr = cv2.cvtColor(rgba[..., :3], cv2.COLOR_RGB2BGR)
            alpha = cv2.erode((rgba[..., 3] > 200).astype(np.uint8) * 255, np.ones((7, 7), np.uint8))   # 가장자리(번짐) 제외
            hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
            h = cv2.calcHist([hsv], [0, 1], alpha, [H_BINS, S_BINS], [0, 180, 0, 256])
            self.hist[name] = cv2.normalize(h, None, 0, 255, cv2.NORM_MINMAX)

    def _candidates(self, hsv, name, roi):
        bp = cv2.calcBackProject([hsv], [0, 1], self.hist[name], [0, 180, 0, 256], 1)
        bp = cv2.GaussianBlur(bp, (BLUR, BLUR), 0)
        if roi is not None:
            bp = cv2.bitwise_and(bp, bp, mask=roi)
        thr = max(self.abs_thr, self.rel_thr * float(bp.max()))
        mask = cv2.morphologyEx((bp > thr).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        n, lab, stats, cent = cv2.connectedComponentsWithStats(mask)
        out = []
        for i in range(1, n):
            area = stats[i, cv2.CC_STAT_AREA]
            if area < self.min_area:
                continue
            x, y, w, h = stats[i, :4]
            ys, xs = np.nonzero(lab == i)
            mean = float(bp[ys, xs].mean())
            step = max(1, len(xs) // 800)
            out.append(Detection(name, tuple(cent[i]), (x + w / 2.0, y + h), float(area), mean,
                                 np.stack([xs[::step], ys[::step]], axis=1)))
        return out

    def locate(self, image, calib=None, roi=None):
        """영상에서 과일마다 가장 그럴듯한 덩어리 하나를 찾는다. 반환: {이름: Detection} (못 찾은 과일은 빠짐)."""
        if roi is None and calib is not None:
            roi = calib.roi_mask(image.shape)
        hsv = cv2.cvtColor(cv2.GaussianBlur(image, (3, 3), 0), cv2.COLOR_BGR2HSV)
        cands = [c for name in self.hist for c in self._candidates(hsv, name, roi)]
        cands.sort(key=lambda c: c.score * np.sqrt(c.area), reverse=True)      # 색이 잘 맞고 큰 덩어리부터 배정
        found, used = {}, []
        for c in cands:
            if c.name in found or any(np.hypot(c.centroid[0] - u[0], c.centroid[1] - u[1]) < 14 for u in used):
                continue                                                       # 이미 배정된 과일/자리는 건너뜀
            found[c.name] = c
            used.append(c.centroid)
        return found

    def positions(self, image, calib, mode="centroid"):
        """보정을 써서 바닥 좌표로 바꾼다. 반환: ({이름: (x, y)}, 못 찾은 과일 목록)."""
        found = self.locate(image, calib)
        pos = {}
        for name, d in found.items():
            pt = d.centroid if mode == "centroid" else d.bottom
            x, y = calib.pixel_to_world([pt])[0]
            ox, oy = calib.offsets.get(name, (0.0, 0.0))
            pos[name] = (float(x - ox), float(y - oy))
        return pos, [n for n in self.hist if n not in found]

    def poses(self, image, calib, mode="centroid", min_elong=1.3):
        """[실험적, 정확하지 않음] 위치와 방향(회전각)까지 찾는다. 반환: ({이름: (x, y, yaw)}, 못 찾은 과일 목록, {이름: 길쭉한 정도}).
        ⚠ 가상 카메라(위에서 내려다봄) 시험에서 납작한 과일의 방향 오차가 중앙값 29도, 15도 이내 40% 뿐이었다. 위에서 보면 과일 윗면 색이
        정면 사진과 달라 색 구분도 나빠진다(300개 중 82개 놓침). 로봇 동작에 쓰지 말 것. 방향은 다른 방법(위에서 본 전경 분리, 마커 등)이 필요하다.
        방향은 덩어리를 바닥 좌표로 옮긴 모양의 긴 축 방향이다 (180도 대칭이라 -90~90도).
        납작한 과일은 긴 축이 뚜렷하지만 둥근 과일은 구분이 안 돼서 yaw=0 으로 두고(어느 방향으로 잡아도 비슷함) 길쭉한 정도로 알린다.
        위에서 내려다보는 카메라일 때만 믿을 수 있다. 비스듬한 카메라는 앞면이 함께 보여 모양이 왜곡된다."""
        found = self.locate(image, calib)
        pos, _ = self.positions(image, calib, mode)
        out, elong = {}, {}
        for name, d in found.items():
            yaw, e = 0.0, 1.0
            if d.pts is not None and len(d.pts) >= 20:
                w = calib.pixel_to_world(d.pts.astype(np.float32))
                c = np.cov((w - w.mean(axis=0)).T)
                ev, evec = np.linalg.eigh(c)
                e = float(np.sqrt(ev[1] / max(ev[0], 1e-12)))
                if e >= min_elong:
                    yaw = float(np.arctan2(evec[1, 1], evec[0, 1]))
                    yaw = (yaw + np.pi / 2) % np.pi - np.pi / 2
            out[name] = (pos[name][0], pos[name][1], yaw)
            elong[name] = e
        return out, [n for n in self.hist if n not in found], elong

    def fit_offsets(self, samples, calib, mode="centroid"):
        """과일별 치우침을 구해 calib.offsets 에 넣는다. samples = [(영상, {이름: (x, y) 실제 위치}), ...].
        비스듬히 찍으면 과일의 앞면 중심이 몸통 중심과 달라서 과일마다 일정하게 치우친다. 여러 장일수록 정확하다."""
        calib.offsets = {}
        errs = {}
        for img, truth in samples:
            pos, _ = self.positions(img, calib, mode)
            for n, p in pos.items():
                if n in truth:
                    e = np.array(p) - np.array(truth[n])
                    if np.linalg.norm(e) < 0.04:                       # 엉뚱한 것을 잡은 경우는 제외
                        errs.setdefault(n, []).append(e)
        calib.offsets = {n: tuple(np.mean(v, axis=0)) for n, v in errs.items()}
        return calib.offsets


# ---------------- 자체 점검: MuJoCo 가상 카메라 ----------------
def _free_camera_projection(lookat, distance, azimuth, elevation, fovy_deg, W, H):
    """MuJoCo 자유 카메라 모델로 3D 점을 픽셀로 투영하는 함수를 돌려준다 (보정용 대응점과 정답 확인에 사용)."""
    az, el = np.deg2rad(azimuth), np.deg2rad(elevation)
    f = np.array([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)])
    pos = np.asarray(lookat) - distance * f
    right = np.cross(f, [0, 0, 1.0]); right /= np.linalg.norm(right)
    up = np.cross(right, f)
    fpx = (H / 2) / np.tan(np.deg2rad(fovy_deg) / 2)

    def project(P):
        p = np.asarray(P, np.float64) - pos
        z = p @ f
        return np.array([W / 2 + fpx * (p @ right) / z, H / 2 - fpx * (p @ up) / z])
    return project


def selftest(n_test=30, n_fit=20, seed=0, bright=True, verbose=True, mode="centroid", save_dir=None, view="front"):
    """가상 카메라로 정확도를 잰다. 과일별 치우침 보정값은 따로 만든 영상 n_fit 장으로 구하고, 새 영상 n_test 장으로 평가한다."""
    os.environ.setdefault("MUJOCO_GL", "egl")
    import mujoco
    from fr5_env import FR5SkewerEnv, LAYOUT_X, LAYOUT_Y
    W, Hh = 1280, 720
    env = FR5SkewerEnv()
    m, d = env.model, env.data
    m.vis.global_.offwidth, m.vis.global_.offheight = W, Hh
    if bright:                                              # 실제 카메라처럼 밝은 조명 (기본 시뮬레이션 조명은 매우 어둡다)
        m.vis.headlight.ambient[:], m.vis.headlight.diffuse[:] = 0.55, 0.75
    else:
        m.vis.headlight.ambient[:], m.vis.headlight.diffuse[:] = 0.1, 0.2
    lookat, dist, az, el = ((0.45, -0.27, 0.02), 0.55, 90, -48) if view == "front" else ((0.45, -0.27, 0.02), 0.65, 90, -89.5)
    project = _free_camera_projection(lookat, dist, az, el, float(m.vis.global_.fovy), W, Hh)
    renderer = mujoco.Renderer(m, Hh, W)
    cam = mujoco.MjvCamera()
    cam.type = mujoco.mjtCamera.mjCAMERA_FREE
    cam.lookat[:], cam.distance, cam.azimuth, cam.elevation = lookat, dist, az, el
    zc = 0.017                                              # 보정 평면: 모형 몸통 중간 높이
    gx = np.linspace(LAYOUT_X[0] - 0.02, LAYOUT_X[1] + 0.02, 4)
    gy = np.linspace(LAYOUT_Y[0] - 0.02, LAYOUT_Y[1] + 0.02, 3)
    world = np.array([[x, y] for x in gx for y in gy])
    pix = np.array([project([x, y, zc]) for x, y in world])
    calib = Calibration.fit(pix, world, roi_world=[[LAYOUT_X[0] - 0.04, LAYOUT_Y[0] - 0.04], [LAYOUT_X[1] + 0.04, LAYOUT_Y[1] + 0.04]])
    loc = FruitLocator()

    def render_set(n, sd):
        rng, out, yaws = np.random.default_rng(sd), [], []
        yaws_ref.append(yaws)
        for _ in range(n):
            env.reset(seed=int(rng.integers(1 << 30)), options={"n_stacked": 0, "other_n": 0})
            d.qpos[env.arm_adr] = np.array([0, -1.57, 1.57, -1.57, -1.57, 0])          # 팔을 접어 시야 밖으로
            mujoco.mj_forward(m, d)
            renderer.update_scene(d, cam)
            truth = {n_: tuple(d.qpos[env.free_adr[n_]:env.free_adr[n_] + 2]) for n_ in env.pieces}
            out.append((cv2.cvtColor(renderer.render(), cv2.COLOR_RGB2BGR), truth))
            yaws.append({n_: env.piece_yaw(n_) for n_ in env.pieces})
        return out

    yaws_ref = []
    fit_set, test_set = render_set(n_fit, seed + 1000), render_set(n_test, seed)
    test_yaws = yaws_ref[1]
    total = n_test * len(env.pieces)

    def evaluate(tag):
        errs, missing, wrong, per = [], 0, 0, {n_: [] for n_ in env.pieces}
        for img, truth in test_set:
            pos, miss = loc.positions(img, calib, mode=mode)
            missing += len(miss)
            for n_, p in pos.items():
                e = np.array(p) - np.array(truth[n_])
                if np.linalg.norm(e) >= 0.04:                    # 4cm 넘게 틀리면 다른 과일/잡티를 잡은 것
                    wrong += 1
                    continue
                errs.append(np.linalg.norm(e)); per[n_].append(e)
        errs = np.array(errs)
        print(f"[{tag}] 찾음 {len(errs) + wrong}/{total}, 못 찾음 {missing}, 오인식(4cm 초과) {wrong}")
        if len(errs):
            print(f"    위치 오차: 평균 {1000 * errs.mean():.1f}mm, 중앙값 {1000 * np.median(errs):.1f}mm, "
                  f"90% {1000 * np.percentile(errs, 90):.1f}mm, 최대 {1000 * errs.max():.1f}mm")
        return errs, per

    print(f"가상 카메라: 과일 {len(env.pieces)}개 × 평가 영상 {n_test}장 ({'밝은' if bright else '어두운'} 조명, 위치 기준 {mode}), 보정 재투영 오차 {1000 * calib.rms:.2f} mm")
    e0, per0 = evaluate("과일별 보정값 없음")
    calib.offsets = {}
    loc.fit_offsets(fit_set, calib, mode)
    e1, per1 = evaluate(f"과일별 보정값 적용 (다른 영상 {n_fit}장으로 구함)")
    if verbose:
        for n_ in env.pieces:
            ox, oy = calib.offsets.get(n_, (0, 0))
            es = np.array(per1[n_]) if per1[n_] else np.zeros((0, 2))
            sd = 1000 * es.std(axis=0) if len(es) else np.zeros(2)
            print(f"    {n_:16s} 보정값 x{1000 * ox:+6.1f} y{1000 * oy:+6.1f} mm | 보정 후 흩어짐(표준편차) x{sd[0]:.1f} y{sd[1]:.1f} mm")
    # 방향(회전각) 추정 정확도: 납작해서 방향이 뚜렷한 과일만 평가한다 (둥근 과일은 방향이 의미 없음)
    import json as _json
    info = _json.load(open(os.path.join(HERE, "pieces_info.json")))
    flat = [n_ for n_ in env.pieces if (2 * info[n_]["half_w"]) / (2 * info[n_]["half_t"]) >= 1.6]
    errs_y, none_flat, round_ok = [], 0, []
    for (img, truth), ty in zip(test_set, test_yaws):
        pose, _, el = loc.poses(img, calib, mode)
        for n_ in flat:
            if n_ in pose and el[n_] >= 1.3:
                errs_y.append(abs(np.rad2deg(((pose[n_][2] - ty[n_] + np.pi / 2) % np.pi) - np.pi / 2)))
            else:
                none_flat += 1
        round_ok += [el[n_] < 1.3 for n_ in env.pieces if n_ not in flat and n_ in el]
    errs_y = np.array(errs_y)
    print(f"[방향 추정, 납작한 과일 {len(flat)}종 × {n_test}장 = {len(flat) * n_test}개] 추정함 {len(errs_y)}개, 추정 못 함 {none_flat}개")
    if len(errs_y):
        print(f"    방향 오차(도): 중앙값 {np.median(errs_y):.1f}, 90% {np.percentile(errs_y, 90):.1f}, 최대 {errs_y.max():.1f}  | 15도 이내 {np.mean(errs_y < 15):.0%}, 30도 이내 {np.mean(errs_y < 30):.0%}")
    print(f"    둥근 과일은 길쭉하지 않다고 판단한 비율 {np.mean(round_ok):.0%} (이 경우 방향 0 으로 둠)")
    if save_dir:                                            # 사용법 연습용 샘플: 가상 카메라 사진 + 보정 파일 + 정답 위치
        os.makedirs(save_dir, exist_ok=True)
        img, truth = test_set[0]
        cv2.imwrite(os.path.join(save_dir, "sample_scene.png"), img)
        calib.save(os.path.join(save_dir, "sample_calib.json"))
        json.dump({k: list(v) for k, v in truth.items()}, open(os.path.join(save_dir, "sample_truth.json"), "w"), indent=1)
        print(f"샘플 저장: {save_dir}/ (sample_scene.png, sample_calib.json, sample_truth.json)")
    return e1


def _calibrate(path):
    d = json.load(open(path))
    c = Calibration.fit(d["pixels"], d["world"], d.get("roi_world"))
    out = os.path.join(HERE, "camera_calib.json")
    c.save(out)
    print(f"보정 저장: {out}  (대응점 {len(d['pixels'])}개, 재투영 오차 RMS {1000 * c.rms:.2f} mm)")
    if c.rms > 0.005:
        print("  ⚠ 오차가 5mm 를 넘습니다. 대응점을 다시 재거나 점을 더 흩어 놓으세요.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("image", nargs="?")
    ap.add_argument("--calib", default=os.path.join(HERE, "camera_calib.json"))
    ap.add_argument("--calibrate", metavar="PTS_JSON")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--dim", action="store_true", help="--selftest 를 어두운 조명으로")
    ap.add_argument("--view", default="front", choices=["front", "top"], help="--selftest 가상 카메라 위치: front(비스듬히 앞에서) / top(위에서)")
    ap.add_argument("--save-sample", metavar="DIR", help="--selftest 때 연습용 샘플 사진/보정 파일을 저장")
    ap.add_argument("--mode", default="centroid", choices=["centroid", "bottom"])
    ap.add_argument("--out")
    ap.add_argument("--show", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        selftest(bright=not a.dim, mode=a.mode, save_dir=a.save_sample, view=a.view)
    elif a.calibrate:
        _calibrate(a.calibrate)
    elif a.image:
        img = cv2.imread(a.image)
        if img is None:
            sys.exit(f"사진을 읽을 수 없습니다: {a.image}")
        calib = Calibration.load(a.calib)
        loc = FruitLocator()
        pos, missing = loc.positions(img, calib, mode=a.mode)
        for n, (x, y) in pos.items():
            print(f"  {n:16s} x {x:.3f}  y {y:.3f}")
        if missing:
            print("  못 찾은 과일:", ", ".join(missing))
        if a.out:
            json.dump({n: list(v) for n, v in pos.items()}, open(a.out, "w"), indent=1)
            print("저장:", a.out)
        if a.show:
            vis = img.copy()
            for n, d in loc.locate(img, calib).items():
                cv2.circle(vis, (int(d.centroid[0]), int(d.centroid[1])), 8, (0, 255, 0), 2)
                cv2.putText(vis, n, (int(d.centroid[0]) + 10, int(d.centroid[1])), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
            cv2.imshow("fruit_locator", vis)
            cv2.waitKey(0)
    else:
        ap.print_help()
