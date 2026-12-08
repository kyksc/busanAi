"""반기 코호트: 학습 관측 시점을 연 3개(2020-12, 2021-12, 2022-12)에서 5개(+2021-06, 2022-06)로 늘리면 오르는지 (T_tuned_all + B + C3 + H 61피처).
추가 코호트 2개는 C:/busanAi-ext4 파이프라인(HALF=1)이 만든 train_2021h, train_2022h (관측 2021-06 -> 2022-06, 2022-06 -> 2023-06, 1년 라벨).
라벨 구간이 검증 관측(2023-12)보다 먼저 끝나는 코호트만 쓴다. 연 3개 코호트 + 추가 2개의 학습 행을 비교한다. 시험 구간(test)은 쓰지 않는다.
근사: B 건물·H 병원은 연도 단위 자료라 반기 코호트에는 '관측 연도 - 1'(직전 해 12월 기준)로 계산했다 (미래 정보가 섞이지 않게 반년 이르게).
설정·피처는 고정이라 val은 두 구성을 비교하는 용도로 한 번만 쓴다.
실행: python half_cohort_experiment.py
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
EXT4 = Path("C:/busanAi-ext4/data/processed")
HALF = {"train_2021h": 2021, "train_2022h": 2022}  # 스플릿 -> 관측 연도 (관측 6월)


def build_half():
    lots, (by_year, anyv) = fc.building_lots(), fc.store_lots()
    fac = nb.facilities()
    out = {}
    for s, y in HALF.items():
        d = m.add_features(pd.read_parquet(EXT4 / f"{s}.parquet"))
        d = d[d["인허가_매칭"] == 1].reset_index(drop=True)
        d["연도"] = y
        yy = y - 1  # 직전 해 12월 기준 자료로 근사
        d = pd.concat([d, fc.add_building(d, yy, lots, by_year, anyv)], axis=1)
        d = pd.concat([d, fc.combo_features(d)], axis=1)
        d = d[d["건물_상태"] == "정상"].reset_index(drop=True)
        p = fc.xy(d["경도"], d["위도"])
        f = nb.facility_features(p, yy, fac)
        d = pd.concat([d, pd.DataFrame({c: f[c] for c in nb.H_COLS}, index=d.index)], axis=1)
        out[s] = d
        print(f"  {s}: {len(d):,}행, 폐업률 {1 - d['survived'].mean():.1%}", flush=True)
    return out


def main():
    data = fc.build()
    for s, d in data.items():
        data[s] = d[d["건물_상태"] == "정상"].reset_index(drop=True)
    data = nb.add_features(data)
    groups = fc.groups_of(data)
    parts = [groups["B 건물"], fc.C_GROUPS["C3 비용대비수요"], nb.H_COLS]
    feats = m.FEATURES + [c for cols in parts for c in cols]
    half = build_half()
    allx = list(data.values()) + list(half.values())
    cats = {c: sorted(set().union(*[set(d[c].dropna()) for d in allx])) for c in m.CAT_FEATURES}
    yearly = ["train_2020", "train_2021", "train"]
    tr_y = pd.concat([data[s] for s in yearly], ignore_index=True)
    tr_h = pd.concat([data[s] for s in yearly] + [half[s] for s in HALF], ignore_index=True)
    va = data["val"]
    y = (1 - va["survived"]).values
    ind = va["업종"].astype(str).values
    print(f"\n피처 {len(feats)}개, val {len(va):,}행, 폐업률 {y.mean():.1%}", flush=True)

    p_y = m.predict(m.fit(tr_y, feats, cats, m.PARAMS), va, feats, cats)
    p_h = m.predict(m.fit(tr_h, feats, cats, m.PARAMS), va, feats, cats)
    rng = np.random.default_rng(0)
    boots = [b for b in (rng.choice(len(y), len(y)) for _ in range(500)) if y[b].min() != y[b].max()]
    ok = [i for i in np.unique(ind) if y[ind == i].min() != y[ind == i].max() and (ind == i).sum() >= 30]
    within = lambda q: np.average([roc_auc_score(y[ind == i], q[ind == i]) for i in ok], weights=[(ind == i).sum() for i in ok])
    k = int(round(y.mean() * len(y)))
    f1 = lambda q: f1_score(y, (q >= np.sort(q)[::-1][k - 1]).astype(int))
    print("\n| 학습 코호트 | 코호트 수 | 학습 행 | 피처 | AUC [95% CI] | 연 코호트 대비 [쌍체 95% CI] | 업종 내 평균 | PR-AUC | F1 |\n|---|---:|---:|---:|---|---|---:|---:|---:|")
    for name, n_c, n, p in (("연 3개 (2020-12, 2021-12, 2022-12) 기준", 3, len(tr_y), p_y), ("연 3개 + 반기 2개 (2021-06, 2022-06)", 5, len(tr_h), p_h)):
        a = roc_auc_score(y, p)
        lo, hi = np.percentile([roc_auc_score(y[b], p[b]) for b in boots], [2.5, 97.5])
        if p is p_y:
            rel = "기준"
        else:
            dd = [roc_auc_score(y[b], p[b]) - roc_auc_score(y[b], p_y[b]) for b in boots]
            rel = f"{a - roc_auc_score(y, p_y):+.4f} [{np.percentile(dd, 2.5):+.4f}, {np.percentile(dd, 97.5):+.4f}]"
        print(f"| {name} | {n_c} | {n:,} | {len(feats)} | {a:.4f} [{lo:.4f}~{hi:.4f}] | {rel} | {within(p):.4f} | {average_precision_score(y, p):.3f} | {f1(p):.3f} |", flush=True)


if __name__ == "__main__":
    main()
