"""
과적합을 줄이는 피처 선택과 규제 설정 (K_robust 버전). xgboost 필요.

교수님 지침 4가지를 따른다: (1) 피처 중요도 확인 (2) 상관 높은 피처 제거 (3) 규제 강화 (L1, L2, 깊이, 최소 샘플)
(4) 단계적 선택 (후진 제거).
기존 선택(select_features_fine.py, select_by_size.py)과 다른 점: **검증 연도(val 2023 관측)를 선택에 쓰지 않는다.**
학습 연도 안의 시간 순서 폴드 2개로만 피처와 설정을 고르고, val은 마지막에 한 번만 잰다.
  폴드 1: 학습 2020 관측 -> 평가 2021 관측
  폴드 2: 학습 2020~2021 관측 -> 평가 2022 관측
모두 인허가 연결 점포로 학습·평가한다. 이동·매출·생활인구·공시지가처럼 전 시점에 같은 값을 쓰는 정적 피처는 후보에서 뺀다 (미래 정보 혼입).
테스트(2024 -> 2025)는 쓰지 않는다.

출력: docs/data/robust_selection.md, docs/data/robust_selection.json (make_versions.py의 K_robust가 읽는다)
"""
import json
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from scipy.stats import rankdata
from sklearn.metrics import roc_auc_score

from build_dataset import (CATEGORICAL, EXTRA_CATEGORICAL, EXTRA_FEATURES, FEATURE_GROUPS, FEATURES, META,
                           PERCENTILE_BY_YEAR)

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"
CORR_LIMIT = 0.90
INNER = [(["train_2020"], "train_2021"), (["train_2020", "train_2021"], "train")]
STATIC_GROUPS = ["mobility", "sales_proxy", "hourly_sales", "living_pop", "hourly_combo", "land_price"]
EXCLUDE = (set(META) | {"관측시점", "생존판정시점", "survived", "신규개업", "인허가_매칭"}) - {"행정동명"}
CAT = ["업종", "구", "인허가_업태", "행정동명"]
BASE_PARAMS = dict(max_depth=3, learning_rate=0.015, n_estimators=600, subsample=0.7, colsample_bytree=0.25, min_child_weight=40)


def load(split):
    d = pd.read_parquet(PROCESSED / f"{split}.parquet")
    d = d[d["인허가_매칭"] == 1].copy()
    for c in PERCENTILE_BY_YEAR:
        if c in d:
            d[c] = d[c].rank(pct=True)
    return d


DATA = {s: load(s) for s in ["train_2020", "train_2021", "train", "val"]}
static = {f for g in STATIC_GROUPS for f in FEATURE_GROUPS[g]}
POOL = [c for c in dict.fromkeys(list(FEATURES.values()) + EXTRA_FEATURES + EXTRA_CATEGORICAL + ["행정동명"])
        if c in DATA["val"] and c not in EXCLUDE and c not in static]
for c in [c for c in CAT if c in POOL]:
    cats = sorted(set().union(*[set(d[c].dropna().astype(str)) for d in DATA.values()]))
    for d in DATA.values():
        d[c] = pd.Categorical(d[c].astype(str).where(d[c].notna()), categories=cats)


