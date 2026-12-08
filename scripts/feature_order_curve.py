"""
중요도 1순위 피처부터 하나씩 더하면서 AUC가 어떻게 변하는지 잰다 (피처 102개 전부). xgboost 필요.

  후보: 중복 제거 후 101개 + 행정동명 = 102개 (select_features_fine.remove_duplicates, 정적 피처 포함)
  순서: 학습 연도(2020~2022 관측, 인허가 연결 점포)로만 계산한 gain 중요도 (시드 3개 평균). val은 순서에 쓰지 않는다.
  평가: 피처를 하나 더할 때마다
        - val AUC: 학습 2020~2022 -> 평가 2023 관측 (시드 3개 평균)
        - 내부 폴드 AUC: (학습 2020 -> 평가 2021) + (학습 2020~2021 -> 평가 2022) 평균 (시드 2개)  <- val을 쓰지 않는 값
  모델 설정은 크기와 상관없이 같다 (강한 규제, colsample 0.5 고정).
테스트는 쓰지 않는다.
출력: docs/data/feature_order_curve.md, docs/data/feature_order_curve.json
"""
import json
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import roc_auc_score

import select_features_fine as S
from build_dataset import FEATURE_GROUPS, PERCENTILE_BY_YEAR

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
PARAMS = dict(max_depth=3, learning_rate=0.015, n_estimators=600, subsample=0.7, colsample_bytree=0.5, min_child_weight=40)
CAT = ["업종", "구", "인허가_업태", "행정동명"]
GROUP = {f: g for g, fs in FEATURE_GROUPS.items() for f in fs}
GROUP.update({"업종": "핵심", "구": "핵심", "프랜차이즈여부": "핵심", "행정동명": "핵심"})
for _f in ["반경300m_동종업종수", "반경300m_전체점포수", "반경300m_밀도", "최근접역거리", "역이용객수", "대로변여부", "동총인구", "20대비율",
           "30-40대비율", "동점포증감률", "업종점포증감률"]:
    GROUP.setdefault(_f, "핵심")


def load(split):
    d = pd.read_parquet(ROOT / "data" / "processed" / f"{split}.parquet")
    d = d[d["인허가_매칭"] == 1].copy()
    for c in PERCENTILE_BY_YEAR:
        if c in d:
            d[c] = d[c].rank(pct=True)
    return d


