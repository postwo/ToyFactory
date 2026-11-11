"""위에서 내려다보는 카메라 한 대로 과일의 종류·위치·방향(회전각)을 찾는다.

방법
  1) 빈 바닥 사진(background)과 비교해서 과일이 있는 덩어리만 분리한다 (전경 분리).
  2) 과일 종류는 "등록(enroll)"로 구분한다: 같은 카메라로 과일을 한 종류씩 따로 찍어 색(색조·채도·밝기) 분포를 기억해 둔다.
     (정면 사진의 색을 쓰면 위에서 본 윗면 색과 달라서 틀린다 — fruit_locator.py 의 방향 추정이 실패한 이유)
  3) 덩어리를 바닥 좌표로 옮기고 긴 축의 방향을 방향(yaw)으로 쓴다. 과일은 180도 대칭이라 -90~90도로 표현한다.
     납작한 과일은 윗면이 얇은 직사각형이라 방향이 뚜렷하지만, 둥근 과일은 길쭉하지 않아 방향을 0 으로 두고 알려 준다
     (어느 방향으로 잡아도 비슷하다).
  결과는 skewer_card.py 의 --positions 형식 {"strawberry": [x, y, yaw_rad], ...} 그대로다.

사용법
  python3 fruit_pose.py --selftest                       # MuJoCo 가상 카메라로 정확도 점검 (카메라 필요 없음)
  python3 fruit_pose.py --enroll 등록폴더 --background 빈바닥.png --calib overhead_calib.json
        # 등록폴더/strawberry.png, lemon.png ... (과일 하나만 놓고 찍은 사진, 이름은 모형 이름) → overhead_enroll.npz
  python3 fruit_pose.py 사진.png --background 빈바닥.png --calib overhead_calib.json [--out pos.json] [--show]
  python3 skewer_card.py card_07 --overhead-image 사진.png --background 빈바닥.png --calib overhead_calib.json
보정 파일은 fruit_locator.py --calibrate 로 만든다. 대응점은 과일 몸통 중간 높이(약 2cm) 평면에서 재는 것이 좋다
  (가상 카메라에서 윗면 높이 3.3cm 로 보정했을 때 위치 오차 평균 3.8mm, 2cm 로 했을 때 1.4mm).

한계 (중요)
  - 이 PC 에는 카메라가 없어 가상 카메라로만 시험했다. 실제 카메라의 그림자, 반사, 바닥 무늬, 조명 변화는 따로 확인해야 한다.
  - 빈 바닥 사진과 같은 조명·같은 카메라 위치여야 한다. 카메라가 움직이면 다시 찍는다.
  - 과일끼리 닿거나 겹치면 한 덩어리로 합쳐져 못 찾는다 (학습은 8cm 이상 떨어진 배치만 가정).
  - 쓰러진 과일(구멍이 가로)은 "쓰러짐 등록(enroll_lying)"을 한 과일만 구분하고 방향을 구한다. 등록은 과일마다 얼굴이 위로 오게 눕히고
    그림의 위쪽이 월드 -y(로봇 반대쪽 아래) 방향을 향하게 놓고(방향 0) 찍는다. 얼굴이 아래인 자세(뒷면)도 따로 찍어 두면 구분한다.
  - 쓰러진 과일의 방향은 얼굴 그림을 돌려 가며 등록 그림과 맞춰 구한다(5도 단위 → 1도 단위). 둥글어도 그림 무늬로 구분되지만,
    무늬가 거의 없는 과일(과자, 레몬 일부)은 방향이 모호할 수 있다. 구멍이 뚫린 방향(월드 평면 위의 축)은 방향 + 90도다.
"""
import argparse
import json
import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
BINS = (12, 8, 8)                    # 색조·채도·밝기 히스토그램 칸 수
PATCH, MM = 96, 0.0008               # 쓰러진 과일 그림 맞추기용 조각: 96칸 × 0.8mm = 약 77mm 사각형 (위에서 본 월드 좌표로 편 것)
ENROLL_FILE = os.path.join(HERE, "overhead_enroll.npz")


def foreground(image, background, thr=14.0, roi=None, min_area=60):
    """빈 바닥 사진과 색이 다른 곳을 전경으로 본다. 그림자는 어두워지기만 하므로 색(Lab a, b)이 같으면서 어두운 곳은 뺀다."""
    lab = cv2.cvtColor(cv2.GaussianBlur(image, (3, 3), 0), cv2.COLOR_BGR2LAB).astype(np.float32)
    bg = cv2.cvtColor(cv2.GaussianBlur(background, (3, 3), 0), cv2.COLOR_BGR2LAB).astype(np.float32)
    dl, dab = lab[..., 0] - bg[..., 0], np.linalg.norm(lab[..., 1:] - bg[..., 1:], axis=2)
    mask = (dab > thr) | (dl > thr * 1.2)                      # 색이 달라졌거나 바닥보다 밝아짐 (그림자는 어두워짐 → 제외)
    mask = mask.astype(np.uint8) * 255
    if roi is not None:
        mask = cv2.bitwise_and(mask, roi)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    return mask


def blobs_of(mask, min_area=60):
    n, lab, stats, cent = cv2.connectedComponentsWithStats(mask)
    out = []
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] >= min_area:
            out.append((i, lab, stats[i], cent[i]))
    return out


