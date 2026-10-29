"""분기 '최근 변화' 피처(quarterly_features.py)를 더하면 검증 AUC가 오르는지 본다. 부산, 공통 20피처 기준에 10개 추가.
검증: 2023-12 관측 -> 2024-12 (인허가 연결 점포). 기준과의 차이는 같은 점포로 쌍체 부트스트랩.
실행: CITY=부산 QUARTERLY=1 python quarterly_feature_experiment.py
"""
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

os.environ.setdefault("CITY", "부산")
os.environ.setdefault("QUARTERLY", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import seoul_experiment as se  # noqa: E402
from build_labels import PAIRS, QUARTER_TRAIN_T  # noqa: E402

D = se.ROOT / "data" / "interim_q"
QF = ["분기_등장분기수", "분기_상호변경", "분기_최근폐업_전체", "분기_최근폐업_동종", "분기_전분기폐업_전체", "분기_전분기폐업_동종",
      "분기_최근신규_전체", "분기_최근신규_동종", "분기_동업종증감"]
BASE = list(se.FEATS)


def load(t, comp, cache):
    d = se.seoul_split(t, comp, cache, D, "부산")
    q = pd.read_csv(D / f"qfeat_{t}.csv", encoding="utf-8-sig", dtype={"상가업소번호": str}).set_index("상가업소번호")
    d = d.join(q[QF], on="상가업소번호")
    return se.prep(d)


def main():
    cache, comp = {}, dict(PAIRS)
    data = {t: load(t, comp[t], cache) for t in QUARTER_TRAIN_T + ["202312"]}
    sm = lambda d: d[d["인허가_매칭"] == 1].reset_index(drop=True)
    va = sm(data["202312"])
    y = (1 - va["survived"]).values
    rng = np.random.default_rng(0)
    boots = [rng.choice(len(y), len(y)) for _ in range(300)]
    yearly = ["202012", "202112", "202212"]
    print("| 학습 코호트 | 피처 | 학습 행 | AUC [95% CI] | 기준 대비 [쌍체 95% CI] | PR-AUC | F1 |\n|---|---:|---:|---|---|---:|---:|")
    for cname, ts in (("연 1회 코호트", yearly), ("분기 코호트 (9개)", QUARTER_TRAIN_T)):
        tr = pd.concat([sm(data[t]) for t in ts], ignore_index=True)
        preds = {}
        for fname, feats in (("기준 20", BASE), ("+분기 변화 9 = 29", BASE + QF)):
            se.FEATS = feats
            preds[fname] = se.fit_predict(tr.copy(), va.copy(), se.CAT)
        pb = preds["기준 20"]
        for fname, feats in (("기준 20", BASE), ("+분기 변화 9 = 29", BASE + QF)):
            p = preds[fname]
            auc = se.roc_auc_score(y, p)
            lo, hi = se.boot(y, p)
            diffs = [se.roc_auc_score(y[b], p[b]) - se.roc_auc_score(y[b], pb[b]) for b in boots if y[b].min() != y[b].max()]
            dl, dh = np.percentile(diffs, [2.5, 97.5])
            k = int(round(y.mean() * len(y)))
            thr = sorted(p, reverse=True)[k - 1]
            f1 = se.f1_score(y, (p >= thr).astype(int))
            print(f"| {cname} | {fname} | {len(tr):,} | {auc:.3f} [{lo:.3f}~{hi:.3f}] | {auc - se.roc_auc_score(y, pb):+.3f} [{dl:+.3f}~{dh:+.3f}] | "
                  f"{se.average_precision_score(y, p):.3f} | {f1:.3f} |", flush=True)


if __name__ == "__main__":
    main()