def main():
    t0 = time.time()
    kept, _ = S.remove_duplicates()
    feats = list(kept) + ["행정동명"]
    D = {s: load(s) for s in ["train_2020", "train_2021", "train", "val"]}
    for c in [c for c in CAT if c in feats]:
        cats = sorted(set().union(*[set(d[c].dropna().astype(str)) for d in D.values()]))
        for d in D.values():
            d[c] = pd.Categorical(d[c].astype(str).where(d[c].notna()), categories=cats)
    print(f"후보 {len(feats)}개", flush=True)
    tr_all = pd.concat([D[s] for s in ["train_2020", "train_2021", "train"]], ignore_index=True)

    # 순서: 학습 연도 gain 중요도 (전체 피처를 넣은 모델, 시드 3개)
    imp = pd.Series(0.0, index=feats)
    for seed in range(3):
        m = xgb.XGBClassifier(tree_method="hist", enable_categorical=True, random_state=seed, **PARAMS)
        m.fit(tr_all[feats], 1 - tr_all["survived"])
        g = pd.Series(m.get_booster().get_score(importance_type="total_gain")).reindex(feats).fillna(0)
        imp = imp.add(g / g.sum(), fill_value=0)
    imp = (imp / 3).sort_values(ascending=False)
    order = list(imp.index)
    print(f"중요도 순서 계산 완료 ({time.time() - t0:.0f}s). 1~5위: {order[:5]}", flush=True)

    inner = [(["train_2020"], "train_2021"), (["train_2020", "train_2021"], "train")]
    rows, prev_val = [], None
    for k in range(1, len(order) + 1):
        f = order[:k]
        ps = []
        for seed in range(3):
            m = xgb.XGBClassifier(tree_method="hist", enable_categorical=True, random_state=seed, **PARAMS)
            m.fit(tr_all[f], 1 - tr_all["survived"]); ps.append(m.predict_proba(D["val"][f])[:, 1])
            if seed == 0:
                train_auc = roc_auc_score(1 - tr_all["survived"], m.predict_proba(tr_all[f])[:, 1])
        val_auc = roc_auc_score(1 - D["val"]["survived"], np.mean(ps, axis=0))
        inner_aucs = []
        for trs, ev in inner:
            tr = pd.concat([D[s] for s in trs], ignore_index=True); pe = []
            for seed in range(2):
                m = xgb.XGBClassifier(tree_method="hist", enable_categorical=True, random_state=seed, **PARAMS)
                m.fit(tr[f], 1 - tr["survived"]); pe.append(m.predict_proba(D[ev][f])[:, 1])
            inner_aucs.append(roc_auc_score(1 - D[ev]["survived"], np.mean(pe, axis=0)))
        row = dict(rank=k, feature=order[k - 1], group=GROUP.get(order[k - 1], "기타"), gain=float(imp.iloc[k - 1]),
                   train_auc=float(train_auc), val_auc=float(val_auc), inner_auc=float(np.mean(inner_aucs)),
                   d_val=None if prev_val is None else float(val_auc - prev_val))
        prev_val = val_auc
        rows.append(row)
        print(f"{k:3d} {order[k - 1]:<22s} gain {row['gain']:.3f} | val {val_auc:.4f} (Δ {row['d_val'] if row['d_val'] is not None else 0:+.4f}) | 내부 {row['inner_auc']:.4f} | 학습 {train_auc:.3f} ({time.time() - t0:.0f}s)", flush=True)

    (ROOT / "docs" / "data" / "feature_order_curve.json").write_text(json.dumps(
        {"params": PARAMS, "n_train": len(tr_all), "n_val": len(D["val"]), "rows": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    best_val = max(rows, key=lambda r: r["val_auc"]); best_in = max(rows, key=lambda r: r["inner_auc"])
    L = ["# 피처를 중요도 순으로 하나씩 더했을 때 AUC (피처 102개 전부)", "",
         "`scripts/feature_order_curve.py`로 생성. 순서는 학습 연도(2020~2022 관측, 인허가 연결 점포 %s개)의 gain 중요도이고 val은 순서에 쓰지 않았다." % f"{len(tr_all):,}",
         "각 단계에서 학습 2020~2022 -> val(2023 관측, 인허가 연결 점포 %s개)의 AUC(시드 3개 평균)와, val을 쓰지 않는 내부 폴드 AUC(학습 2020 -> 2021 관측, 2020~2021 -> 2022 관측 평균, 시드 2개)를 잰다." % f"{len(D['val']):,}",
         "모델 설정은 모든 단계에서 같다 (depth 3, lr 0.015, 600트리, subsample 0.7, colsample 0.5, min_child_weight 40). 테스트 미사용.", "",
         f"- val AUC 최고: **{best_val['rank']}개** ({best_val['val_auc']:.4f}), 내부 폴드 AUC 최고: **{best_in['rank']}개** ({best_in['inner_auc']:.4f})",
         f"- 전체 102개: val {rows[-1]['val_auc']:.4f}, 내부 {rows[-1]['inner_auc']:.4f}, 학습 {rows[-1]['train_auc']:.3f}", "",
         "| 순위 | 추가한 피처 | 묶음 | gain 비중 | 학습 AUC | val AUC | val 변화 | 내부 폴드 AUC |", "|---:|---|---|---:|---:|---:|---:|---:|"]
    for r in rows:
        d = "" if r["d_val"] is None else f"{r['d_val']:+.4f}"
        L.append(f"| {r['rank']} | {r['feature']} | {r['group']} | {r['gain']:.3f} | {r['train_auc']:.3f} | {r['val_auc']:.4f} | {d} | {r['inner_auc']:.4f} |")
    (ROOT / "docs" / "data" / "feature_order_curve.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"완료 {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
