"""카드를 보여주면 카드에 그려진 과일 5개를 같은 순서로 꼬챙이 하나에 꿴다. (시뮬레이션)

실물 카드 한 장에는 꼬챙이 2줄이 있지만, 카드를 반으로 잘라 한 줄씩 보여 주고 꼬챙이도 하나만 설치한다.
그래서 카드는 반쪽 40장이다: cards/card_01_l.png (원래 카드 1번의 왼쪽 줄), card_01_r.png (오른쪽 줄) ... card_20_r.png.
과일 순서는 cards.json (아래→위 = 꿰는 순서). 한 번에 반쪽 한 장만 인식시킨다.
로봇은 "과일 하나를 집어 꼬챙이에 꿰고 놓는" 동작을 카드 순서대로 5번 이어서 한다. 한 개를 꿴 뒤에는 팔을 위로 빼서
시작 자세로 돌아온 다음 다음 과일로 넘어간다.

사용법
  python3 skewer_card.py card_06_l               # 반쪽 카드 이름으로 지정 ("6L", "06l" 도 됨). 과일 위치는 무작위 배치
  python3 skewer_card.py card_15_r --seed 3 --view # MuJoCo 창으로 보기
  python3 skewer_card.py card_09_l --positions pos.json   # 카메라가 알려준 과일 위치 사용 (아래 형식)
  python3 skewer_card.py --seq kiwi,lemon,grape,orange,cracker   # 카드 없이 순서를 직접 지정 (아래→위)
  python3 skewer_card.py --image 카드사진.png --fruit-image 과일사진.png     # 카드와 과일 위치를 사진으로 인식해서 꿰기
  python3 skewer_card.py --camera 0 --fruit-image 과일사진.png --dry-run     # 웹캠으로 카드를 읽고 순서·위치만 확인 (로봇은 안 움직임)
  python3 skewer_card.py --list                  # 반쪽 카드 40장의 과일 순서
  python3 skewer_card.py --test-all              # 반쪽 카드 40장을 하나씩 모두 실행해 성공 여부 확인
옵션: --model <zip>   ("expert" 면 학습 모델 대신 규칙 기반 전문가로 실행. 기본 checkpoints_rand/best_model.zip, 없으면 checkpoints_rand/latest.zip, 없으면 fr5_bc.zip)

pos.json 형식:  {"strawberry": [0.31, -0.22], "lemon": [0.55, -0.35], ...}   (모형 이름 → 바닥 x, y 미터, 로봇 베이스 기준)
  - 안 준 모형은 원래 고정 배치 위치에 남는다 (서로 겹치지 않게 주의).

다른 코드에서 쓸 때 (카메라 인식 코드가 호출하는 자리)
  from skewer_card import run_card
  ok, info = run_card("card_06_l", positions={"strawberry": (0.31, -0.22), ...})

성공 판정: 5개를 모두 놓았고, 실제 꼬챙이에 꽂힌 순서(구멍 높이 순)가 카드와 같을 때.

한계 (중요)
  - 카메라로 카드 그림을 읽는 인식 단계는 따로 만들어야 한다. 이 파일은 "카드 번호(또는 과일 순서) → 로봇 동작" 부분만 담당한다.
  - 시뮬레이션은 정답 좌표를 주지만 실제 카메라 좌표에는 오차가 있다. 꿰기 허용오차는 4mm 라서 실제 환경에서는 별도 검증이 필요하다.
  - 과일 모형이 서로 겹치지 않고 떨어져 놓여 있다고 가정한다 (최소 간격 6.5cm, fr5_env.py 의 MIN_GAP).
"""
import argparse
import json
import os
import sys
import time

import numpy as np
from stable_baselines3 import PPO

from fr5_env import DEFAULT_PERC_NOISE, SKEWERS, FR5SkewerEnv, expert_action

CARDS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cards.json")


def _norm(s):
    return str(s).strip().lower().replace(" ", "").replace("_", "").replace("-", "")


def load_cards(path=CARDS_FILE):
    """cards.json 의 카드 20장 → 과일 순서(아래→위). 파일을 고치면 바로 반영된다."""
    return json.load(open(path, encoding="utf-8"))["cards"]


