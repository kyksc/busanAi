"""38업종 T_tuned: XGBoost + CatBoost(Ordered) 평균 블렌딩. train_all_industries.py와 같은 데이터·피처·설정.
비교: 38업종 XGBoost 단독 (기준), CatBoost 단독, 평균. 평가는 38업종 전체와 기존 4업종 부분 둘 다, 쌍체 부트스트랩.
출력: data/processed/versions/T_tuned_all/models_cat/cat_s{0,1,2}.cbm (검증용, 관측 2020~2022 학습)
실행: python blend_all_industries.py
"""
from pathlib import Path

import numpy as np
import pandas as pd
from catboost import CatBoostClassifier
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score

import make_t_tuned as m

EXT = Path("C:/busanAi-ext/data/processed")
OUT = m.VERS / "T_tuned_all" / "models_cat"
OLD = ["카페", "치킨", "편의점", "미용실"]


def main():
    raw = {s: pd.read_parquet(EXT / f"{s}.parquet") for s in ["train_2020", "train_2021", "train", "val", "test"]}
    matched = {s: m.add_features(d).pipe(lambda x: x[x["인허가_매칭"] == 1].reset_index(drop=True)) for s, d in raw.items()}
    use4 = ["train_2020", "train_2021", "train", "val"]
    cats4 = {c: sorted(set().union(*[set(matched[s][c].dropna()) for s in use4])) for c in m.CAT_FEATURES}
    tr = pd.concat([matched[s] for s in ["train_2020", "train_2021", "train"]], ignore_index=True)
    va = matched["val"]
    y = (1 - va["survived"]).values
    ind = va["업종"].astype(str).values
    is_old = np.isin(ind, OLD)
    print(f"학습 {len(tr):,}행, 검증 {len(va):,}행, 피처 {len(m.FEATURES)}개", flush=True)

    p_x = m.predict(m.fit(tr, m.FEATURES, cats4, m.PARAMS), va, m.FEATURES, cats4)
    print(f"XGBoost 단독 AUC {roc_auc_score(y, p_x):.4f}", flush=True)

    def prep(df):
        X = df[m.FEATURES].copy()
        for c in m.CAT_FEATURES:
            X[c] = X[c].astype(str)
        return X
    Xt, Xv = prep(tr), prep(va)
    OUT.mkdir(parents=True, exist_ok=True)
    ps = []
    for s in (0, 1, 2):
        cb = CatBoostClassifier(boosting_type="Ordered", depth=6, learning_rate=0.03, iterations=600, l2_leaf_reg=20, rsm=0.2, random_seed=s,
                                thread_count=-1, verbose=0, cat_features=list(m.CAT_FEATURES))
        cb.fit(Xt, 1 - tr["survived"])
        cb.save_model(str(OUT / f"cat_s{s}.cbm"))
        ps.append(cb.predict_proba(Xv)[:, 1])
        print(f"  CatBoost 시드 {s} 완료", flush=True)
    p_c = np.mean(ps, axis=0)
    p_b = 0.5 * p_x + 0.5 * p_c

    rng = np.random.default_rng(0)
    ok = lambda yy, b: yy[b].min() != yy[b].max()
    sets = {"38업종 전체": np.ones(len(y), bool), "기존 4업종만": is_old}
    print("\n| 평가 모집단 | 모델 | 평가 행 | AUC [95% CI] | 업종 내 가중평균 | PR-AUC | F1 | XGBoost 단독 대비 [쌍체 95% CI] |\n|---|---|---:|---|---:|---:|---:|---|")
    for sname, mk in sets.items():
        yy, idx = y[mk], ind[mk]
        boots = [rng.choice(len(yy), len(yy)) for _ in range(500)]
        inds = [i for i in np.unique(idx) if yy[idx == i].min() != yy[idx == i].max()]
        for name, p in (("XGBoost 단독", p_x), ("CatBoost Ordered 단독", p_c), ("XGBoost + CatBoost 평균", p_b)):
            q = p[mk]
            lo, hi = np.percentile([roc_auc_score(yy[b], q[b]) for b in boots if ok(yy, b)], [2.5, 97.5])
            within = np.average([roc_auc_score(yy[idx == i], q[idx == i]) for i in inds], weights=[(idx == i).sum() for i in inds])
            f1 = f1_score(yy, (q >= np.sort(q)[::-1][int(round(yy.mean() * len(yy))) - 1]).astype(int))
            if name == "XGBoost 단독":
                rel = "기준"
            else:
                d = [roc_auc_score(yy[b], q[b]) - roc_auc_score(yy[b], p_x[mk][b]) for b in boots if ok(yy, b)]
                rel = f"{roc_auc_score(yy, q) - roc_auc_score(yy, p_x[mk]):+.4f} [{np.percentile(d, 2.5):+.4f}, {np.percentile(d, 97.5):+.4f}]"
            print(f"| {sname} | {name} | {len(yy):,} | {roc_auc_score(yy, q):.4f} [{lo:.4f}~{hi:.4f}] | {within:.4f} | {average_precision_score(yy, q):.3f} | {f1:.3f} | {rel} |", flush=True)


if __name__ == "__main__":
    main()
