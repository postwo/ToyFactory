"""에피소드 CSV(logs/episodes_*.csv) 요약: 실패 단계, 과일별·자세별 성공률, 인식 오차 구간별 성공률.

사용법
  python3 analyze_episodes.py                 # logs/ 의 가장 최근 CSV 전체
  python3 analyze_episodes.py logs/x.csv      # 특정 파일
  python3 analyze_episodes.py --last 500      # 마지막 500판만 (학습 후반 상태 확인)
CSV 는 train_ppo.py 가 학습 중 쓴다 (EpisodeCSV). 학습 신호가 아니라 진단용이다.
"""
import collections
import csv
import glob
import os
import sys

import numpy as np

NUM = ["lying", "success", "perc_after_grasp", "steps"]
FLT = ["perc_pos_err", "perc_yaw_err", "min_dxy", "final_dxy", "max_lift"]


def rate(rows):
    w = sum(r["success"] for r in rows)
    return f"{w / max(len(rows), 1):5.0%} ({w}/{len(rows)})"


def group(rows, key):
    g = collections.defaultdict(list)
    for r in rows:
        g[key(r)].append(r)
    return g


def bucket(v, edges, labels):
    for e, lab in zip(edges, labels):
        if v <= e:
            return lab
    return labels[-1]


def main():
    argv = sys.argv[1:]
    last = 0
    if "--last" in argv:
        i = argv.index("--last")
        last = int(argv[i + 1])
        del argv[i:i + 2]
    path = argv[0] if argv else max(glob.glob("logs/episodes_*.csv"), key=os.path.getmtime)
    rows = list(csv.DictReader(open(path)))
    for r in rows:
        for k in NUM:
            r[k] = int(float(r[k]))
        for k in FLT:
            r[k] = float(r[k])
    if last:
        rows = rows[-last:]
    print(f"{path}: {len(rows)}판, 성공률 {rate(rows)}\n")
    fail = [r for r in rows if not r["success"]]
    print("[실패 단계]  (실패 중 비율)")
    for k, v in collections.Counter(r["stage"] for r in fail).most_common():
        print(f"  {k:12s} {v:5d}  ({v / len(fail):.0%})")
    print("\n[자세별]")
    for k, g in sorted(group(rows, lambda r: r["lying"]).items()):
        print(f"  {'쓰러짐' if k else '서 있음':6s} {rate(g)}")
    print("\n[과일별]")
    for k, g in sorted(group(rows, lambda r: r["target"]).items()):
        top = collections.Counter(r["stage"] for r in g if not r["success"]).most_common(1)
        print(f"  {k:16s} {rate(g)}  주 실패: {top[0][0] if top else '-'}")
    print("\n[인식 위치 오차 구간별]")
    for k, g in sorted(group(rows, lambda r: bucket(r["perc_pos_err"] * 1000, [1, 2, 3, 4, 99], ["0-1mm", "1-2", "2-3", "3-4", "4-5"])).items()):
        print(f"  {k:6s} {rate(g)}")
    print("\n[인식 방향 오차 구간별]")
    for k, g in sorted(group(rows, lambda r: bucket(np.degrees(r["perc_yaw_err"]), [5, 10, 15, 999], ["0-5도", "5-10", "10-15", "15-20"])).items()):
        print(f"  {k:6s} {rate(g)}")
    print("\n[집은 뒤에도 오차 유지]")
    for k, g in sorted(group(rows, lambda r: r["perc_after_grasp"]).items()):
        print(f"  {'유지' if k else '사라짐':6s} {rate(g)}")
    d = [r["min_dxy"] for r in fail if r["min_dxy"] < 9]
    if d:
        print(f"\n[실패 판의 꼬챙이 최소 거리] 중앙값 {np.median(d) * 1000:.1f}mm (성공 기준 4mm)")


main()
