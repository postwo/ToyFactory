"""카드 한 장(과일 5개 연속) 끝까지 꿰기 실험: 모델 x 행동 노이즈 x 재시도 조건마다 반쪽 카드 40장을 여러 번 돌려 성공률을 잰다.

목적: 과일 하나 성공률 p 로 계산한 p^5 (독립 가정) 가 실제 5개 연속 성공률과 맞는지 확인한다.

사용법: python3 card_experiment.py [--repeats=3] [--procs=6] [--models=a.zip,b.zip] [--act-noise=0,0.1,0.2] [--retries=0,2] [--out=card_experiment.json]
  기본: 모델 fr5_skewer_ppo.zip, fr5_skewer_ppo_noise03.zip / 행동 노이즈 0, 0.1, 0.2 / 재시도 0, 2 / 반쪽 카드 40장 x 3번(위치 시드가 다름)
  카메라 인식 오차 노이즈(DEFAULT_PERC_NOISE)는 항상 켠다. 매 실행은 (카드, 반복 번호)로 정해지는 시드를 써서 모델끼리 같은 배치를 겪는다.
  재시도 0 = 과일 하나라도 실패하면 그 카드는 실패 (p^5 와 직접 비교). 재시도 2 = 실패하면 같은 과일을 최대 2번 더 시도 (실제 운영에 가까움).
결과: JSON (카드별 성공/실패, 몇 번째 과일에서 실패했는지) + 표준 출력에 조건별 요약 표.
"""
import json
import sys
import time
from collections import defaultdict
from multiprocessing import Pool

import numpy as np
import torch


def _opt(name, default):
    return next((a.split("=", 1)[1] for a in sys.argv if a.startswith(f"--{name}=")), default)


def _job(args):
    model, act_noise, retries, card, rep = args
    torch.set_num_threads(1)
    from skewer_card import load_cards, run_card
    idx = list(load_cards()).index(card)
    seed = 1000 + rep * 100 + idx                       # 카드와 반복 번호만으로 정해져서 모델·조건이 달라도 같은 배치
    ok, info = run_card(card, model=model, seed=seed, noise=True, retries=retries, act_noise=act_noise)
    res = info["results"]
    done = sum(1 for r in res if r[1])                  # 앞에서부터 연속으로 성공한 과일 수
    return dict(model=model, act_noise=act_noise, retries=retries, card=card, rep=rep, ok=bool(ok), done=done,
                n=len(info["sequence"][0]), retried=info["retried"], steps=info["steps"])


def main():
    from skewer_card import load_cards
    repeats, procs = int(_opt("repeats", 3)), int(_opt("procs", 6))
    models = _opt("models", "fr5_skewer_ppo.zip,fr5_skewer_ppo_noise03.zip").split(",")
    noises = [float(x) for x in _opt("act-noise", "0,0.1,0.2").split(",")]
    retries_l = [int(x) for x in _opt("retries", "0,2").split(",")]
    out = _opt("out", "card_experiment.json")
    cards = list(load_cards())
    jobs = [(m, nz, rt, c, r) for m in models for nz in noises for rt in retries_l for c in cards for r in range(repeats)]
    print(f"작업 {len(jobs)}개 (카드 {len(cards)}장 x 반복 {repeats} x 조건 {len(models) * len(noises) * len(retries_l)}개), 프로세스 {procs}개", flush=True)
    t0, rows = time.time(), []
    with Pool(procs) as pool:
        for i, r in enumerate(pool.imap_unordered(_job, jobs, chunksize=2), 1):
            rows.append(r)
            if i % 100 == 0:
                print(f"  {i}/{len(jobs)}  {time.time() - t0:.0f}초", flush=True)
    json.dump(rows, open(out, "w"), ensure_ascii=False)
    g = defaultdict(list)
    for r in rows:
        g[(r["model"], r["act_noise"], r["retries"])].append(r)
    print("\n모델 | 행동노이즈 | 재시도 | 카드 성공 | 과일당 성공 p | p^5 | 평균 완료 과일")
    for (m, nz, rt), v in sorted(g.items()):
        n = len(v)
        card_ok = sum(x["ok"] for x in v) / n
        # 과일당 성공률: 시도된 과일 중 성공한 비율 (실패하면 그 카드는 거기서 멈추므로 시도 횟수 = 완료 수 + (실패 시 1))
        tried = sum(x["done"] + (0 if x["ok"] else 1) for x in v)
        p = sum(x["done"] for x in v) / max(tried, 1)
        print(f"{m} | {nz} | {rt} | {card_ok:.1%} ({sum(x['ok'] for x in v)}/{n}) | {p:.3f} | {p ** 5:.1%} | {np.mean([x['done'] for x in v]):.2f}")
    print(f"\n저장: {out}  ({time.time() - t0:.0f}초)")


if __name__ == "__main__":
    main()
