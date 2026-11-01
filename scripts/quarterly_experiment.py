"""분기 코호트 실험 (부산): 학습 관측 시점을 연 1번(2020-12, 2021-12, 2022-12)에서 분기마다(2020-12~2022-12, 9개)로 늘리면 검증 AUC가 오르는지 본다.
검증은 둘 다 2023-12 관측 -> 2024-12 (인허가 연결 점포). 라벨 구간이 검증 관측 시점 이전에 끝나는 코호트만 학습에 쓴다.
같은 파이프라인(interim_q)에서 만든 피처 20개, J_best 설정. 실행: CITY=부산 QUARTERLY=1 python quarterly_experiment.py
"""
import os
import sys
from pathlib import Path

import pandas as pd

os.environ.setdefault("CITY", "부산")
os.environ.setdefault("QUARTERLY", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import seoul_experiment as se  # noqa: E402
from build_labels import PAIRS, QUARTER_TRAIN_T  # noqa: E402

D = se.ROOT / "data" / "interim_q"


def main():
    cache = {}
    comp = dict(PAIRS)
    data = {t: se.prep(se.seoul_split(t, comp[t], cache, D, "부산")) for t in QUARTER_TRAIN_T + ["202312"]}
    sm = lambda d: d[d["인허가_매칭"] == 1].reset_index(drop=True)
    va = sm(data["202312"])
    yearly = ["202012", "202112", "202212"]
    sets = [("연 1회 코호트 (2020-12, 2021-12, 2022-12)", yearly),
            ("반기 코호트 (+2021-06, 2022-06)", yearly + ["202106", "202206"]),
            ("분기 코호트 (9개)", QUARTER_TRAIN_T)]
    print("| 학습 코호트 | 코호트 수 | 학습 행 | 평가 행 | 피처 | AUC [95% CI] | PR-AUC | F1(상위 폐업률 비율) | 평가 폐업률 |\n|---|---:|---:|---:|---:|---|---:|---:|---:|")
    for name, ts in sets:
        tr = pd.concat([sm(data[t]) for t in ts], ignore_index=True)
        v = va.copy()
        p = se.fit_predict(tr.copy(), v, se.CAT)
        print(f"| {name} | {len(ts)} |", end=" ")
        se.report("", tr, v, p) if False else None
        y = (1 - v["survived"]).values
        lo, hi = se.boot(y, p)
        k = int(round(y.mean() * len(y)))
        thr = sorted(p, reverse=True)[k - 1]
        f1 = se.f1_score(y, (p >= thr).astype(int))
        print(f"{len(tr):,} | {len(v):,} | {len(se.FEATS)} | {se.roc_auc_score(y, p):.3f} [{lo:.3f}~{hi:.3f}] | {se.average_precision_score(y, p):.3f} | {f1:.3f} | {y.mean():.1%} |", flush=True)


if __name__ == "__main__":
    main()
