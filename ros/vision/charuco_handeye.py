#!/usr/bin/env python3
"""ChArUco 보드로 손-눈 보정(손목 D435): 카메라가 손목(TCP)에 어떻게 붙어 있는지 구한다.

보드는 평평하게 고정하고 끝까지 움직이지 않는다. 계산은 OpenCV(CharucoDetector, solvePnP, calibrateHandEye).
로봇은 C++ 도구(pose_tool, nudge_tool)로만 다룬다.

  python3 charuco_handeye.py view                   # D435 화면 + 검출된 모서리
  python3 charuco_handeye.py capture                # 지금 자세에서 한 장 (팔이 멈춰 있어야 한다)
  python3 charuco_handeye.py plan --ref 1           # 1번 사진 자세를 기준으로 촬영 자세 목록 (이동 안 함)
  python3 charuco_handeye.py auto --confirm-motion  # 목록대로 이동·촬영. 팔이 움직인다! 남은 고장은 첫 이동 때 지워진다
  python3 charuco_handeye.py solve                  # 계산하고 기존 handeye.json 과 비교
결과: results/charuco_handeye/, handeye_charuco.json (기존 handeye.json 은 안 바꾼다)
영상이 다른 PC 에 있으면: ROS_DOMAIN_ID=87 ROS_LOCALHOST_ONLY=0 FR5_COMPRESSED=1
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from handeye import HandEye, rpy_to_matrix
from settings import VisionSettings

SQUARES = (6, 9)          # 가로, 세로 칸 수
SQUARE_MM = 25.0          # 2026-11-29 실측
MARKER_MM = 18.0          # 사진 비율로 어림. 자세 계산에는 칸 모서리만 쓴다
DICTIONARY = cv2.aruco.DICT_4X4_50
MIN_CORNERS = 8
MAX_RMS_PX = 1.0
HERE = Path(__file__).resolve().parent

# 자동 촬영의 안전 범위: 기준 사진 자세에서 벗어날 수 있는 거리 [mm]. 보드를 옮겨도 그 자리 근처에서만 움직인다.
XY_REACH = 200.0
Z_BELOW, Z_ABOVE = 140.0, 60.0
Z_FLOOR = 300.0           # TCP 는 어떤 경우에도 이 아래로 가지 않는다
J1_STOP = 173.0
VELOCITY = 10
# (보드 중심을 도는 기울기 x, y, 시선축 회전) [deg]. 첫 항목은 고장 난 이동의 출발 자세라, 되돌아가는 길이 지나온 직선이다.
ORBITS = [(20, 0, 0), (14, 14, 0), (14, -14, 0), (18, 0, 30), (10, 10, 50), (24, 8, 0), (0, 20, 0), (0, 0, 35),
          (20, 0, -30), (14, 14, -35), (14, -14, 35), (24, -8, 20), (8, 20, -25), (8, -20, 25), (22, 6, 45),
          (6, -14, 0), (18, 12, 25), (10, -8, -35)]


def board() -> "cv2.aruco.CharucoBoard":
    return cv2.aruco.CharucoBoard(SQUARES, SQUARE_MM, MARKER_MM, cv2.aruco.getPredefinedDictionary(DICTIONARY))


def camera_matrix(k: dict) -> np.ndarray:
    return np.array([[k["fx"], 0, k["cx"]], [0, k["fy"], k["cy"]], [0, 0, 1]], float)


def detect(gray: np.ndarray, k: np.ndarray):
    """(모서리, 번호, rvec, tvec, 재투영 rms). 보드가 모자라면 None."""
    b = board()
    corners, ids, _, _ = cv2.aruco.CharucoDetector(b).detectBoard(gray)
    if ids is None or len(ids) < MIN_CORNERS:
        return None
    obj = b.getChessboardCorners()[ids.ravel()].astype(float)
    img = corners.reshape(-1, 2).astype(float)
    ok, rvec, tvec = cv2.solvePnP(obj, img, k, None, flags=cv2.SOLVEPNP_ITERATIVE)
    if not ok:
        return None
    proj, _ = cv2.projectPoints(obj, rvec, tvec, k, None)
    rms = float(np.sqrt(np.mean(np.sum((proj.reshape(-1, 2) - img) ** 2, axis=1))))
    return img, ids.ravel(), rvec.ravel(), tvec.ravel(), rms


# ---- 로봇 (C++ 도구) ----

def tool(*args: str) -> str:
    sys.path.insert(0, str(HERE / "kitting"))
    import fr5_client
    sock = fr5_client.default_socket()
    if os.path.exists(sock):
        os.environ["FR5_SERVER_SOCK"] = sock
        os.environ.setdefault("FR5_GRIPPER_INDEX", "1")
    result = fr5_client.run(list(args), timeout=200)
    return result.stdout + (result.stderr or "")


def robot_state() -> dict:
    out = tool("pose_tool", "show")
    numbers = {key: [float(v) for v in re.findall(r"-?\d+\.\d+", next((l for l in out.splitlines() if l.startswith(key)), ""))]
               for key in ("관절", "TCP 위치", "TCP 자세")}
    if len(numbers["관절"]) != 6 or len(numbers["TCP 위치"]) != 3 or len(numbers["TCP 자세"]) != 3:
        sys.exit("로봇 상태를 읽지 못했습니다:\n" + out)
    return {"joints": numbers["관절"], "tcp": numbers["TCP 위치"] + numbers["TCP 자세"],
            "stopped": "운동 상태 1" in out, "fault_free": "고장 코드 0/0" in out}


def reachable(tcp: list) -> bool:
    """이동하지 않고 역운동학 해가 있는지만 본다."""
    keys = ("--ax", "--ay", "--az", "--arx", "--ary", "--arz")
    out = tool("nudge_tool", "to", *[f"{k}={v:.2f}" for k, v in zip(keys, tcp)], "--min-z=200", "--max-travel=600")
    return "역운동학 해: 있음" in out


def move(tcp: list, floor: float) -> None:
    """직선 이동. 도착하지 못했거나 고장이 나면 종료."""
    keys = ("--ax", "--ay", "--az", "--arx", "--ary", "--arz")
    out = tool("nudge_tool", "to", *[f"{k}={v:.2f}" for k, v in zip(keys, tcp)], f"--min-z={floor:.1f}",
               "--max-travel=450", "--vel", str(VELOCITY), "--auto-mode", "--confirm-motion")
    if "도착" not in out:
        sys.exit("중단: 이동 실패\n" + out[-600:])
    state = robot_state()
    if not state["fault_free"]:
        sys.exit("중단: 컨트롤러 고장")
    if abs(state["joints"][0]) > J1_STOP:
        sys.exit("중단: 관절 1 이 한계에 가깝습니다 (%.1f 도)" % state["joints"][0])


# ---- 촬영 ----

def grab_color(settings: VisionSettings) -> np.ndarray:
    """새로 들어온 컬러 영상 (묵은 영상을 피하려고 몇 장 흘려 보낸 뒤)."""
    import rclpy
    from camera_stream import CameraStream
    rclpy.init()
    stream = CameraStream(settings)
    try:
        seen, last, deadline = 0, None, time.time() + settings.grab_timeout_s
        while seen < 5:
            if time.time() > deadline:
                sys.exit("카메라 영상이 안 옵니다. ROS_DOMAIN_ID 와 카메라 노드를 확인하세요.")
            stream.spin_once(0.1)
            if stream.color is not None and stream.color is not last:
                last, seen = stream.color, seen + 1
        return last.copy()
    finally:
        stream.destroy_node()
        rclpy.shutdown()


def load(out_dir: Path) -> list:
    return [json.loads(p.read_text()) for p in sorted(out_dir.glob("sample_*.json"))]


def capture_once(out_dir: Path, settings: VisionSettings):
    """(저장했는가, 설명)."""
    before = robot_state()
    if not before["stopped"]:
        return False, "팔이 멈춰 있지 않습니다"
    bgr = grab_color(settings)
    after = robot_state()
    if np.abs(np.subtract(after["tcp"], before["tcp"])).max() > 0.3:
        return False, "찍는 동안 팔이 움직였습니다"
    he = HandEye.load(settings.handeye_path, width=bgr.shape[1])
    found = detect(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), camera_matrix(he.k))
    if found is None:
        return False, "보드 모서리가 모자랍니다"
    img, ids, rvec, tvec, rms = found
    if rms > MAX_RMS_PX:
        return False, "재투영 오차 %.2f px 가 큽니다" % rms
    out_dir.mkdir(parents=True, exist_ok=True)
    n = 1 + max([int(p.stem.split("_")[1]) for p in out_dir.glob("sample_*.json")], default=0)
    (out_dir / f"sample_{n:02d}.json").write_text(json.dumps(
        {"tcp": before["tcp"], "width": bgr.shape[1], "corners": img.tolist(), "ids": ids.tolist(),
         "rvec": rvec.tolist(), "tvec": tvec.tolist(), "rms_px": rms}))
    cv2.aruco.drawDetectedCornersCharuco(bgr, img.reshape(-1, 1, 2).astype(np.float32), ids.reshape(-1, 1))
    cv2.imwrite(str(out_dir / f"sample_{n:02d}.png"), bgr)
    return True, "%d번 저장: 모서리 %d개, 재투영 %.2f px, 거리 %.0f mm" % (n, len(ids), rms, np.linalg.norm(tvec))


def capture(out_dir: Path, settings: VisionSettings, args) -> None:
    saved, text = capture_once(out_dir, settings)
    print(text)
    if not saved:
        sys.exit(1)


def view(out_dir: Path, settings: VisionSettings, args) -> None:
    """D435 실시간 화면에 검출된 보드 모서리를 그려 보여 준다 (q 로 종료). 로봇에는 접속하지 않는다."""
    import rclpy
    from camera_stream import CameraStream
    title = "D435 - ChArUco board (q: quit)"
    rclpy.init()
    stream = CameraStream(settings)
    cv2.namedWindow(title, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(title, 1280, 720)
    last = None
    try:
        while True:
            stream.spin_once(0.05)
            if stream.color is not None and stream.color is not last:
                last = stream.color
                shown = last.copy()
                k = camera_matrix(HandEye.load(settings.handeye_path, width=shown.shape[1]).k)
                found = detect(cv2.cvtColor(shown, cv2.COLOR_BGR2GRAY), k)
                if found:
                    img, ids = found[0], found[1]
                    cv2.aruco.drawDetectedCornersCharuco(shown, img.reshape(-1, 1, 2).astype(np.float32), ids.reshape(-1, 1))
                    text, color = "corners %d/40  saved %d" % (len(ids), len(load(out_dir))), (0, 160, 0)
                else:
                    text, color = "board not enough  saved %d" % len(load(out_dir)), (0, 0, 255)
                cv2.rectangle(shown, (0, shown.shape[0] - 50), (shown.shape[1], shown.shape[0]), (255, 255, 255), -1)
                cv2.putText(shown, text, (16, shown.shape[0] - 14), cv2.FONT_HERSHEY_SIMPLEX, 1.0, color, 2)
                cv2.imshow(title, shown)
            if cv2.waitKey(1) & 0xFF == ord("q") or cv2.getWindowProperty(title, cv2.WND_PROP_VISIBLE) < 1:
                return
    finally:
        cv2.destroyAllWindows()
        stream.destroy_node()
        rclpy.shutdown()


# ---- 자동 촬영 자세 ----

def board_points(sample: dict, r_tc: np.ndarray, t_c: np.ndarray, points: np.ndarray) -> np.ndarray:
    """보드 위 점들을 이 자세와 보정값으로 로봇 좌표 [mm] 로. 보정이 맞으면 자세마다 같아야 한다."""
    r_ct = cv2.Rodrigues(np.array(sample["rvec"], float))[0]
    in_cam = points @ r_ct.T + np.array(sample["tvec"], float)
    r_bt = rpy_to_matrix(*sample["tcp"][3:])
    return (in_cam @ r_tc.T + t_c) @ r_bt.T + np.array(sample["tcp"][:3], float)


def matrix_to_rpy(r: np.ndarray) -> list:
    return [float(np.degrees(np.arctan2(r[2, 1], r[2, 2]))), float(np.degrees(-np.arcsin(r[2, 0]))),
            float(np.degrees(np.arctan2(r[1, 0], r[0, 0])))]


def orbit_poses(sample: dict, he: HandEye) -> list:
    """보드 중심이 화면의 같은 자리에 남도록, 기준 자세를 보드 중심 둘레로 돌린 TCP 자세 목록."""
    center = board_points(sample, he.r_tc, he.t_c, board().getChessboardCorners().astype(float)).mean(axis=0)
    r_bt = rpy_to_matrix(*sample["tcp"][3:])
    camera = np.array(sample["tcp"][:3]) + r_bt @ he.t_c
    ray = (center - camera) / np.linalg.norm(center - camera)
    rot = lambda axis, deg: cv2.Rodrigues(np.array(axis, float) * np.radians(deg))[0]
    plan = []
    for tilt_x, tilt_y, roll in ORBITS:
        q = rot([1, 0, 0], tilt_x) @ rot([0, 1, 0], tilt_y) @ rot(ray, roll)
        for distance in (440.0, 480.0, 520.0, 560.0):
            position = center + (q @ (camera - center)) * distance / np.linalg.norm(camera - center)
            r_new = q @ r_bt
            tcp = position - r_new @ he.t_c
            dx, dy, dz = tcp - np.array(sample["tcp"][:3])
            if abs(dx) <= XY_REACH and abs(dy) <= XY_REACH and -Z_BELOW <= dz <= Z_ABOVE and tcp[2] >= Z_FLOOR:
                plan.append([round(float(v), 2) for v in [*tcp, *matrix_to_rpy(r_new)]])
                break
    return plan


def plan(out_dir: Path, settings: VisionSettings, args) -> None:
    sample = json.loads((out_dir / f"sample_{args.ref:02d}.json").read_text())
    poses = orbit_poses(sample, HandEye.load(settings.handeye_path, width=sample["width"]))
    poses = [p for p in poses if reachable(p)]
    if len(poses) < 8:
        sys.exit("안전 범위에 드는 자세가 %d개뿐입니다." % len(poses))
    # 기준 자세를 처음과 끝에 넣어, 시작할 때 지금 자리가 기준 근처인지 확인하고 끝나면 돌아온다
    (out_dir / "plan.json").write_text(json.dumps({"ref_tcp": sample["tcp"], "poses": poses}))
    for i, p in enumerate(poses, 1):
        print("%2d  x %6.0f y %5.0f z %4.0f | rx %6.1f ry %5.1f rz %6.1f" % (i, *p))
    print("자세 %d개. 저장: %s" % (len(poses), out_dir / "plan.json"))


def auto(out_dir: Path, settings: VisionSettings, args) -> None:
    saved_plan = json.loads((out_dir / "plan.json").read_text())
    poses, ref = saved_plan["poses"], saved_plan["ref_tcp"]
    now = robot_state()["tcp"]
    if np.linalg.norm(np.subtract(now[:3], ref[:3])) > 100.0:
        sys.exit("지금 위치가 기준 자세에서 100 mm 넘게 떨어져 있습니다. 보드를 새로 찍고 plan 을 다시 하세요.")
    floor = max(Z_FLOOR - 5.0, min(p[2] for p in poses + [ref]) - 5.0)
    if not args.confirm_motion:
        sys.exit("팔이 움직입니다. 계획을 확인한 뒤 --confirm-motion 을 붙이세요.")
    for i, pose in enumerate(poses, 1):
        move(pose, floor)
        time.sleep(1.0)
        saved, text = capture_once(out_dir, settings)
        print("[%d/%d] %s%s" % (i, len(poses), "" if saved else "건너뜀: ", text), flush=True)
    move(ref, floor)
    print("끝 (기준 자세로 돌아옴)")


# ---- 계산 ----

def solve_handeye(samples: list, method=cv2.CALIB_HAND_EYE_PARK):
    """R_tc, t_c (카메라 → TCP). HandEye 의 규칙과 같다."""
    r_g = [rpy_to_matrix(*s["tcp"][3:]) for s in samples]
    t_g = [np.array(s["tcp"][:3], float) for s in samples]
    r_t = [cv2.Rodrigues(np.array(s["rvec"], float))[0] for s in samples]
    t_t = [np.array(s["tvec"], float) for s in samples]
    r, t = cv2.calibrateHandEye(r_g, t_g, r_t, t_t, method=method)
    return r, t.ravel()


def refine(samples: list, k: np.ndarray, r_tc: np.ndarray, t_c: np.ndarray, iterations: int = 60):
    """화면 재투영 오차가 최소가 되게 (손-눈 6, 보드 위치 6)을 함께 다시 맞춘다 (Levenberg-Marquardt).
    OpenCV calibrateHandEye 의 값은 시작값으로만 쓴다. 반환: R_tc, t_c, 사진별 재투영 오차 [px]."""
    points = board().getChessboardCorners().astype(float)
    to_matrix = lambda v: cv2.Rodrigues(np.asarray(v, float))[0]
    to_vector = lambda r: cv2.Rodrigues(r)[0].ravel()

    def residuals(p):
        r_h, t_h, r_b, t_b = to_matrix(p[0:3]), p[3:6], to_matrix(p[6:9]), p[9:12]
        out = []
        for s in samples:
            r_g = rpy_to_matrix(*s["tcp"][3:])
            in_cam = (points @ r_b.T + t_b - (np.array(s["tcp"][:3]) + r_g @ t_h)) @ (r_g @ r_h)
            projected = in_cam[:, :2] / in_cam[:, 2:] * [k[0, 0], k[1, 1]] + [k[0, 2], k[1, 2]]
            out.append((projected[s["ids"]] - np.array(s["corners"])).ravel())
        return out

    # 시작값: 처음 손-눈 값으로 본 보드 점의 평균에 보드를 맞춘다 (Kabsch)
    mean_points = np.mean([board_points(s, r_tc, t_c, points) for s in samples], axis=0)
    u, _, vt = np.linalg.svd((points - points.mean(0)).T @ (mean_points - mean_points.mean(0)))
    r_b = vt.T @ np.diag([1, 1, np.sign(np.linalg.det(vt.T @ u.T))]) @ u.T
    p = np.hstack([to_vector(r_tc), t_c, to_vector(r_b), mean_points.mean(0) - r_b @ points.mean(0)])
    damping = 1e-2
    for _ in range(iterations):
        error = np.concatenate(residuals(p))
        jacobian = np.empty((len(error), 12))
        for j in range(12):
            delta = np.zeros(12)
            delta[j] = 1e-6 if j in (0, 1, 2, 6, 7, 8) else 1e-4
            jacobian[:, j] = (np.concatenate(residuals(p + delta)) - error) / delta[j]
        normal = jacobian.T @ jacobian
        step = np.linalg.solve(normal + damping * np.diag(np.diag(normal)), -jacobian.T @ error)
        if np.sum(np.concatenate(residuals(p + step)) ** 2) < np.sum(error ** 2):
            p, damping = p + step, damping / 3
        else:
            damping *= 5
        if np.linalg.norm(step) < 1e-9:
            break
    per_sample = [float(np.sqrt(np.mean(np.sum(x.reshape(-1, 2) ** 2, 1)))) for x in residuals(p)]
    return to_matrix(p[0:3]), p[3:6], per_sample


def fit(samples: list, k: np.ndarray):
    r, t = solve_handeye(samples)
    return refine(samples, k, r, t)


def spread(samples: list, r_tc: np.ndarray, t_c: np.ndarray):
    """보드 점이 자세마다 얼마나 흩어지는지 [mm]: (평균, 최대)."""
    points = board().getChessboardCorners().astype(float)
    all_points = np.stack([board_points(s, r_tc, t_c, points) for s in samples])
    error = np.linalg.norm(all_points - all_points.mean(axis=0), axis=2)
    return float(error.mean()), float(error.max())


def leave_one_out(samples: list, k: np.ndarray) -> float:
    """한 자세를 빼고 푼 값으로 그 자세를 예측한 오차의 평균 [mm]."""
    points = board().getChessboardCorners().astype(float)
    errors = []
    for i, held in enumerate(samples):
        rest = samples[:i] + samples[i + 1:]
        r, t, _ = fit(rest, k)
        expected = np.mean([board_points(s, r, t, points) for s in rest], axis=0)
        errors.append(np.linalg.norm(board_points(held, r, t, points) - expected, axis=1).mean())
    return float(np.mean(errors))


def solve(out_dir: Path, settings: VisionSettings, args) -> None:
    samples = load(out_dir)
    if len(samples) < 8:
        sys.exit("자료가 %d개입니다. 15개 안팎(최소 8개)이 필요합니다." % len(samples))
    old = HandEye.load(settings.handeye_path, width=samples[0]["width"])
    k = camera_matrix(old.k)
    first_r, first_t = solve_handeye(samples)
    r, t, per_sample = refine(samples, k, first_r, first_t)
    mean, worst = spread(samples, r, t)
    loo = leave_one_out(samples, k)
    print("같은 자료로 비교 (보드 점이 자세마다 흩어지는 정도, 자세 %d개)" % len(samples))
    print("  기존 handeye.json        : 평균 %.2f / 최대 %.2f mm" % spread(samples, old.r_tc, old.t_c))
    print("  OpenCV calibrateHandEye : 평균 %.2f / 최대 %.2f mm" % spread(samples, first_r, first_t))
    print("  + 재투영 최적화          : 평균 %.2f / 최대 %.2f mm, 하나 빼고 확인 %.2f mm" % (mean, worst, loo))
    print("  재투영 오차 평균 %.2f / 최대 %.2f px" % (np.mean(per_sample), np.max(per_sample)))
    print("  카메라 위치 t_c : 기존 %s -> 새 %s mm" % (np.round(old.t_c, 1).tolist(), np.round(t, 1).tolist()))
    data = json.loads(Path(settings.handeye_path).read_text())
    data.update(R_tc=r.tolist(), t_c=t.tolist(),
                note="ChArUco %dx%d (%.0f mm) 손-눈 보정, 자세 %d개, calibrateHandEye(PARK) 후 재투영 최적화. "
                     "흩어짐 평균 %.2f mm, 하나 빼고 %.2f mm. %s"
                % (*SQUARES, SQUARE_MM, len(samples), mean, loo, time.strftime("%Y-%m-%d %H:%M")))
    output = HERE / "handeye_charuco.json"
    output.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    print("저장: %s (기존 handeye.json 은 그대로)" % output)


def main() -> None:
    commands = {"view": view, "capture": capture, "plan": plan, "auto": auto, "solve": solve}
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=list(commands))
    parser.add_argument("--dir", type=Path, help="자료 폴더 (기본 results/charuco_handeye)")
    parser.add_argument("--ref", type=int, default=1, help="plan: 기준으로 삼을 사진 번호")
    parser.add_argument("--confirm-motion", action="store_true", help="auto: 실제로 움직인다")
    args = parser.parse_args()
    settings = VisionSettings.from_env()
    commands[args.command](args.dir or settings.results_dir / "charuco_handeye", settings, args)


if __name__ == "__main__":
    main()
