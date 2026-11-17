"""모델별 행동 노이즈 조건 결정적 성공률 평가 (BC 대비 PPO 비교용).
사용법: python3 eval_noise.py 모델1.zip 모델2.zip ... [--n=200]
결과는 eval_noise_results.json (또는 --out=파일.json) 에 저장한다."""
import json
import sys
from multiprocessing import Pool

from bc_pretrain import _eval_chunk

NOISES = [0.0, 0.1, 0.2, 0.3]

if __name__ == "__main__":
    n = next((int(a[4:]) for a in sys.argv if a.startswith("--n=")), 200)
    out = next((a[6:] for a in sys.argv if a.startswith("--out=")), "eval_noise_results.json")
    models = [a for a in sys.argv[1:] if not a.startswith("--")]
    res = {}
    with Pool(6) as pool:
        for m in models:
            res[m] = {}
            for nz in NOISES:
                seeds = list(range(20_000, 20_000 + n))
                wins = sum(pool.map(_eval_chunk, [(m, seeds[i::6], nz) for i in range(6)]))
                res[m][str(nz)] = wins / n
                print(m, nz, f"{wins}/{n}", flush=True)
    json.dump(dict(n=n, results=res), open(out, "w"), ensure_ascii=False, indent=1)
