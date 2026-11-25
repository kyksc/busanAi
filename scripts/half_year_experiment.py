"""라벨 예측 기간을 1년에서 6개월로 바꾸면 어떻게 되는지 (T_tuned_all + B + C3 + H 61피처, make_bc3h.py와 같은 구성).
관측 시점 2020-12, 2021-12, 2022-12 학습 -> 2023-12 관측 평가. 피처·학습 행·설정은 같고 라벨만 다르다.
  1년 라벨: 기존 survived (관측 + 1년 스냅샷)
  6개월 라벨: half_year_label.py가 만든 survived (관측 + 6개월 스냅샷, 같은 5가지 보정)
평가는 같은 val 점포에서 두 라벨을 모두 쓴다. 두 모델 모두 1년 라벨·6개월 라벨로 평가해서 같은 기준으로 비교한다.
시험 구간(test)은 쓰지 않는다. 설정·피처는 고정이라 val은 비교용으로 한 번만 쓴다.
실행: python half_year_experiment.py
"""
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score

import feature_combo_experiment as fc
import kosis_feature_experiment as kx
import make_t_tuned as m
import neighborhood_experiment as nb

warnings.filterwarnings("ignore")
LAB = Path("C:/busanAi-ext/data/labels_6m")
SPLIT_PAIR = {"train_2020": ("202012", "202106"), "train_2021": ("202112", "202206"), "train": ("202212", "202306"), "val": ("202312", "202406")}


def add_label6(data):
    for s, (b, c) in SPLIT_PAIR.items():
        lab = pd.read_csv(LAB / f"sangga_labeled_{b}_{c}.csv", dtype=str, encoding="utf-8-sig", usecols=["상가업소번호", "survived"])
        lab = lab.drop_duplicates("상가업소번호").rename(columns={"survived": "survived6"})
        lab["survived6"] = lab["survived6"].astype(int)
        d = data[s]
        d = d.merge(lab, on="상가업소번호", how="left")
        print(f"  {s}: {len(d):,}행 중 6개월 라벨 없음 {d['survived6'].isna().sum():,}행(대표 선택이 달라져 빠진 점포)", flush=True)
        data[s] = d.dropna(subset=["survived6"]).reset_index(drop=True)
    return data


def metrics(y, p):
    k = int(round(y.mean() * len(y)))
    f1 = f1_score(y, (p >= np.sort(p)[::-1][k - 1]).astype(int))
    return roc_auc_score(y, p), average_precision_score(y, p), f1


def main():
    data = fc.build()
    for s, d in data.items():
        data[s] = d[d["건물_상태"] == "정상"].reset_index(drop=True)
    data = nb.add_features(data)
    data = {s: data[s] for s in SPLIT_PAIR}
    data = add_label6(data)
    groups = fc.groups_of(data)
    parts = [groups["B 건물"], fc.C_GROUPS["C3 비용대비수요"], nb.H_COLS]
    feats = m.FEATURES + [c for cols in parts for c in cols]
    cats = {c: sorted(set().union(*[set(d[c].dropna()) for d in data.values()])) for c in m.CAT_FEATURES}

    tr = pd.concat([data[s] for s in ("train_2020", "train_2021", "train")], ignore_index=True)
    va = data["val"]
    print(f"\n학습 {len(tr):,}행, 피처 {len(feats)}개, val {len(va):,}행", flush=True)
    for s in ("train_2020", "train_2021", "train", "val"):
        d = data[s]
        print(f"  {s}: 1년 폐업률 {1 - d['survived'].mean():.1%}, 6개월 폐업률 {1 - d['survived6'].mean():.1%}", flush=True)

    tr1, tr6 = tr.assign(survived=tr["survived"]), tr.assign(survived=tr["survived6"])
    p1 = m.predict(m.fit(tr1, feats, cats, m.PARAMS), va, feats, cats)
    p6 = m.predict(m.fit(tr6, feats, cats, m.PARAMS), va, feats, cats)
    ind = va["업종"].astype(str).values
    rng = np.random.default_rng(0)

    for tgt_name, y in (("1년 라벨 (기존 평가)", (1 - va["survived"]).values), ("6개월 라벨", (1 - va["survived6"]).values)):
        boots = [b for b in (rng.choice(len(y), len(y)) for _ in range(500)) if y[b].min() != y[b].max()]
        ok = [i for i in np.unique(ind) if y[ind == i].min() != y[ind == i].max() and (ind == i).sum() >= 30]
        within = lambda q: np.average([roc_auc_score(y[ind == i], q[ind == i]) for i in ok], weights=[(ind == i).sum() for i in ok])
        print(f"\n### 평가 라벨 = {tgt_name} (val {len(y):,}행, 폐업률 {y.mean():.1%})\n\n| 학습 라벨 | 학습 행 | 피처 | AUC [95% CI] | 1년 학습 대비 [쌍체 95% CI] | 업종 내 평균 | PR-AUC | F1 |\n|---|---:|---:|---|---|---:|---:|---:|")
        for name, p in (("1년 라벨 (기준)", p1), ("6개월 라벨", p6)):
            a, pr, f1 = metrics(y, p)
            lo, hi = np.percentile([roc_auc_score(y[b], p[b]) for b in boots], [2.5, 97.5])
            if name.startswith("1년"):
                rel = "기준"
            else:
                dd = [roc_auc_score(y[b], p[b]) - roc_auc_score(y[b], p1[b]) for b in boots]
                rel = f"{a - roc_auc_score(y, p1):+.4f} [{np.percentile(dd, 2.5):+.4f}, {np.percentile(dd, 97.5):+.4f}]"
            print(f"| {name} | {len(tr):,} | {len(feats)} | {a:.4f} [{lo:.4f}~{hi:.4f}] | {rel} | {within(p):.4f} | {pr:.3f} | {f1:.3f} |", flush=True)


if __name__ == "__main__":
    main()
