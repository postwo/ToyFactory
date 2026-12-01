"""전문가 규칙이 키트의 과일 5개를 1번 꼬챙이에, 새 키트 5개를 2번 꼬챙이에 꽂고 처음부터 반복하는 모습. 학습은 하지 않는다.

  python3 view_cycle.py               # 뷰어로 보기 (창을 닫으면 끝)
  python3 view_cycle.py --check 20    # 화면 없이 20개만 돌려 순서와 성공 여부 출력
"""
import argparse
import time

from env_rules import load_rules
from fr5_env import VIEW_LOOKAT, FR5SkewerEnv, expert_action

CONTROL_DT = 0.05   # 환경의 한 스텝 시간 (s)


def run_piece(env, retries):
    """지금 목표 과일 하나를 꽂는다. 실패하면 팔을 빼고 retries 번까지 다시 한다. 성공 여부를 돌려준다."""
    for attempt in range(retries + 1):
        while True:
            _, _, term, trunc, info = env.step(expert_action(env))
            if term or trunc:
                break
        if info["is_success"]:
            return True
        if attempt < retries:
            env.retreat()
            env.restart_attempt()
    return False


def run_cycle(env, retries, count=None, running=lambda: True):
    """1번 꼬챙이를 비운 상태에서 시작해 과일을 하나씩 꽂는다. count 가 None 이면 계속 반복."""
    env.reset(seed=int(time.time()) % 100000, options={"skewer": 0, "n_stacked": 0})
    done = wins = 0
    while running() and (count is None or done < count):
        skewer, place, name = env.skewer, len(env.stack) + 1, env.target
        ok = run_piece(env, retries)
        done, wins = done + 1, wins + ok
        # 실패한 과일은 다음 reset 에서 꽂힌 자리에 놓인다 (순환을 이어 가기 위한 것. 성공이 아니다)
        print(f"{skewer + 1}번 꼬챙이 {place}/5  {name:16s} {'성공' if ok else '실패(자동으로 놓고 넘어감)'}  누적 {wins}/{done}", flush=True)
        if count is None or done < count:
            env.reset()
    return wins, done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", type=int, help="화면 없이 이 개수만 돌린다")
    args = ap.parse_args()
    retries = int(load_rules()["cycle_view"]["retries"])
    env = FR5SkewerEnv()
    if args.check:
        run_cycle(env, retries, args.check)
        return

    import mujoco.viewer

    with mujoco.viewer.launch_passive(env.model, env.data) as v:
        v.cam.lookat[:], v.cam.distance, v.cam.azimuth, v.cam.elevation = VIEW_LOOKAT, 1.6, 45, -30

        def show():
            v.sync()
            time.sleep(CONTROL_DT)

        env.on_step = show
        run_cycle(env, retries, running=v.is_running)


if __name__ == "__main__":
    main()
