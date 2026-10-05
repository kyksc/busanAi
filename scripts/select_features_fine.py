"""
피처 단위 정리와 선택. 후보 피처 전체에서 (1) 중복을 없애고 (2) 후진 제거로 가장 좋은 조합을 찾는다. xgboost 필요.

1) 중복 제거 (학습 연도 데이터만 사용)
   - 값이 완전히 같은 컬럼: 하나만 남긴다
   - 한 값이 99.5% 이상인 거의 상수 컬럼: 제거
   - Spearman 상관 |r| >= 0.97인 쌍: 단변량 AUC가 높은 쪽만 남긴다 (그룹 단위로 묶어서 처리)
2) 후진 제거: 남은 피처로 학습해 중요도(gain)가 낮은 8%를 빼고, 매 단계 2개 폴드 평균 AUC를 잰다.
   폴드 1: 학습 2020·2021 -> 평가 2022 관측 (train.parquet), 폴드 2: 학습 2020~2022 -> 평가 2023 관측 (val.parquet).
   평가는 검증 점포 전체 (PRD 지표). 가장 높은 평균 AUC에서 0.0005 이내인 가장 적은 피처 수를 고른다.
   테스트셋은 쓰지 않는다. val이 선택에 쓰였으므로 최종 val AUC는 약간 낙관적이다.
   한계: 정적 피처(공시지가, 이동, 시간 매출·생활인구)는 2022 이전 시점에 미래 정보가 섞여 있어 유리하게 나올 수 있다.
출력: docs/data/feature_selection_fine.md, docs/data/feature_selection_fine.json (make_versions.py의 N_best가 읽는다)
"""
import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from scipy.stats import rankdata
from sklearn.metrics import roc_auc_score

from build_dataset import CATEGORICAL, EXTRA_CATEGORICAL, EXTRA_FEATURES, FEATURES, META, PERCENTILE_BY_YEAR
from make_versions import DEFAULT_PARAMS, VERSION_PARAMS

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"
SEEDS = (0, 1)
DROP_FRACTION = 0.08
MIN_FEATURES = 6
CORR_LIMIT = 0.97
FOLDS = [(["train_2020", "train_2021"], "train"), (["train_2020", "train_2021", "train"], "val")]
EXCLUDE = set(META) | {"관측시점", "생존판정시점", "survived", "신규개업", "인허가_매칭"}
CAT = CATEGORICAL + EXTRA_CATEGORICAL


def load(split):
    d = pd.read_parquet(PROCESSED / f"{split}.parquet")
    for c in PERCENTILE_BY_YEAR:
        if c in d:
            d[c] = d[c].rank(pct=True)
    return d


DATA = {s: load(s) for s in ["train_2020", "train_2021", "train", "val"]}
POOL = [c for c in dict.fromkeys(list(FEATURES.values()) + EXTRA_FEATURES + EXTRA_CATEGORICAL) if c in DATA["val"] and c not in EXCLUDE]
for c in [c for c in CAT if c in POOL]:
    cats = sorted(set().union(*[set(d[c].dropna().astype(str)) for d in DATA.values()]))
    for d in DATA.values():
        d[c] = pd.Categorical(d[c].astype(str).where(d[c].notna()), categories=cats)


