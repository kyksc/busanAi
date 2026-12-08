"""부산 전 업종(인허가 연결률 50% 이상 38개) T_tuned 설정 학습. 데이터는 C:/busanAi-ext의 확장 업종 학습셋 (J_best 계열과 같은 피처 위에 38업종 점포).
비교: (1) 38업종 함께 학습, (2) 기존 4업종만 학습 (같은 확장 데이터에서 4업종 행만). 둘 다 같은 4업종 검증 점포로 쌍체 비교하고, 38업종 모델은 38업종 전체 검증도 낸다.
출력: data/processed/versions/T_tuned_all/{features.json, models/, models_all_years/}
실행: python train_all_industries.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score

import make_t_tuned as m

EXT = Path("C:/busanAi-ext/data/processed")
OUT = m.VERS / "T_tuned_all"
OLD = ["카페", "치킨", "편의점", "미용실"]


def main():
    raw = {s: pd.read_parquet(EXT / f"{s}.parquet") for s in ["train_2020", "train_2021", "train", "val", "test"]}
    frames = {s: m.add_features(d) for s, d in raw.items()}
    matched = {s: d[d["인허가_매칭"] == 1].reset_index(drop=True) for s, d in frames.items()}
    use4 = ["train_2020", "train_2021", "train", "val"]
    cats4 = {c: sorted(set().union(*[set(matched[s][c].dropna()) for s in use4])) for c in m.CAT_FEATURES}
    cats5 = {c: sorted(set().union(*[set(d[c].dropna()) for d in matched.values()])) for c in m.CAT_FEATURES}
    tr = pd.concat([matched[s] for s in ["train_2020", "train_2021", "train"]], ignore_index=True)
    va = matched["val"]
    ind_va = va["업종"].astype(str).values
    is_old = np.isin(ind_va, OLD)
    y = (1 - va["survived"]).values
    print(f"38업종: 학습 {len(tr):,}행, 검증 {len(va):,}행 (폐업률 {y.mean():.1%}), 업종 {va['업종'].nunique()}개, 피처 {len(m.FEATURES)}개")

    models_all = m.fit(tr, m.FEATURES, cats4, m.PARAMS, save_dir=OUT / "models")
    p_all = m.predict(models_all, va, m.FEATURES, cats4)
    tr_old = tr[tr["업종"].astype(str).isin(OLD)].reset_index(drop=True)
    models_old = m.fit(tr_old, m.FEATURES, cats4, m.PARAMS)
    p_old = m.predict(models_old, va[is_old], m.FEATURES, cats4)

    rng = np.random.default_rng(0)
    yo = y[is_old]
    boots = [rng.choice(len(yo), len(yo)) for _ in range(500)]
    boots_all = [rng.choice(len(y), len(y)) for _ in range(500)]
    ok = lambda yy, b: yy[b].min() != yy[b].max()
    ci = lambda yy, q, bs: np.percentile([roc_auc_score(yy[b], q[b]) for b in bs if ok(yy, b)], [2.5, 97.5])
    within = lambda yy, q, ind: np.average([roc_auc_score(yy[ind == i], q[ind == i]) for i in np.unique(ind) if yy[ind == i].min() != yy[ind == i].max()],
                                           weights=[(ind == i).sum() for i in np.unique(ind) if yy[ind == i].min() != yy[ind == i].max()])
    f1 = lambda yy, q: f1_score(yy, (q >= np.sort(q)[::-1][int(round(yy.mean() * len(yy))) - 1]).astype(int))
    pa_old = p_all[is_old]
    d = [roc_auc_score(yo[b], pa_old[b]) - roc_auc_score(yo[b], p_old[b]) for b in boots if ok(yo, b)]
    print("\n| 모델 (학습 업종) | 학습 행 | 평가 모집단 | 평가 행 | 피처 | AUC [95% CI] | 업종 내 가중평균 | PR-AUC | F1 | 4업종 모델 대비 쌍체 95% CI |\n|---|---:|---|---:|---:|---|---:|---:|---:|---|")
    lo, hi = ci(y, p_all, boots_all)
    print(f"| 38업종 모델 | {len(tr):,} | 38업종 | {len(y):,} | {len(m.FEATURES)} | {roc_auc_score(y, p_all):.4f} [{lo:.4f}~{hi:.4f}] | {within(y, p_all, ind_va):.4f} | {average_precision_score(y, p_all):.3f} | {f1(y, p_all):.3f} | - |")
    for name, q, n_tr in (("4업종 모델", p_old, len(tr_old)), ("38업종 모델", pa_old, len(tr))):
        lo, hi = ci(yo, q, boots)
        rel = "기준" if name == "4업종 모델" else f"{roc_auc_score(yo, q) - roc_auc_score(yo, p_old):+.4f} [{np.percentile(d, 2.5):+.4f}, {np.percentile(d, 97.5):+.4f}]"
        print(f"| {name} | {n_tr:,} | 기존 4업종 | {len(yo):,} | {len(m.FEATURES)} | {roc_auc_score(yo, q):.4f} [{lo:.4f}~{hi:.4f}] | {within(yo, q, ind_va[is_old]):.4f} | {average_precision_score(yo, q):.3f} | {f1(yo, q):.3f} | {rel} |")
    print("\n업종별 AUC (38업종 모델, 평가 n >= 300):")
    rows = []
    for i in np.unique(ind_va):
        mk = ind_va == i
        if mk.sum() >= 300 and y[mk].min() != y[mk].max():
            rows.append((i, int(mk.sum()), float(y[mk].mean()), roc_auc_score(y[mk], p_all[mk])))
    print("| 업종 | 평가 n | 폐업률 | AUC |\n|---|---:|---:|---:|")
    for i, n, r, a in sorted(rows, key=lambda r: -r[3]):
        print(f"| {i} | {n:,} | {r:.1%} | {a:.3f} |")

    full = pd.concat([matched[s] for s in ["train_2020", "train_2021", "train", "val", "test"]], ignore_index=True)
    m.fit(full, m.FEATURES, cats5, m.PARAMS, save_dir=OUT / "models_all_years")
    spec = {"version": "T_tuned_all", "n_features": len(m.FEATURES), "features": m.FEATURES, "categorical": m.CAT_FEATURES,
            "percentile_by_year": m.PCT, "xgb_params": m.PARAMS, "seeds": list(m.SEEDS), "industries": sorted(set(ind_va)),
            "base_version": "C:/busanAi-ext 확장 업종 학습셋 (인허가 연결률 50% 이상 38개 업종)", "derived": "T_tuned와 같다",
            "categories_models": cats4, "categories_models_all_years": cats5, "train_filter_note": "인허가_매칭 == 1 점포만",
            "xgboost_version": m.xgb.__version__, "val_auc_38": round(float(roc_auc_score(y, p_all)), 4),
            "val_auc_old4_from_38_model": round(float(roc_auc_score(yo, pa_old)), 4)}
    (OUT / "features.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n저장:", OUT)


if __name__ == "__main__":
    main()