def card_to_lines(card):
    """반쪽 카드 → [줄 하나] (아래→위 과일 이름 목록). 줄이 여러 개인 카드(cards.json 에 [[..],[..]] 로 적은 것)도 읽는다."""
    cards = load_cards()
    lookup = {}
    for name, seq in cards.items():
        lookup[_norm(name)] = seq
        digits = "".join(ch for ch in name if ch.isdigit())
        side = name.rsplit("_", 1)[-1].lower()
        if digits:                                       # "card_07_l" 은 "7l", "07l" 로도 인식
            lookup[digits + side] = lookup[(digits.lstrip("0") or "0") + side] = seq
    key = _norm(card)
    if key not in lookup:
        raise ValueError(f"모르는 카드: {card!r}. 카드 목록은 python3 skewer_card.py --list")
    seq = lookup[key]
    return [list(x) for x in seq] if seq and isinstance(seq[0], list) else [list(seq)]


def parse_lines(text):
    """"a,b,c,d,e/f,g,h,i,j" → [[a..e],[f..j]]. / 가 없으면 줄 하나."""
    return [[x.strip() for x in line.split(",") if x.strip()] for line in text.split("/")]


def find_model(path=None):
    for p in ([path] if path else []) + ["checkpoints_rand/best_model.zip", "checkpoints_rand/latest.zip", "fr5_bc.zip"]:
        if p and os.path.exists(p):
            return p
    raise FileNotFoundError("모델 파일이 없습니다. train_ppo.py 또는 bc_pretrain.py 를 먼저 실행하세요.")


def stack_order_on_rod(env, k=0):
    """실제로 k 번 꼬챙이에 꽂힌 모형들을 구멍 높이가 낮은 것부터 나열한다 (막대 축에서 6mm 이내인 것만)."""
    found = []
    for n in env.pieces:
        s = env.site(n)
        if np.linalg.norm(s[:2] - env.axis_xy(s[2], k)) < 0.006 and s[2] > 0.04:
            found.append((float(env.data.xpos[env.body_id[n]][2]), n))      # 몸체 중심 높이로 순서를 정한다 (뒤집혀 꽂힌 과일은 구멍 높이가 달라지므로)
    return [n for _, n in sorted(found)]


def run_sequence(lines, positions=None, model=None, seed=None, view=False, noise=False, retries=2, act_noise=0.0):
    """줄마다 과일 순서(아래→위)대로 꼬챙이에 꿴다 (0번 줄 → 1번 줄). 반환: (모두 맞게 꿰었는가, 정보 dict)."""
    if lines and isinstance(lines[0], str):
        lines = [lines]                                  # 줄 하나만 준 경우
    lines = [list(x) for x in lines]
    assert len(lines) <= len(SKEWERS), f"꼬챙이는 {len(SKEWERS)}개인데 줄이 {len(lines)}개입니다"
    use_expert = model == "expert"                       # 학습 모델 대신 규칙 기반 전문가로 실행 (시험용)
    model_path = "expert" if use_expert else find_model(model if isinstance(model, str) else None)
    policy = None if use_expert else (model if isinstance(model, PPO) else PPO.load(model_path, device="cpu"))
    env = FR5SkewerEnv(perc_noise=DEFAULT_PERC_NOISE if noise else None)   # noise=True: 카메라 인식 오차를 섞음
    act_rng = np.random.default_rng(0 if seed is None else seed)           # act_noise>0: 매 스텝 행동에 이 크기의 정규분포 오차를 더한다 (eval_noise.py 와 같은 방식, 크기는 고정)
    plan = [(k, p) for k, line in enumerate(lines) for p in line]        # (꼬챙이 번호, 과일) 꿰는 순서
    opts = {"target": plan[0][1], "skewer": plan[0][0], "stack": []}
    if positions:
        opts["positions"] = {k: tuple(v) for k, v in positions.items()}
    obs, _ = env.reset(seed=seed, options=opts)
    viewer = None
    if view:
        import mujoco.viewer
        viewer = mujoco.viewer.launch_passive(env.model, env.data)

        def tick():
            viewer.sync()
            time.sleep(0.05)
        env.on_step = tick
    results, steps = [], 0
    try:
        for i, (k, piece) in enumerate(plan):
            if i > 0:
                steps += env.retreat()
                obs = env.advance(piece, skewer=k)
            info = {}
            for attempt in range(retries + 1):             # 실패하면 팔을 빼고 같은 과일을 다시 시도 (카메라가 과일이 꼬챙이에 없음을 알아본다고 가정)
                if attempt > 0:
                    steps += env.retreat()
                    obs = env.restart_attempt()
                for _ in range(env.max_steps):
                    act = expert_action(env) if use_expert else policy.predict(obs, deterministic=True)[0]
                    if act_noise > 0:
                        act = np.clip(np.asarray(act, np.float64) + act_rng.normal(0.0, act_noise, np.shape(act)), -1, 1)
                    obs, _, term, trunc, info = env.step(act)
                    if viewer is not None and not viewer.is_running():
                        break
                    if term or trunc:
                        break
                steps += env.t
                if info.get("is_success"):
                    break
                if env.on_rod_correctly() or np.linalg.norm(env.site()[:2] - env.axis_xy(env.site()[2])) < 0.02:
                    break                                   # 막대에 끼었거나 걸쳐 있으면 재시도로 풀 수 없다 (막대 위 과일을 건드릴 수 있음)
            results.append((piece, bool(info.get("is_success")), attempt))
            if not results[-1][1]:
                break
    finally:
        if viewer is not None:
            time.sleep(1.5)
            viewer.close()
    on_rod = [stack_order_on_rod(env, k) for k in range(len(lines))]
    ok_all = len([r for r in results if r[1]]) == len(plan) and on_rod == lines
    return ok_all, {"sequence": lines, "results": results, "on_rod": on_rod, "steps": steps, "model": model_path,
                  "retried": sum(r[2] > 0 for r in results)}