def univariate_auc(x, y):
    m = x.notna().to_numpy()
    if m.sum() < 200 or len(set(y[m])) < 2:
        return 0.5
    r = rankdata(x[m])
    n1 = (y[m] == 1).sum()
    n0 = m.sum() - n1
    a = (r[y[m] == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)
    return max(a, 1 - a)


def remove_duplicates():
    train = pd.concat([DATA[s] for s in ["train_2020", "train_2021", "train"]], ignore_index=True)
    y = (1 - train["survived"]).to_numpy()
    removed, kept = [], list(POOL)
    numeric = [c for c in POOL if c not in CAT]
    # 1. 완전 동일 컬럼, 2. 거의 상수
    seen = {}
    for c in numeric:
        s = train[c]
        top = s.value_counts(dropna=False, normalize=True)
        if len(top) and top.iloc[0] >= 0.995:
            removed.append((c, "거의 상수 (한 값이 99.5% 이상)")); kept.remove(c); continue
        key = pd.util.hash_pandas_object(s.fillna(-9e9), index=False).sum()
        if key in seen and train[seen[key]].fillna(-9e9).equals(s.fillna(-9e9)):
            removed.append((c, f"{seen[key]}와 값이 완전히 같음")); kept.remove(c); continue
        seen[key] = c
    # 3. 상관 높은 쌍
    num_kept = [c for c in kept if c not in CAT]
    sample = train.sample(30000, random_state=0)
    corr = sample[num_kept].apply(lambda s: s.rank(pct=True)).corr(min_periods=500).abs()
    auc = {c: univariate_auc(train[c], y) for c in num_kept}
    dropped = set()
    for c in sorted(num_kept, key=lambda c: -auc[c]):
        if c in dropped:
            continue
        for o in num_kept:
            if o != c and o not in dropped and corr.loc[c, o] >= CORR_LIMIT:
                dropped.add(o)
                removed.append((o, f"{c}와 상관 {corr.loc[c, o]:.3f} (단변량 AUC {auc[c]:.3f} vs {auc[o]:.3f})"))
    kept = [c for c in kept if c not in dropped]
    return kept, removed


def fit_eval(feats, with_importance=False):
    aucs, matched_aucs, imp = [], [], pd.Series(0.0, index=feats)
    params = {**DEFAULT_PARAMS, **VERSION_PARAMS["M_brand"]}
    params["colsample_bytree"] = float(min(1.0, max(0.25, 10 / len(feats))))
    for train_splits, ev in FOLDS:
        tr = pd.concat([DATA[s] for s in train_splits], ignore_index=True)
        te = DATA[ev]
        preds = []
        for seed in SEEDS:
            m = xgb.XGBClassifier(tree_method="hist", enable_categorical=True, random_state=seed, **params)
            m.fit(tr[feats], 1 - tr["survived"])
            preds.append(m.predict_proba(te[feats])[:, 1])
            if with_importance:
                g = pd.Series(m.get_booster().get_score(importance_type="gain"))
                imp = imp.add(g.reindex(feats).fillna(0), fill_value=0)
        p = np.mean(preds, axis=0)
        y = 1 - te["survived"].to_numpy()
        aucs.append(roc_auc_score(y, p))
        mk = (te["인허가_매칭"] == 1).to_numpy()
        matched_aucs.append(roc_auc_score(y[mk], p[mk]))
    return float(np.mean(aucs)), aucs, float(np.mean(matched_aucs)), imp


def main():
    t0 = time.time()
    kept, removed = remove_duplicates()
    print(f"후보 {len(POOL)}개 -> 중복 제거 후 {len(kept)}개 ({time.time() - t0:.0f}s)", flush=True)
    for c, why in removed:
        print("  제거:", c, "-", why, flush=True)

    feats = list(kept)
    rounds = []
    while True:
        score, folds, matched, imp = fit_eval(feats, with_importance=True)
        rounds.append({"n": len(feats), "auc": score, "folds": folds, "matched_auc": matched, "features": list(feats)})
        print(f"[{len(feats):3d}개] 평균 AUC {score:.4f} (폴드 {folds[0]:.4f}, {folds[1]:.4f}) | 매칭 점포만 {matched:.4f} ({time.time() - t0:.0f}s)", flush=True)
        if len(feats) <= MIN_FEATURES:
            break
        n_drop = max(1, int(len(feats) * DROP_FRACTION))
        drop = imp.sort_values().index[:n_drop].tolist()
        feats = [f for f in feats if f not in drop]

    best_score = max(r["auc"] for r in rounds)
    best = min((r for r in rounds if r["auc"] >= best_score - 0.0005), key=lambda r: r["n"])
    print(f"\n최고 평균 AUC {best_score:.4f}, 선택: {best['n']}개 (AUC {best['auc']:.4f})", flush=True)

    out = {"pool": len(POOL), "after_dedup": len(kept), "removed": [{"feature": c, "reason": w} for c, w in removed],
           "rounds": [{k: v for k, v in r.items() if k != "features"} for r in rounds],
           "selected": best["features"], "n_selected": best["n"], "mean_auc": best["auc"], "folds": best["folds"],
           "matched_auc": best["matched_auc"]}
    (ROOT / "docs" / "data" / "feature_selection_fine.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = ["# 피처 단위 선택: 중복 제거 + 후진 제거", "",
             "`scripts/select_features_fine.py`로 생성. 후보 피처 전체에서 중복을 없애고, 중요도가 낮은 피처를 8%씩 빼며 평가했다.",
             "평가: 폴드 1(학습 2020·2021 -> 평가 2022 관측), 폴드 2(학습 2020~2022 -> 평가 2023 val)의 평균 AUC, 검증 점포 전체(PRD 지표).",
             "테스트셋은 쓰지 않았다. val이 선택에 쓰였으므로 val AUC는 약간 낙관적이다.", "",
             f"## 1. 중복 제거: 후보 {len(POOL)}개 -> {len(kept)}개", "", "| 제거한 피처 | 이유 |", "|---|---|"]
    lines += [f"| {c} | {w} |" for c, w in removed]
    lines += ["", "## 2. 후진 제거 과정", "", "| 피처 수 | 평균 AUC | 폴드 1 | 폴드 2(val) | 매칭 점포만 |", "|---:|---:|---:|---:|---:|"]
    lines += [f"| {r['n']} | {r['auc']:.4f} | {r['folds'][0]:.4f} | {r['folds'][1]:.4f} | {r['matched_auc']:.4f} |" for r in rounds]
    lines += ["", f"## 3. 선택: {best['n']}개 (평균 AUC {best['auc']:.4f}, 폴드 {best['folds'][0]:.4f} / {best['folds'][1]:.4f})", "",
              ", ".join(best["features"])]
    (ROOT / "docs" / "data" / "feature_selection_fine.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"완료 {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