def _hist(hsv, sel):
    h = cv2.calcHist([hsv], [0, 1, 2], sel.astype(np.uint8) * 255, list(BINS), [0, 180, 0, 256, 0, 256])
    return h / max(h.sum(), 1e-9)


class OverheadPoseEstimator:
    def __init__(self, calib, background, hists=None, offsets=None, min_area=60, thr=14.0, flat=None):
        """flat: 방향을 구할 납작한 과일 이름들 (기본: pieces_info.json 에서 폭/두께 >= 1.5 인 모형). 둥근 과일은 방향을 0 으로 둔다.
        offsets: 과일별 위치 치우침 {이름: (dx, dy)} 미터. 추정 위치에서 뺀다."""
        self.calib, self.bg, self.min_area, self.thr = calib, background, min_area, thr
        self.hists = hists or {}
        self.offsets = {k: tuple(v) for k, v in (offsets or {}).items()}
        if flat is None:
            info = json.load(open(os.path.join(HERE, "pieces_info.json")))
            flat = [n for n, i in info.items() if i["half_w"] / i["half_t"] >= 1.5]
        self.flat = set(flat)
        self.lie_hists = {}          # {(이름, 부호): 색 분포}  부호 +1 = 얼굴이 위, -1 = 얼굴이 아래
        self.lie_tpl = {}            # {(이름, 부호): (Lab 조각, 마스크)}  방향 0 일 때의 모습
        self.lie_off = {}            # {이름: (dx, dy)} 방향 0 일 때 덩어리 중심 - 모형 몸체 중심 (미터). 방향에 따라 돌려서 쓴다

    # ---- 등록: 과일 하나만 놓고 찍은 사진으로 색 분포를 기억 ----
    def enroll(self, name, images):
        acc = np.zeros(BINS, np.float64)
        roi = self.calib.roi_mask(self.bg.shape)
        for img in images:
            mask = foreground(img, self.bg, self.thr, roi)
            bl = blobs_of(mask, self.min_area)
            if not bl:
                continue
            i, lab, stats, _ = max(bl, key=lambda b: b[2][cv2.CC_STAT_AREA])      # 가장 큰 덩어리 = 그 과일
            hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
            acc += _hist(hsv, lab == i)
        if acc.sum() == 0:
            raise ValueError(f"{name}: 등록 사진에서 과일을 찾지 못했습니다 (빈 바닥 사진과 비교해 차이가 없음).")
        self.hists[name] = (acc / acc.sum()).astype(np.float32)

    # ---- 쓰러진 과일: 얼굴 그림 조각 ----
    def _patch(self, image, lab_id, lab, center):
        """덩어리 중심(월드)을 가운데로 하는 PATCH×PATCH 월드 좌표 조각을 만든다. 반환: (Lab 조각, 마스크 조각)."""
        ij = (np.arange(PATCH) - PATCH / 2 + 0.5) * MM
        gx, gy = np.meshgrid(center[0] + ij, center[1] + ij)           # 행 = y 증가, 열 = x 증가
        pix = self.calib.world_to_pixel(np.stack([gx.ravel(), gy.ravel()], 1)).reshape(PATCH, PATCH, 2).astype(np.float32)
        lab_img = cv2.cvtColor(cv2.GaussianBlur(image, (3, 3), 0), cv2.COLOR_BGR2LAB)
        col = cv2.remap(lab_img, pix[..., 0], pix[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
        msk = cv2.remap(((lab == lab_id).astype(np.uint8) * 255), pix[..., 0], pix[..., 1], cv2.INTER_NEAREST, borderValue=0)
        return col, (msk > 127).astype(np.uint8)

    def _blob_center(self, lab, i):
        ys, xs = np.nonzero(lab == i)
        return self.calib.pixel_to_world(np.stack([xs, ys], 1).astype(np.float32)).mean(axis=0)

    def enroll_lying(self, name, sign, images):
        """쓰러진 과일 등록. images = 방향 0(그림 위쪽이 월드 -y)으로 놓고 찍은 사진들 (과일 하나만). sign = +1(얼굴 위) / -1(얼굴 아래).
        반환값은 없고, 덩어리 중심과 몸체 중심의 차이는 enroll_lying_offset 으로 따로 맞춘다."""
        roi = self.calib.roi_mask(self.bg.shape)
        acc, tpl = np.zeros(BINS, np.float64), None
        for img in images:
            bl = blobs_of(foreground(img, self.bg, self.thr, roi), self.min_area)
            if not bl:
                continue
            i, lab, st, _ = max(bl, key=lambda b: b[2][cv2.CC_STAT_AREA])
            acc += _hist(cv2.cvtColor(img, cv2.COLOR_BGR2HSV), lab == i)
            if tpl is None:
                tpl = self._patch(img, i, lab, self._blob_center(lab, i))
        if acc.sum() == 0:
            raise ValueError(f"{name}: 쓰러짐 등록 사진에서 과일을 찾지 못했습니다.")
        self.lie_hists[(name, int(sign))] = (acc / acc.sum()).astype(np.float32)
        self.lie_tpl[(name, int(sign))] = tpl

    def fit_lying_offsets(self, samples):
        """samples = [(영상, {이름: (x, y, 방향rad, 부호)} 실제 몸체 중심·방향), ...]. 덩어리 중심과 몸체 중심의 차이를 모형 몸체 좌표로 평균낸다."""
        acc = {}
        roi = self.calib.roi_mask(self.bg.shape)
        for img, truth in samples:
            res = self.estimate(img, with_offsets=False)
            for n, v in res.items():
                if not v[4] or n not in truth:
                    continue
                tx, ty, tth, _ = truth[n]
                if np.hypot(v[0] - tx, v[1] - ty) > 0.03:
                    continue
                c, s_ = np.cos(-tth), np.sin(-tth)
                d = np.array([v[0] - tx, v[1] - ty])
                acc.setdefault(n, []).append([c * d[0] - s_ * d[1], s_ * d[0] + c * d[1]])
        self.lie_off = {n: tuple(np.mean(v, axis=0)) for n, v in acc.items()}
        return self.lie_off

    def _match_rotation(self, obs, name):
        """쓰러진 과일 조각 obs 를 등록 그림(방향 0)과 돌려 가며 맞춘다. 반환: (비용, 방향 rad, 부호). 비용은 낮을수록 닮음."""
        col, msk = obs
        best = (1e9, 0.0, 1)
        c = (PATCH / 2 - 0.5, PATCH / 2 - 0.5)
        for sign in (1, -1):
            if (name, sign) not in self.lie_tpl:
                continue
            tcol, tmsk = self.lie_tpl[(name, sign)]
            def cost_at(a):
                M = cv2.getRotationMatrix2D(c, a, 1.0)
                rc = cv2.warpAffine(tcol, M, (PATCH, PATCH), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
                rm = cv2.warpAffine(tmsk, M, (PATCH, PATCH), flags=cv2.INTER_NEAREST)
                inter, union = (rm & msk).astype(bool), (rm | msk).astype(bool)
                if inter.sum() < 30:
                    return 1e9
                color = np.abs(rc[inter] - col[inter]).mean()
                return color + 80.0 * (1.0 - inter.sum() / union.sum())
            coarse = [(cost_at(a), a) for a in range(0, 360, 5)]
            _, a0 = min(coarse)
            fine = [(cost_at(a), a) for a in np.arange(a0 - 4, a0 + 4.01, 1.0)]
            cst, a1 = min(fine)
            if cst < best[0]:
                best = (cst, float(-np.deg2rad(a1)), sign)       # 조각의 행이 y 증가 방향이라 cv2 반시계 각 = 월드 시계 방향
        return best

    def rotation_candidates(self, obs, name, sign, rel=0.25, add=3.0):
        """등록 그림과 닮은 방향 후보들(비용이 가장 낮은 것의 rel 배 + add 이내인 극소점, 월드 rad). 별(5각)·레몬(3갈래)·키위(삼각형)처럼
        그림이 거의 대칭이면 후보가 여럿이다. 반환: [(비용, 방향rad), ...] 비용 순."""
        col, msk = obs
        tcol, tmsk = self.lie_tpl[(name, sign)]
        c = (PATCH / 2 - 0.5, PATCH / 2 - 0.5)

        def cost_at(a):
            M = cv2.getRotationMatrix2D(c, a, 1.0)
            rc = cv2.warpAffine(tcol, M, (PATCH, PATCH), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            rm = cv2.warpAffine(tmsk, M, (PATCH, PATCH), flags=cv2.INTER_NEAREST)
            inter, union = (rm & msk).astype(bool), (rm | msk).astype(bool)
            if inter.sum() < 30:
                return 1e9
            return np.abs(rc[inter] - col[inter]).mean() + 80.0 * (1.0 - inter.sum() / union.sum())
        angs = np.arange(0, 360, 3)
        cs = np.array([cost_at(a) for a in angs])
        best = cs.min()
        out = []
        for k in range(len(angs)):
            if cs[k] <= cs[k - 1] and cs[k] <= cs[(k + 1) % len(angs)] and cs[k] <= best * (1 + rel) + add:
                fine = [(cost_at(a), a) for a in np.arange(angs[k] - 2, angs[k] + 2.01, 1.0)]
                cst, a1 = min(fine)
                out.append((float(cst), float(-np.deg2rad(a1))))
        return sorted(out)

    def save(self, path=ENROLL_FILE):
        arr = {f"hist__{k}": v for k, v in self.hists.items()}
        arr.update({f"off__{k}": np.array(v) for k, v in self.offsets.items()})
        for (n, sg), v in self.lie_hists.items():
            arr[f"lhist__{n}__{sg}"] = v
            arr[f"ltplc__{n}__{sg}"], arr[f"ltplm__{n}__{sg}"] = self.lie_tpl[(n, sg)]
        arr.update({f"loff__{k}": np.array(v) for k, v in self.lie_off.items()})
        np.savez_compressed(path, **arr)

    @staticmethod
    def load(path=ENROLL_FILE):
        """반환: (색 분포 dict, 보정값 dict)"""
        d = np.load(path)
        return ({k[6:]: d[k] for k in d.files if k.startswith("hist__")},
                {k[5:]: tuple(d[k]) for k in d.files if k.startswith("off__")})

    def load_lying(self, path=ENROLL_FILE):
        """등록 파일에서 쓰러짐 등록(색 분포, 그림 조각, 중심 차이)을 읽어 온다."""
        d = np.load(path)
        for k in d.files:
            if k.startswith("lhist__"):
                _, n, sg = k.split("__")
                self.lie_hists[(n, int(sg))] = d[k]
                self.lie_tpl[(n, int(sg))] = (d[f"ltplc__{n}__{sg}"], d[f"ltplm__{n}__{sg}"])
            elif k.startswith("loff__"):
                self.lie_off[k[6:]] = tuple(d[k])
        return self

    def fit_offsets(self, samples):
        """과일별 위치 치우침을 구한다. samples = [(영상, {이름: (x, y) 실제 위치}), ...]. 여러 장일수록 정확하다.
        위에서 봐도 윗면이 아니라 옆면이 함께 보이면 과일마다 일정하게 치우친다."""
        self.offsets, errs = {}, {}
        for img, truth in samples:
            for n, v in self.estimate(img).items():
                x, y = v[0], v[1]
                if n in truth and np.hypot(x - truth[n][0], y - truth[n][1]) < 0.03:
                    errs.setdefault(n, []).append((x - truth[n][0], y - truth[n][1]))
        self.offsets = {n: tuple(np.mean(v, axis=0)) for n, v in errs.items()}
        return self.offsets

    # ---- 추정 ----
    def estimate(self, image, max_cost=0.85, min_elong=1.4, with_offsets=True, lie_max_cost=60.0):
        """반환: {이름: (x, y, yaw, 길쭉한 정도, 쓰러짐 여부)}. 못 찾은 과일은 빠진다.
        서 있는 과일: yaw = 긴 변 방향(둥글면 0). 쓰러진 과일(등록한 것만): yaw = 얼굴 그림을 맞춰 구한 방향 (-90~90도, 몸체 중심 위치)."""
        roi = self.calib.roi_mask(image.shape)
        mask = foreground(image, self.bg, self.thr, roi)
        bl = blobs_of(mask, self.min_area)
        if not bl or not (self.hists or self.lie_hists):
            return {}
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        classes = [(n, False) for n in self.hists] + [(n, True) for (n, sg) in self.lie_hists if sg == 1]
        cost = np.ones((len(bl), len(classes)))
        lie_fit = {}
        for bi, (i, lab, st, c) in enumerate(bl):
            h = _hist(hsv, lab == i).astype(np.float32)
            obs = None
            for ci, (n, lying) in enumerate(classes):
                if not lying:
                    cost[bi, ci] = cv2.compareHist(h, self.hists[n], cv2.HISTCMP_BHATTACHARYYA)
                else:                                                    # 쓰러짐: 색 분포가 닮으면 그림을 돌려 맞춰 본 비용도 반영
                    hc = min(cv2.compareHist(h, self.lie_hists[(n, sg)], cv2.HISTCMP_BHATTACHARYYA) for sg in (1, -1) if (n, sg) in self.lie_hists)
                    if hc > max_cost:
                        cost[bi, ci] = hc
                        continue
                    if obs is None:
                        obs = self._patch(image, i, lab, self._blob_center(lab, i))
                    mc, th, sg = self._match_rotation(obs, n)
                    lie_fit[(bi, ci)] = (th, sg, mc)
                    cost[bi, ci] = hc if mc < lie_max_cost else 1.0       # 그림이 안 맞으면 쓰러진 과일이 아니다
        pairs, used_b, used_f = [], set(), set()                        # 가장 닮은 (덩어리, 과일) 쌍부터 겹치지 않게 배정 (과일 종류는 한 번만)
        for bi, ci in sorted(np.ndindex(*cost.shape), key=lambda ij: cost[ij]):
            n = classes[ci][0]
            if bi not in used_b and n not in used_f and cost[bi, ci] <= max_cost:
                pairs.append((bi, ci)); used_b.add(bi); used_f.add(n)
        out = {}
        self.last_candidates = {}                                        # 쓰러진 과일의 방향 후보 {이름: (부호, [(비용, 방향rad), ...], 중심 위치)} (다각도 확인용)
        for bi, ci in pairs:
            i, lab, st, c = bl[bi]
            name, lying = classes[ci]
            ys, xs = np.nonzero(lab == i)
            w = self.calib.pixel_to_world(np.stack([xs, ys], 1).astype(np.float32))
            ctr = w.mean(axis=0)
            ev, _ = np.linalg.eigh(np.cov((w - ctr).T))
            e = float(np.sqrt(ev[1] / max(ev[0], 1e-12)))
            if lying:
                th, sg_, _ = lie_fit[(bi, ci)]
                if with_offsets:
                    obs_ = self._patch(image, i, lab, self._blob_center(lab, i))
                    self.last_candidates[name] = (sg_, self.rotation_candidates(obs_, name, sg_), ctr.copy())
                th = lie_fit[(bi, ci)][0]
                dx, dy = self.lie_off.get(name, (0.0, 0.0)) if with_offsets else (0.0, 0.0)
                c_, s_ = np.cos(th), np.sin(th)
                yaw = (th + np.pi / 2) % np.pi - np.pi / 2
                out[name] = (float(ctr[0] - (c_ * dx - s_ * dy)), float(ctr[1] - (s_ * dx + c_ * dy)), float(yaw), e, True)
                continue
            yaw = 0.0
            if name in self.flat or e >= min_elong * 1.3:                # 납작한 종류는 길쭉함과 관계없이 방향을 구한다
                box = cv2.boxPoints(cv2.minAreaRect((w * 1000).astype(np.float32)))      # 최소 외접 직사각형 (mm)
                edges = [box[(k + 1) % 4] - box[k] for k in range(4)]
                long_edge = max(edges, key=lambda v: np.hypot(*v))                       # 긴 변의 방향 = 모형 폭(x) 방향
                yaw = float(np.arctan2(long_edge[1], long_edge[0]))
                yaw = (yaw + np.pi / 2) % np.pi - np.pi / 2
            ox, oy = self.offsets.get(name, (0.0, 0.0)) if with_offsets else (0.0, 0.0)
            out[name] = (float(ctr[0] - ox), float(ctr[1] - oy), yaw, e, False)
        return out


# ---------------- 자체 점검: MuJoCo 위에서 내려다보는 가상 카메라 ----------------
def lying_selftest(env, est, setup, render, rng, n_test, n_enroll, d):
    """쓰러진 과일 인식 점검: 방향 0·부호별 등록 → 몸체 중심 보정 → 쓰러진 영상과 서 있는/쓰러진 섞인 영상으로 평가."""
    for n in env.pieces:                                     # 등록: 과일 하나만, 방향 0 으로 눕혀 놓고 (얼굴 위·아래 각각)
        for sign in (1, -1):
            imgs = []
            for _ in range(n_enroll):
                setup(int(rng.integers(1 << 30)), keep=n, lying=sign, yaws={n: 0.0})
                imgs.append(render())
            est.enroll_lying(n, sign, imgs)
    fit = []
    rng_fit = np.random.default_rng(4321)
    for k in range(24):                                      # 중심 차이는 방향이 다른 쓰러진 영상 24장으로 구한다 (평가와 다른 영상)
        sg = 1 if k % 2 == 0 else -1
        setup(int(rng_fit.integers(1 << 30)), lying=sg)
        fit.append((render(), {n: (d.qpos[env.free_adr[n]], d.qpos[env.free_adr[n] + 1], env.piece_yaw(n), env.lying[n]) for n in env.pieces}))
    est.fit_lying_offsets(fit)
    for title, mode in (("모두 쓰러짐", +1), ("서 있는 것과 쓰러진 것 반반", None)):
        ok = bad = miss = pose_ok = 0
        perr, yerr = [], []
        per_fruit = {}                                       # 과일별·얼굴 위/아래별 방향 오차
        for k in range(n_test):
            setup(int(rng.integers(1 << 30)), lying=(mode if mode is None else (1 if k % 2 == 0 else -1)))
            img = render()
            truth = {n: (d.qpos[env.free_adr[n]], d.qpos[env.free_adr[n] + 1], env.piece_yaw(n), bool(env.lying[n])) for n in env.pieces}
            res = est.estimate(img)
            for n in env.pieces:
                if n not in res:
                    miss += 1
                    continue
                x, y, yaw, e, ly = res[n]
                tx, ty, tyaw, tly = truth[n]
                if np.hypot(x - tx, y - ty) > 0.03:
                    bad += 1
                    continue
                ok += 1
                pose_ok += (ly == tly)
                perr.append(np.hypot(x - tx, y - ty))
                if tly and ly:
                    yerr.append(abs(np.rad2deg(((yaw - tyaw + np.pi / 2) % np.pi) - np.pi / 2)))
                    per_fruit.setdefault((n, env.lying[n]), []).append(yerr[-1])
        total = n_test * len(env.pieces)
        print(f"[{title}] 과일 {total}개: 종류까지 맞게 찾음 {ok} ({ok / total:.0%}), 못 찾음 {miss}, 잘못 짚음 {bad}; 서 있음/쓰러짐 자세까지 맞음 {pose_ok}/{ok}")
        if perr:
            print(f"    위치 오차 평균 {1000 * np.mean(perr):.1f}mm, 90% {1000 * np.percentile(perr, 90):.1f}mm, 최대 {1000 * np.max(perr):.1f}mm")
        if yerr:
            yerr = np.array(yerr)
            print(f"    쓰러진 과일 방향 오차(도, 180도 대칭): 중앙값 {np.median(yerr):.1f}, 90% {np.percentile(yerr, 90):.1f}, 최대 {yerr.max():.1f} | 10도 이내 {np.mean(yerr < 10):.0%}, 20도 이내 {np.mean(yerr < 20):.0%} ({len(yerr)}개)")
            print("    과일별 방향 오차 (얼굴 위 / 얼굴 아래): 개수, 중앙값, 10도 이내 비율, 큰 틀림(30도 초과)의 대표 값")
            for n in env.pieces:
                row = []
                for sg in (1, -1):
                    v = np.array(per_fruit.get((n, sg), []))
                    if len(v) == 0:
                        row.append("      -      ")
                        continue
                    big = v[v > 30]
                    row.append(f"{len(v):2d}개 {np.median(v):5.1f}° {np.mean(v < 10):4.0%}" + (f" 큰틀림{np.median(big):4.0f}°" if len(big) else "           "))
                print(f"      {n:16s} {row[0]} | {row[1]}")


def multiview_selftest(env, est, setup, render_cam, rng, n_test, d, m, mujoco, views=(0, 120, 240), el=-35.0, dist=0.18):
    """다각도 확인 점검 (시뮬레이션). 위에서 본 영상으로 구한 방향 후보가 여럿(그림이 대칭)인 쓰러진 과일을 옆 위쪽 세 방향의 가상 카메라로 본다.
    후보마다 그 방향으로 과일을 놓은 모습을 같은 카메라로 그려 실제 영상과 비교하고, 가장 닮은 방향을 고른다 (합성에 의한 분석).
    구멍은 과일 옆면을 가로지르므로 위에서는 안 보여도 옆에서는 입구가 보인다. 실물에서는 손목 카메라로 이동해 찍은 영상과 과일 3D 모양(meshes/pieces)을 그린 것을 비교하게 된다."""
    from fruit_locator import _free_camera_projection
    W, Hh = m.vis.global_.offwidth, m.vis.global_.offheight
    fovy = float(m.vis.global_.fovy)
    stats, kinds = {}, {}
    for k in range(n_test):
        sg0 = 1 if k % 2 == 0 else -1
        setup(int(rng.integers(1 << 30)), lying=sg0)
        res = est.estimate(render_cam(None))
        cands = dict(est.last_candidates)
        for n, (sg, cl, ctr) in cands.items():
            if n not in res or not res[n][4]:
                continue
            a = env.free_adr[n]
            true_th, true_pos = env.piece_yaw(n), d.qpos[a:a + 2].copy()
            ambiguous = len(cl) > 1
            one_before = abs(np.rad2deg(((cl[0][1] - true_th + np.pi / 2) % np.pi) - np.pi / 2))
            chosen = cl[0][1]
            if ambiguous:
                cams = []
                for az in views:
                    cam = mujoco.MjvCamera()
                    cam.type = mujoco.mjtCamera.mjCAMERA_FREE
                    cam.lookat[:], cam.distance, cam.azimuth, cam.elevation = (ctr[0], ctr[1], 0.012), dist, az, el
                    proj = _free_camera_projection(cam.lookat, dist, az, el, fovy, W, Hh)
                    cams.append((cam, proj(cam.lookat)))
                obs = [render_cam(c).astype(np.float32) for c, _ in cams]
                saved = d.qpos[a:a + 7].copy()
                best = (1e18, chosen)
                off = est.lie_off.get(n, (0.0, 0.0))
                for _, th in cl:
                    env._lay_down(n, th, sg)
                    cth, sth = np.cos(th), np.sin(th)
                    d.qpos[a:a + 2] = [ctr[0] - (cth * off[0] - sth * off[1]), ctr[1] - (sth * off[0] + cth * off[1])]
                    tot = 0.0
                    for (cam, (px, py)), ob in zip(cams, obs):
                        im = render_cam(cam).astype(np.float32)
                        y0, y1, x0, x1 = int(py) - 150, int(py) + 150, int(px) - 150, int(px) + 150
                        tot += np.abs(im[max(y0, 0):y1, max(x0, 0):x1] - ob[max(y0, 0):y1, max(x0, 0):x1]).mean()
                    if tot < best[0]:
                        best = (tot, th)
                d.qpos[a:a + 7] = saved
                d.qpos[a:a + 2] = true_pos
                mujoco.mj_forward(m, d)
                chosen = best[1]
            err = abs(np.rad2deg(((chosen - true_th + np.pi / 2) % np.pi) - np.pi / 2))
            st = stats.setdefault(n, {"n": 0, "amb": 0, "before": [], "after": []})
            st["n"] += 1
            st["amb"] += ambiguous
            st["before"].append(one_before)
            st["after"].append(err)
    print("[다각도 확인] 쓰러진 과일, 위에서만 본 결과(전) → 옆 위쪽 3방향으로 후보를 가린 결과(후)")
    print("    과일              개수  후보여럿  전: 중앙값 / 10도이내   후: 중앙값 / 10도이내")
    allb, alla = [], []
    for n in env.pieces:
        if n not in stats:
            continue
        st = stats[n]
        b, a_ = np.array(st["before"]), np.array(st["after"])
        allb += list(b); alla += list(a_)
        print(f"    {n:16s} {st['n']:3d}  {st['amb']:4d}     {np.median(b):6.1f}° / {np.mean(b < 10):4.0%}        {np.median(a_):6.1f}° / {np.mean(a_ < 10):4.0%}")
    if allb:
        allb, alla = np.array(allb), np.array(alla)
        print(f"    전체            {len(allb):3d}          {np.median(allb):6.1f}° / {np.mean(allb < 10):4.0%}        {np.median(alla):6.1f}° / {np.mean(alla < 10):4.0%}")


def selftest(n_test=30, n_enroll=4, seed=0, verbose=True, zc=0.020, save_dir=None, lying_test=True, multiview=False):
    os.environ.setdefault("MUJOCO_GL", "egl")
    import mujoco
    from fr5_env import FR5SkewerEnv, LAYOUT_X, LAYOUT_Y
    from fruit_locator import Calibration, _free_camera_projection
    W, Hh = 1280, 720
    env = FR5SkewerEnv()
    m, d = env.model, env.data
    m.vis.global_.offwidth, m.vis.global_.offheight = W, Hh
    m.vis.headlight.ambient[:], m.vis.headlight.diffuse[:] = 0.55, 0.75
    lookat, dist, az, el = (0.45, -0.27, 0.02), 0.65, 90, -89.5
    project = _free_camera_projection(lookat, dist, az, el, float(m.vis.global_.fovy), W, Hh)
    renderer = mujoco.Renderer(m, Hh, W)
    cam = mujoco.MjvCamera()
    cam.type = mujoco.mjtCamera.mjCAMERA_FREE
    cam.lookat[:], cam.distance, cam.azimuth, cam.elevation = lookat, dist, az, el
    gx, gy = np.linspace(LAYOUT_X[0] - 0.02, LAYOUT_X[1] + 0.02, 4), np.linspace(LAYOUT_Y[0] - 0.02, LAYOUT_Y[1] + 0.02, 3)
    world = np.array([[x, y] for x in gx for y in gy])
    pix = np.array([project([x, y, zc]) for x, y in world])
    calib = Calibration.fit(pix, world, roi_world=[[LAYOUT_X[0] - 0.05, LAYOUT_Y[0] - 0.05], [LAYOUT_X[1] + 0.05, LAYOUT_Y[1] + 0.05]])

    def render():
        mujoco.mj_forward(m, d)
        renderer.update_scene(d, cam)
        return cv2.cvtColor(renderer.render(), cv2.COLOR_RGB2BGR)

    def setup(seed_, keep=None, lying=0, yaws=None):
        """lying: 0 = 모두 서 있음, +1/-1 = 모두 쓰러짐(얼굴 위/아래), None = 섞음 (lie_prob). yaws: {이름: 방향} 지정."""
        opts = {"n_stacked": 0, "other_n": 0}
        if lying is not None:
            opts["lying"] = {n: lying for n in env.pieces}
        if yaws:
            opts["yaws"] = yaws
        env.reset(seed=seed_, options=opts)
        d.qpos[env.arm_adr] = np.array([0, -1.57, 1.57, -1.57, -1.57, 0])
        if keep is not None:                                 # 한 과일만 남기고 나머지는 시야 밖으로
            for n in env.pieces:
                if n != keep:
                    d.qpos[env.free_adr[n]] = 5.0
    setup(0, keep="__none__")
    background = render()
    est = OverheadPoseEstimator(calib, background)
    rng = np.random.default_rng(seed + 7)
    for n in env.pieces:                                     # 등록: 과일 하나씩 따로 찍기
        imgs = []
        for _ in range(n_enroll):
            setup(int(rng.integers(1 << 30)), keep=n)
            imgs.append(render())
        est.enroll(n, imgs)
    info = json.load(open(os.path.join(HERE, "pieces_info.json")))
    flat = [n for n in env.pieces if (2 * info[n]["half_w"]) / (2 * info[n]["half_t"]) >= 1.6]
    fit_set = []
    rng_fit = np.random.default_rng(seed + 1000)
    for _ in range(20):                                      # 위치 치우침 보정값은 평가와 다른 영상 20장으로 구한다
        setup(int(rng_fit.integers(1 << 30)))
        fit_set.append((render(), {n: (d.qpos[env.free_adr[n]], d.qpos[env.free_adr[n] + 1]) for n in env.pieces}))
    perr0 = []
    rng2 = np.random.default_rng(seed)
    test_imgs = []
    for _ in range(n_test):
        setup(int(rng2.integers(1 << 30)))
        test_imgs.append((render(), {n: (d.qpos[env.free_adr[n]], d.qpos[env.free_adr[n] + 1], env.piece_yaw(n)) for n in env.pieces}))
    for img, tr in test_imgs:                                # 보정값 적용 전 위치 오차
        for n, v in est.estimate(img).items():
            x, y = v[0], v[1]
            if np.hypot(x - tr[n][0], y - tr[n][1]) < 0.03:
                perr0.append(np.hypot(x - tr[n][0], y - tr[n][1]))
    est.fit_offsets(fit_set)
    ident_ok = ident_bad = missing = 0
    perr, yerr, none_flat, round_found = [], [], 0, []
    for img, truth in test_imgs:
        res = est.estimate(img)
        for n in env.pieces:
            if n not in res:
                missing += 1
                continue
            x, y, yaw, e, _ = res[n]
            tx, ty, tyaw = truth[n]
            err = np.hypot(x - tx, y - ty)
            if err > 0.03:                                   # 3cm 넘게 틀리면 다른 과일을 짚은 것
                ident_bad += 1
                continue
            ident_ok += 1
            perr.append(err)
            if n in flat:
                yerr.append(abs(np.rad2deg(((yaw - tyaw + np.pi / 2) % np.pi) - np.pi / 2)))
            else:
                round_found.append(e < 1.4)
    total = n_test * len(env.pieces)
    perr, yerr = np.array(perr), np.array(yerr)
    print(f"위에서 내려다본 가상 카메라: 과일 {len(env.pieces)}종 × {n_test}장 = {total}개 (등록은 종류마다 {n_enroll}장)")
    print(f"  종류까지 맞게 찾음 {ident_ok}/{total} ({ident_ok / total:.0%}), 못 찾음 {missing}, 잘못 짚음(3cm 초과) {ident_bad}")
    if len(perr0):
        print(f"  위치 오차, 과일별 보정값 없음: 평균 {1000 * np.mean(perr0):.1f}mm, 최대 {1000 * np.max(perr0):.1f}mm")
    if len(perr):
        print(f"  위치 오차, 보정값 적용: 평균 {1000 * perr.mean():.1f}mm, 중앙값 {1000 * np.median(perr):.1f}mm, 90% {1000 * np.percentile(perr, 90):.1f}mm, 최대 {1000 * perr.max():.1f}mm")
    nflat = len(flat) * n_test
    print(f"  납작한 과일 {len(flat)}종 방향: 추정 {len(yerr)}개 / 전체 {nflat}개")
    if len(yerr):
        print(f"    방향 오차(도): 중앙값 {np.median(yerr):.1f}, 90% {np.percentile(yerr, 90):.1f}, 최대 {yerr.max():.1f}"
              f"  | 10도 이내 {np.mean(yerr < 10):.0%}, 15도 이내 {np.mean(yerr < 15):.0%}, 30도 이내 {np.mean(yerr < 30):.0%}")
    if round_found:
        print(f"  둥근 과일은 길쭉하지 않다고 판단한 비율 {np.mean(round_found):.0%} (방향 0 으로 둠)")
    if lying_test:
        lying_selftest(env, est, setup, render, rng, n_test, n_enroll, d)
    if multiview and lying_test:
        def render_cam(c):
            mujoco.mj_forward(m, d)
            renderer.update_scene(d, c or cam)
            return cv2.cvtColor(renderer.render(), cv2.COLOR_RGB2BGR)
        multiview_selftest(env, est, setup, render_cam, np.random.default_rng(99), 24, d, m, mujoco)
    if save_dir:                                             # 사용법 연습용 샘플: 빈 바닥, 과일 사진, 보정, 등록, 정답
        os.makedirs(save_dir, exist_ok=True)
        cv2.imwrite(os.path.join(save_dir, "background.png"), background)
        cv2.imwrite(os.path.join(save_dir, "scene.png"), test_imgs[0][0])
        calib.save(os.path.join(save_dir, "overhead_calib.json"))
        est.save(os.path.join(save_dir, "overhead_enroll.npz"))
        json.dump({k: list(v) for k, v in test_imgs[0][1].items()}, open(os.path.join(save_dir, "truth.json"), "w"), indent=1)
        print(f"샘플 저장: {save_dir}/")
    return est, calib, background


def _enroll_cli(folder, bg_path, calib_path):
    from fruit_locator import Calibration
    bg, calib = cv2.imread(bg_path), Calibration.load(calib_path)
    est = OverheadPoseEstimator(calib, bg)
    for f in sorted(os.listdir(folder)):
        name, ext = os.path.splitext(f)
        if ext.lower() in (".png", ".jpg", ".jpeg"):
            est.enroll(name, [cv2.imread(os.path.join(folder, f))])
            print(f"  등록: {name}")
    est.save()
    print(f"저장: {ENROLL_FILE} ({len(est.hists)}종)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("image", nargs="?")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--no-lying", action="store_true", help="--selftest 때 쓰러진 과일 점검을 건너뜀")
    ap.add_argument("--multiview", action="store_true", help="--selftest 때 다각도(옆 위쪽 3방향) 확인으로 쓰러진 과일 방향 후보를 가리는 점검도 함")
    ap.add_argument("--enroll", metavar="DIR")
    ap.add_argument("--background")
    ap.add_argument("--calib", default=os.path.join(HERE, "overhead_calib.json"))
    ap.add_argument("--enroll-file", default=ENROLL_FILE)
    ap.add_argument("--out")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--save-sample", metavar="DIR", help="--selftest 때 연습용 샘플 사진/보정/등록 파일을 저장")
    ap.add_argument("--fit-offsets", metavar="TRUTH_JSON",
                    help='과일별 위치 치우침을 구해 등록 파일에 저장. TRUTH_JSON = {"사진.png": {"strawberry": [x, y], ...}, ...} (실제 위치를 자로 잰 값)')
    a = ap.parse_args()
    if a.fit_offsets:
        from fruit_locator import Calibration
        if not a.background:
            sys.exit("--background (빈 바닥 사진) 이 필요합니다.")
        hists, _ = OverheadPoseEstimator.load(a.enroll_file)
        est = OverheadPoseEstimator(Calibration.load(a.calib), cv2.imread(a.background), hists)
        truth = json.load(open(a.fit_offsets))
        offs = est.fit_offsets([(cv2.imread(p), t) for p, t in truth.items()])
        est.save(a.enroll_file)
        print("과일별 치우침(mm):", {n: (round(1000 * x, 1), round(1000 * y, 1)) for n, (x, y) in offs.items()})
        sys.exit(0)
    if a.selftest:
        selftest(save_dir=a.save_sample, lying_test=not a.no_lying, multiview=a.multiview)
    elif a.enroll:
        if not a.background:
            sys.exit("--background (빈 바닥 사진) 이 필요합니다.")
        _enroll_cli(a.enroll, a.background, a.calib)
    elif a.image:
        from fruit_locator import Calibration
        if not a.background:
            sys.exit("--background (빈 바닥 사진) 이 필요합니다.")
        img, bg = cv2.imread(a.image), cv2.imread(a.background)
        if img is None or bg is None:
            sys.exit("사진을 읽을 수 없습니다.")
        hists, offs = OverheadPoseEstimator.load(a.enroll_file)
        est = OverheadPoseEstimator(Calibration.load(a.calib), bg, hists, offs)
        est.load_lying(a.enroll_file)
        res = est.estimate(img)
        for n, (x, y, yaw, e, ly) in res.items():
            print(f"  {n:16s} x {x:.3f}  y {y:.3f}  방향 {np.rad2deg(yaw):+6.1f}°  (길쭉함 {e:.2f}){'  쓰러짐' if ly else ''}")
        if a.out:
            json.dump({n: [x, y, yaw, bool(ly)] for n, (x, y, yaw, e, ly) in res.items()}, open(a.out, "w"), indent=1)
            print("저장:", a.out)
    else:
        ap.print_help()