def uni_auc(x, y):
    m = x.notna().to_numpy()
    if m.sum() < 200 or len(set(y[m])) < 2:
        return 0.5
    r = rankdata(x[m]); n1 = (y[m] == 1).sum(); n0 = m.sum() - n1
    a = (r[y[m] == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)
    return max(a, 1 - a)


def prune_correlated(pool):
    """(2) 상관 높은 피처 제거. 거의 상수 컬럼과 |Spearman| >= CORR_LIMIT 쌍(단변량 AUC가 낮은 쪽)을 뺀다."""
    train = pd.concat([DATA[s] for s in ["train_2020", "train_2021", "train"]], ignore_index=True)
    y = (1 - train["survived"]).to_numpy()
    numeric = [c for c in pool if c not in CAT]
    removed, keep = [], list(pool)
    for c in numeric:
        top = train[c].value_counts(dropna=False, normalize=True)
        if len(top) and top.iloc[0] >= 0.995:
            removed.append((c, "거의 상수")); keep.remove(c)
    num = [c for c in keep if c not in CAT]
    sample = train.sample(min(30000, len(train)), random_state=0)
    corr = sample[num].apply(lambda s: s.rank(pct=True)).corr(min_periods=500).abs()
    auc = {c: uni_auc(train[c], y) for c in num}
    dropped = set()
    for c in sorted(num, key=lambda c: -auc[c]):
        if c in dropped:
            continue
        for o in num:
            if o != c and o not in dropped and corr.loc[c, o] >= CORR_LIMIT:
                dropped.add(o); removed.append((o, f"{c}와 상관 {corr.loc[c, o]:.2f}"))
    return [c for c in keep if c not in dropped], removed


def inner_eval(feats, params, seeds=(0, 1), importance=False):
    aucs, imp = [], pd.Series(0.0, index=feats)
    p = {**params}
    for trs, ev in INNER:
        tr = pd.concat([DATA[s] for s in trs], ignore_index=True); te = DATA[ev]; ps = []
        for seed in seeds:
            m = xgb.XGBClassifier(tree_method="hist", enable_categorical=True, random_state=seed, **p)
            m.fit(tr[feats], 1 - tr["survived"]); ps.append(m.predict_proba(te[feats])[:, 1])
            if importance:
                g = pd.Series(m.get_booster().get_score(importance_type="total_gain")).reindex(feats).fillna(0)
                imp = imp.add(g / max(g.sum(), 1e-9), fill_value=0)
        aucs.append(roc_auc_score(1 - te["survived"], np.mean(ps, axis=0)))
    return float(np.mean(aucs)), aucs, imp


def val_eval(feats, params, seeds=range(5)):
    tr = pd.concat([DATA[s] for s in ["train_2020", "train_2021", "train"]], ignore_index=True); te = DATA["val"]
    ps, trs = [], []
    for seed in seeds:
        m = xgb.XGBClassifier(tree_method="hist", enable_categorical=True, random_state=seed, **params)
        m.fit(tr[feats], 1 - tr["survived"])
        ps.append(m.predict_proba(te[feats])[:, 1]); trs.append(roc_auc_score(1 - tr["survived"], m.predict_proba(tr[feats])[:, 1]))
    return roc_auc_score(1 - te["survived"], np.mean(ps, axis=0)), float(np.mean(trs)), len(tr), len(te)


def main():
    t0 = time.time()
    keep, removed = prune_correlated(POOL)
    print(f"후보 {len(POOL)}개(정적 피처 제외) -> 상관·상수 제거 후 {len(keep)}개", flush=True)

    # (4) 후진 제거: 폴드 평균 AUC와 중요도(gain)로 낮은 것부터 10%씩
    feats, rounds = list(keep), []
    while True:
        score, folds, imp = inner_eval(feats, {**BASE_PARAMS, "colsample_bytree": float(min(1, max(0.25, 10 / len(feats))))}, importance=True)
        rounds.append({"n": len(feats), "inner_auc": score, "folds": folds, "features": list(feats)})
        print(f"[{len(feats):3d}개] 내부 폴드 AUC {score:.4f} ({folds[0]:.4f}, {folds[1]:.4f}) ({time.time() - t0:.0f}s)", flush=True)
        if len(feats) <= 8:
            break
        drop = imp.sort_values().index[:max(1, int(len(feats) * 0.10))].tolist()
        feats = [f for f in feats if f not in drop]
    best_score = max(r["inner_auc"] for r in rounds)
    se = float(np.std([r["inner_auc"] for r in rounds if r["inner_auc"] >= best_score - 0.01])) or 0.001
    chosen = min((r for r in rounds if r["inner_auc"] >= best_score - max(se, 0.0005)), key=lambda r: r["n"])
    print(f"내부 폴드 최고 {best_score:.4f}, 선택(최고에서 {max(se, 0.0005):.4f} 이내 중 가장 작은 크기): {chosen['n']}개", flush=True)
    feats = chosen["features"]

    # (3) 규제 설정 탐색: L1(reg_alpha), L2(reg_lambda), 깊이, 최소 샘플, gamma, 트리 수
    rng = np.random.RandomState(0)
    grid = dict(max_depth=[2, 3, 4], learning_rate=[0.01, 0.02, 0.03, 0.05], n_estimators=[200, 400, 600, 800],
                subsample=[0.6, 0.7, 0.8], colsample_bytree=[0.3, 0.5, 0.7], min_child_weight=[10, 20, 40, 80],
                reg_lambda=[1, 10, 30, 100], reg_alpha=[0, 1, 5, 20], gamma=[0, 0.5, 2])
    trials = [{**BASE_PARAMS}] + [{k: v[rng.randint(len(v))] for k, v in grid.items()} for _ in range(40)]
    scored = []
    for i, p in enumerate(trials):
        s, folds, _ = inner_eval(feats, p, seeds=(0,))
        scored.append((s, p))
    scored.sort(key=lambda x: -x[0])
    top = [(inner_eval(feats, p, seeds=(0, 1, 2))[0], p) for _, p in scored[:5]]
    top.sort(key=lambda x: -x[0])
    best_params = top[0][1]
    print(f"설정 탐색 {len(trials)}개 -> 내부 폴드 최고 {top[0][0]:.4f} (기존 설정 {inner_eval(feats, BASE_PARAMS, seeds=(0, 1, 2))[0]:.4f}) {best_params}", flush=True)

    # val은 마지막에 한 번만
    N_BEST = [c for c in __import__("make_versions").VERSIONS["J_best"] if c in DATA["val"]]
    res = {}
    for name, f, p in [("K_robust", feats, best_params), ("K_robust 피처 + 기존 설정", feats, BASE_PARAMS), ("J_best", N_BEST, {**BASE_PARAMS, "colsample_bytree": 0.25})]:
        a, train_a, ntr, nte = val_eval(f, p)
        res[name] = dict(val_auc=a, train_auc=train_a, gap=train_a - a, n_features=len(f), n_train=ntr, n_val=nte)
        print(f"{name}: 피처 {len(f)}개, 학습 AUC {train_a:.3f}, val AUC {a:.3f}, 차이 {train_a - a:.3f}", flush=True)

    out = {"pool": len(POOL), "after_prune": len(keep), "removed": [{"feature": c, "reason": w} for c, w in removed],
           "rounds": [{k: v for k, v in r.items() if k != "features"} for r in rounds], "selected": feats, "n_selected": len(feats),
           "inner_auc": chosen["inner_auc"], "params": best_params, "param_search_top": [{"inner_auc": s, "params": p} for s, p in top],
           "val": res}
    (ROOT / "docs" / "data" / "robust_selection.json").write_text(json.dumps(out, ensure_ascii=False, indent=2, default=lambda o: o.item() if hasattr(o, "item") else str(o)) + "\n", encoding="utf-8")
    print(f"완료 {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