def run_card(card, positions=None, model=None, seed=None, view=False, noise=False, retries=2, act_noise=0.0):
    """카드 하나를 받아 그 카드의 과일 10개를 두 꼬챙이에 순서대로 꿴다. 반환: (성공 여부, 정보 dict)."""
    ok, info = run_sequence(card_to_lines(card), positions=positions, model=model, seed=seed, view=view, noise=noise, retries=retries, act_noise=act_noise)
    return ok, dict(info, card=card)


def describe(ok, info):
    done = sum(r[1] for r in info["results"])
    s = f"{done}/{sum(len(x) for x in info['sequence'])}개 꿰기 성공, 최종 {'맞음' if ok else '틀림'}"
    if not ok:
        failed = next((r[0] for r in info["results"] if not r[1]), None)
        s += f" (실패한 과일: {failed})" if failed else f" (꽂힌 순서 {info['on_rod']})"
    return s + (f", 재시도한 과일 {info['retried']}개" if info.get("retried") else "") + f" [{info['steps']} 스텝]"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("card", nargs="?")
    ap.add_argument("--seq", help="과일을 쉼표로 (아래→위), 예: kiwi,lemon,grape,orange,cracker")
    ap.add_argument("--positions")
    ap.add_argument("--model")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--view", action="store_true")
    ap.add_argument("--retries", type=int, default=2, help="과일 하나가 실패하면 다시 시도하는 횟수 (기본 2 → 최대 3번 시도). 0 이면 재시도 없음")
    ap.add_argument("--part", help="--test-all 을 나눠 돌릴 때 i/n (예: 1/3 = 카드 목록을 3등분한 첫 번째)")
    ap.add_argument("--noise", action="store_true", help="카메라 인식 오차 노이즈를 섞어서 실행 (fr5_env.py 의 DEFAULT_PERC_NOISE)")
    ap.add_argument("--act-noise", type=float, default=0.0, help="매 스텝 행동에 더하는 정규분포 오차의 크기 (0 이면 없음, 노이즈별 강건성 시험용)")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--test-all", action="store_true", help="카드 20장을 하나씩 모두 실행해 성공 여부를 표로 출력")
    ap.add_argument("--image", help="카드가 찍힌 사진 → card_reader 로 카드 번호를 읽어 사용")
    ap.add_argument("--camera", help="웹캠(번호/경로)으로 카드를 읽어 사용")
    ap.add_argument("--fruit-image", help="과일들이 찍힌 사진 → fruit_locator 로 과일 위치를 찾아 사용")
    ap.add_argument("--calib", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "camera_calib.json"),
                    help="--fruit-image 용 카메라 보정 파일 (fruit_locator.py --calibrate 로 만듦)")
    ap.add_argument("--overhead-image", help="위에서 내려다본 과일 사진 → fruit_pose 로 종류·위치·방향을 한꺼번에 인식 (--background 필요)")
    ap.add_argument("--background", help="--overhead-image 용 빈 바닥 사진")
    ap.add_argument("--overhead-calib", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "overhead_calib.json"))
    ap.add_argument("--enroll-file", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "overhead_enroll.npz"))
    ap.add_argument("--dry-run", action="store_true", help="로봇은 움직이지 않고 인식한 카드·순서·과일 위치만 출력")
    a = ap.parse_args()
    if a.list:
        print("반쪽 카드 → 과일 순서 (아래→위 = 꿰는 순서)")
        for c, seq in load_cards().items():
            print(f"  {c}  {' → '.join(seq)}")
        sys.exit(0)
    if a.test_all:
        policy = "expert" if a.model == "expert" else PPO.load(find_model(a.model), device="cpu")
        cards, wins = load_cards(), 0
        names = list(cards)
        if a.part:
            pi, pn = map(int, a.part.split("/"))
            names = names[pi - 1::pn]
        cards = {k: cards[k] for k in names}
        for card in cards:
            i = list(load_cards()).index(card)
            ok, info = run_card(card, model=policy, seed=100 + i, noise=a.noise, retries=a.retries, act_noise=a.act_noise)
            wins += ok
            print(f"{card}  {'성공' if ok else '실패'}  {describe(ok, info)}", flush=True)
        print(f"카드 {len(cards)}장 중 {wins}장 성공")
        sys.exit(0 if wins == len(cards) else 1)
    if not (a.card or a.seq or a.image or a.camera):
        ap.print_help()
        sys.exit(1)
    card = a.card
    if a.image or a.camera:                              # 카드 그림을 카메라/사진으로 읽는다
        import cv2
        from card_reader import CardReader, read_card_from_camera
        if a.image:
            frame = cv2.imread(a.image)
            if frame is None:
                sys.exit(f"카드 사진을 읽을 수 없습니다: {a.image}")
            r = CardReader().identify(frame)
            card = r.card
            print(f"카드 인식: {card or '모르는 카드'} (일치 점 {r.inliers}, 2등 {r.runner_up} {r.runner_up_inliers})")
        else:
            card = read_card_from_camera(a.camera)
        if not card:
            sys.exit("카드를 확실하게 읽지 못해 중단합니다 (잘못된 카드로 움직이는 것보다 낫습니다).")
    lines = parse_lines(a.seq) if a.seq else card_to_lines(card)
    seq = [p for line in lines for p in line]
    pos = json.load(open(a.positions)) if a.positions else None
    if a.fruit_image:                                    # 과일 위치를 카메라/사진으로 찾는다
        import cv2
        from fruit_locator import Calibration, FruitLocator
        if not os.path.exists(a.calib):
            sys.exit(f"보정 파일이 없습니다: {a.calib}  (python3 fruit_locator.py --calibrate pts.json 으로 먼저 만드세요)")
        frame = cv2.imread(a.fruit_image)
        if frame is None:
            sys.exit(f"과일 사진을 읽을 수 없습니다: {a.fruit_image}")
        pos, missing = FruitLocator().positions(frame, Calibration.load(a.calib))
        print("과일 위치 인식:", ", ".join(f"{n}({x:.3f},{y:.3f})" for n, (x, y) in pos.items()))
        lost = [n for n in seq if n not in pos]
        if lost:
            sys.exit(f"카드에 필요한 과일을 영상에서 못 찾아 중단합니다: {', '.join(lost)}")
    if a.overhead_image:                                 # 위에서 본 카메라 한 대로 위치와 방향까지
        import cv2
        from fruit_locator import Calibration
        from fruit_pose import OverheadPoseEstimator
        for f, why in ((a.background, "--background (빈 바닥 사진)"), (a.overhead_calib, "--overhead-calib"), (a.enroll_file, "--enroll-file (등록 파일)")):
            if not f or not os.path.exists(f):
                sys.exit(f"{why} 파일이 필요합니다: {f}")
        frame, bg = cv2.imread(a.overhead_image), cv2.imread(a.background)
        if frame is None or bg is None:
            sys.exit("과일 사진 또는 빈 바닥 사진을 읽을 수 없습니다.")
        hists, offs = OverheadPoseEstimator.load(a.enroll_file)
        res = OverheadPoseEstimator(Calibration.load(a.overhead_calib), bg, hists, offs).load_lying(a.enroll_file).estimate(frame)
        pos = {n: (x, y, yaw, lying) for n, (x, y, yaw, e, lying) in res.items()}
        print("과일 위치·방향 인식:", ", ".join(f"{n}({x:.3f},{y:.3f},{np.rad2deg(yaw):+.0f}°{',쓰러짐' if ly else ''})" for n, (x, y, yaw, ly) in pos.items()))
        lost = [n for n in seq if n not in pos]
        if lost:
            sys.exit(f"카드에 필요한 과일을 영상에서 못 찾아 중단합니다: {', '.join(lost)}")
    print(f"{card or '직접 지정'}: {' → '.join(lines[0])}")
    if a.dry_run:
        print("  (--dry-run: 로봇은 움직이지 않았습니다)")
        sys.exit(0)
    ok, info = run_sequence(lines, positions=pos, model=a.model, seed=a.seed, view=a.view, noise=a.noise, retries=a.retries)
    print(f"  {describe(ok, info)}  (모델 {info['model']})")
    sys.exit(0 if ok else 1)
