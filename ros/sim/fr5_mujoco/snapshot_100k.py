"""학습 중 10만 스텝마다 (1) 학습 그래프 이미지와 (2) 그 시점의 모델 복사본을 저장한다. 학습에는 손대지 않고 기록만 읽는다.

사용법: python3 snapshot_100k.py [--tag=noise03] [--prev=PPO_6] [--run=PPO_8] [--every=100000] [--total=1000000]
  시작하면 새 학습 실행(runs/PPO_N)이 생길 때까지 기다렸다가, 스텝이 10만을 지날 때마다 저장한다.
  이미지: images/snapshots_<tag>/step_<N>.png  (파란 선 = 이번 학습, 회색 선 = --prev 실행. 파란 선은 그 시점까지만 그려진다)
  모델:  snapshots_<tag>/step_<N>.zip          (checkpoints_rand_<tag>/latest.zip 을 그 시점에 복사. 정확히 N 스텝이 아니라 N 스텝 직후의 최신 모델)
  fr5_skewer_ppo_<tag>.zip 이 생기면(학습 종료) 마지막 이미지를 한 장 더 만들고 끝낸다.
  이어서 학습(--resume)하면 스텝이 0부터 다시 세어지므로, 그때는 새로 실행해서 새 실행 폴더를 기다리게 한다.
"""
import glob
import os
import shutil
import sys
import time

from PIL import Image, ImageDraw, ImageFont
from tensorboard.backend.event_processing.event_accumulator import EventAccumulator

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
FONT_B = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
NEW, OLD, INK, GRID = (42, 120, 214), (160, 160, 160), (30, 30, 30), (225, 225, 225)
PANELS = [("eval/success_rate", "평가 성공률 (노이즈 없음)", (0.0, 1.0)),
          ("rollout/success_rate", "학습 중 성공률", (0.0, 1.0)),
          ("eval/mean_ep_length", "평가 평균 에피소드 길이", None),
          ("train/explained_variance", "가치망 설명분산", None)]


def opt(name, default):
    return next((a.split("=", 1)[1] for a in sys.argv if a.startswith(f"--{name}=")), default)


def load(run):
    f = sorted(glob.glob(f"runs/{run}/events*"))
    if not f:
        return {}
    a = EventAccumulator(f[-1], size_guidance={"scalars": 0})
    a.Reload()
    return {t: [(e.step, e.value) for e in a.Scalars(t)] for t in a.Tags()["scalars"]}


def smooth(pts, w=0.6):
    out, s = [], None
    for x, v in pts:
        s = v if s is None else w * s + (1 - w) * v
        out.append((x, s))
    return out


def draw(path, data, prev, step, total, title):
    S = 2
    W, H = 1100 * S, 640 * S
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    F = lambda n, b=False: ImageFont.truetype(FONT_B if b else FONT, n * S)
    d.text((30 * S, 16 * S), title, font=F(20, True), fill=INK)
    d.text((30 * S, 46 * S), f"현재 {step:,} 스텝 / 목표 {total:,} 스텝   파랑 = 이번 학습, 회색 = 이전 학습({opt('prev', 'PPO_6')}, 행동 노이즈 없이 학습)",
           font=F(13), fill=(110, 110, 110))
    for i, (tag, label, yr) in enumerate(PANELS):
        c, r = i % 2, i // 2
        x0, y0 = (70 + c * 540) * S, (100 + r * 270) * S
        x1, y1 = x0 + 460 * S, y0 + 190 * S
        cur, old = smooth(data.get(tag, [])), smooth(prev.get(tag, []))
        allv = [v for _, v in cur + old]
        lo, hi = yr if yr else ((min(allv), max(allv)) if allv else (0, 1))
        if hi - lo < 1e-9:
            hi = lo + 1
        pad = 0 if yr else (hi - lo) * 0.1
        lo, hi = lo - pad, hi + pad
        d.text((x0, y0 - 24 * S), label, font=F(14, True), fill=INK)
        for k in range(5):
            y = y1 - (y1 - y0) * k / 4
            d.line((x0, y, x1, y), fill=GRID, width=S)
            d.text((x0 - 6 * S, y), f"{lo + (hi - lo) * k / 4:.2f}", font=F(11), fill=INK, anchor="rm")
        for k in range(0, 11, 2):
            x = x0 + (x1 - x0) * k / 10
            d.text((x, y1 + 6 * S), f"{int(total * k / 10 / 10000)}만", font=F(11), fill=INK, anchor="ma")
        for pts, col in ((old, OLD), (cur, NEW)):
            xy = [(x0 + (x1 - x0) * min(s / total, 1.0), y1 - (y1 - y0) * (v - lo) / (hi - lo)) for s, v in pts]
            if len(xy) > 1:
                d.line(xy, fill=col, width=2 * S, joint="curve")
        if cur:
            d.text((x1, y0 - 24 * S), f"현재 {cur[-1][1]:.3f}", font=F(13, True), fill=NEW, anchor="ra")
    im.save(path)


def main():
    tag, prev_run = opt("tag", "noise03"), opt("prev", "PPO_6")
    every, total = int(opt("every", 100000)), int(opt("total", 1000000))
    ckpt, out_model = f"checkpoints_rand_{tag}", f"fr5_skewer_ppo_{tag}.zip"
    img_dir, mdl_dir = f"images/snapshots_{tag}", f"snapshots_{tag}"
    os.makedirs(img_dir, exist_ok=True)
    os.makedirs(mdl_dir, exist_ok=True)
    known = set(os.listdir("runs")) if os.path.isdir("runs") else set()
    run = opt("run", None)                       # --run=PPO_8 : 이미 시작한 실행을 직접 지정
    if run is None:
        print("기존 실행:", sorted(known), "→ 새 실행을 기다리는 중", flush=True)
    while run is None:
        new = sorted(set(os.listdir("runs")) - known) if os.path.isdir("runs") else []
        run = new[-1] if new else None
        time.sleep(10)
    print("새 실행 감지:", run, flush=True)
    prev, done = load(prev_run), set()
    while True:
        data = load(run)
        step = int(data.get("rollout/success_rate", [(0, 0)])[-1][0]) if data.get("rollout/success_rate") else 0
        finished = os.path.exists(out_model)
        for k in range(every, total + 1, every):
            if step >= k and k not in done:
                lat = f"{ckpt}/latest.zip"
                if os.path.exists(lat):
                    shutil.copy(lat, f"{mdl_dir}/step_{k}.zip")
                draw(f"{img_dir}/step_{k}.png", data, prev, step, total, f"노이즈 학습 {k // 10000}만 스텝 시점")
                done.add(k)
                print(f"저장: {k:,} 스텝 (실제 {step:,})", flush=True)
        if finished:
            draw(f"{img_dir}/final.png", data, prev, step, total, "노이즈 학습 종료 시점")
            print("학습 종료, 마지막 이미지 저장", flush=True)
            return
        time.sleep(30)


if __name__ == "__main__":
    main()
