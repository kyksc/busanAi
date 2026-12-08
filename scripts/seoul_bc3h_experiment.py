"""61피처(B + C3 + H)로 서울을 평가한다. 부산 모델을 서울에 그대로 쓸 수 있는지, 합쳐 학습하면 어떤지 본다 (2026-11-06 서울 확대).

  A 부산만 학습    -> 부산 val, 서울 val   (지금 채택 모델 T_bc3h와 같은 설정. 서울 구는 학습에 없던 범주라 결측 취급)
  B 서울만 학습    -> 서울 val
  C 부산+서울 학습 -> 부산 val, 서울 val   (도시를 범주 피처로 넣지 않은 61피처 그대로)
학습: 관측 2020~2022, 평가: 관측 2023 (val). 설정·시드는 make_t_tuned와 같다. test는 쓰지 않는다
입력: data/interim/bc3h_{스플릿}.parquet, bc3h_seoul_{스플릿}.parquet (city_bc3h_cache.py)
"""
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score

import feature_combo_experiment as fc
import make_t_tuned as m

TRAIN, VAL = ["train_2020", "train_2021", "train"], "val"


def load(suf):
    d = {s: pd.read_parquet(fc.CACHE / f"bc3h{suf}_{s}.parquet") for s in TRAIN + [VAL]}
    return pd.concat([d[s] for s in TRAIN], ignore_index=True), d[VAL]


def metrics(va, p):
    y = (1 - va["survived"]).values
    ind = va["업종"].astype(str).values
    rng = np.random.default_rng(0)
    boots = [b for b in (rng.choice(len(y), len(y)) for _ in range(300)) if y[b].min() != y[b].max()]
    lo, hi = np.percentile([roc_auc_score(y[b], p[b]) for b in boots], [2.5, 97.5])
    ok = [i for i in np.unique(ind) if y[ind == i].min() != y[ind == i].max()]
    within = np.average([roc_auc_score(y[ind == i], p[ind == i]) for i in ok], weights=[(ind == i).sum() for i in ok])
    k = int(round(y.mean() * len(y)))
    f1 = f1_score(y, (p >= np.sort(p)[::-1][k - 1]).astype(int))
    return f"{roc_auc_score(y, p):.4f} [{lo:.4f}~{hi:.4f}] | {within:.4f} | {average_precision_score(y, p):.3f} | {f1:.3f}"


def main():
    btr, bva = load("")
    str_, sva = load("_seoul")
    feats = [c for c in btr.columns if c not in ("상가업소번호", "survived", "동", "연도", "행정동명", "경도", "위도")]
    assert len(feats) == 61, len(feats)
    print(f"피처 {len(feats)}개")
    for name, tr, va in (("부산", btr, bva), ("서울", str_, sva)):
        print(f"{name}: 학습 {len(tr):,}행 (폐업률 {1 - tr['survived'].mean():.1%}), val {len(va):,}행 (폐업률 {1 - va['survived'].mean():.1%})")
    print("\n값이 채워진 비율이 부산과 10%p 넘게 다른 피처 (val)")
    for c in feats:
        a, b = bva[c].notna().mean(), sva[c].notna().mean()
        if abs(a - b) > 0.1:
            print(f"  {c}: 부산 {a:.1%} / 서울 {b:.1%}")

    both = pd.concat([btr, str_], ignore_index=True)
    rows = []
    for name, tr, evals in (("A 부산만 학습", btr, {"부산": bva, "서울": sva}), ("B 서울만 학습", str_, {"서울": sva}),
                            ("C 부산+서울 학습", both, {"부산": bva, "서울": sva})):
        cats = {c: sorted(set(tr[c].dropna())) for c in m.CAT_FEATURES}
        models = m.fit(tr, feats, cats, m.PARAMS)
        for city, va in evals.items():
            rows.append(f"| {name} ({len(tr):,}행) | {city} val ({len(va):,}행) | {metrics(va, m.predict(models, va, feats, cats))} |")
            print(rows[-1], flush=True)
    print("\n| 학습 | 평가 | AUC [95% CI] | 업종 내 가중평균 | PR-AUC | F1(폐업) |\n|---|---|---|---:|---:|---:|")
    print("\n".join(rows))


if __name__ == "__main__":
    main()
