"""코로나 해(2020~2021 관측)를 학습에서 빼거나 줄이면 검증 AUC가 오르는지 본다. J_best 32피처, 검증은 2023->2024 (인허가 연결 점포).
행 수 효과와 연도 효과를 가르려고 연도 조합마다 같은 행 수의 무작위 표본(전체 연도에서 3번)과 비교한다. 시험 구간은 쓰지 않는다.
실행: python covid_years_experiment.py
"""
import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
P = ROOT / "data" / "processed"
FEATS = json.load(open(P / "versions" / "J_best" / "features.json", encoding="utf-8"))["features"]
CAT = ["업종", "구", "행정동명"]
PCT = ["동점포증감률", "업종점포증감률"]
PARAMS = dict(max_depth=3, learning_rate=0.015, n_estimators=600, subsample=0.7, colsample_bytree=0.25, min_child_weight=40)


def load(name):
    d = pd.read_parquet(P / f"{name}.parquet")
    d = d[d["인허가_매칭"] == 1].copy()
    for c in PCT:
        d[c] = d[c].rank(pct=True)
    d["연도"] = name
    return d.reset_index(drop=True)


tr = {n: load(n) for n in ("train_2020", "train_2021", "train")}
va = load("val")
allcat = {c: sorted(set(pd.concat([*tr.values(), va])[c].astype(str))) for c in CAT}
y = (1 - va["survived"]).values


def predict(train):
    t, v = train.copy(), va.copy()
    for c in CAT:
        t[c] = pd.Categorical(t[c].astype(str), categories=allcat[c])
        v[c] = pd.Categorical(v[c].astype(str), categories=allcat[c])
    ps = []
    for s in (0, 1, 2):
        m = xgb.XGBClassifier(tree_method="hist", enable_categorical=True, random_state=s, n_jobs=4, **PARAMS)
        m.fit(t[FEATS], 1 - t["survived"])
        ps.append(m.predict_proba(v[FEATS])[:, 1])
    return np.mean(ps, axis=0)


allrows = pd.concat(tr.values(), ignore_index=True)
rng = np.random.default_rng(0)
boots = [rng.choice(len(y), len(y)) for _ in range(300)]
base = predict(allrows)
base_auc = roc_auc_score(y, base)


def line(name, train, p, note=""):
    auc = roc_auc_score(y, p)
    diffs = [roc_auc_score(y[b], p[b]) - roc_auc_score(y[b], base[b]) for b in boots if y[b].min() != y[b].max()]
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    k = int(round(y.mean() * len(y)))
    f1 = f1_score(y, (p >= np.sort(p)[::-1][k - 1]).astype(int))
    print(f"| {name} | {len(train):,} | {len(FEATS)} | {auc:.3f} | {auc - base_auc:+.3f} [{lo:+.3f}~{hi:+.3f}] | {average_precision_score(y, p):.3f} | {f1:.3f} | {note} |", flush=True)


print("| 학습 구성 | 학습 행 | 피처 | AUC | 전체 대비 (쌍체 95% CI) | PR-AUC | F1 | 비고 |\n|---|---:|---:|---:|---|---:|---:|---|")
line("전체 (2020+2021+2022 관측)", allrows, base, "기준")
combos = {"2021+2022 관측 (2020 제외)": ["train_2021", "train"], "2022 관측만": ["train"],
          "2020+2021 관측만 (코로나 해만)": ["train_2020", "train_2021"], "2020 관측만": ["train_2020"]}
for name, keys in combos.items():
    sub = pd.concat([tr[k] for k in keys], ignore_index=True)
    line(name, sub, predict(sub))
    ps = [predict(allrows.sample(len(sub), random_state=r)) for r in (1, 2, 3)]
    line(f"  같은 행 수 무작위 (전체 연도, 3회 평균 점수)", sub, np.mean(ps, axis=0), f"비교 대상: {name}")
