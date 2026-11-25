"""모델 성능 극대화: 부산 38업종 T_tuned_all 위에서 (1) KOSIS 피처 묶음 선택 (2) XGBoost 설정 탐색 (3) 블렌딩을 하되,
**선택은 학습 연도 안의 시간순 폴드 2개로만** 하고 val(2023 -> 2024)은 마지막에 한 번만 잰다 (K_robust와 같은 원칙). 시험 구간은 쓰지 않는다.
  폴드 A: 학습 2020 관측 -> 평가 2021 관측
  폴드 B: 학습 2020~2021 관측 -> 평가 2022 관측
모두 인허가 연결 점포. 기준 = T_tuned_all (39피처, depth 6 설정).
단계
  1. KOSIS 묶음 G1~G7을 하나씩 더해 두 폴드 모두에서 올랐고 평균 +0.0005 이상인 것만 채택
  2. 채택 피처로 XGBoost 설정 무작위 탐색 (T_tuned 설정 포함 후보 N개), 두 폴드 평균 AUC가 가장 높은 설정 채택
  3. 채택 구성을 학습 2020~2022 -> val로 한 번만 평가. 기준 T_tuned_all과 같은 점포 쌍체 비교 (38업종 전체, 기존 4업종)
  4. 참고: 같은 구성에 CatBoost Ordered를 섞은 평균 (선택 단계에는 넣지 않았다)
실행: python maximize_model.py [탐색 후보 수=24]
출력: 콘솔 표, data/processed/versions/T_max_all/ (models, features.json, 선택 기록 search_log.json)
"""
import json
import sys
import time
import warnings

import numpy as np
import pandas as pd
from catboost import CatBoostClassifier
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score

import kosis_feature_experiment as k
import make_t_tuned as m

warnings.filterwarnings("ignore")
OUT = m.VERS / "T_max_all"
N_CAND = int(sys.argv[1]) if len(sys.argv) > 1 else 24
OLD4 = k.OLD4


def build_data():
    data = k.load()
    pop, gpop = k.dong_population(), k.gu_population()
    groups = {"G1 동인구동태": k.g1(pop), "G2 동외국인": k.g2(pop), "G3 구사업자동태": k.g3(), "G4 구인구이동": k.g4(gpop),
              "G5 구소득": k.g5(), "G6 구산업사업체": k.g6(gpop), "G7 업종신규": k.g7()}
    cols = {}
    for name, (tab, keys) in groups.items():
        cols[name] = [c for c in tab.columns if c not in keys]
        tab = tab.drop_duplicates(keys)
        for s in data:
            data[s] = data[s].merge(tab, on=keys, how="left")
    return data, cols


def fold_auc(data, cats, feats, params, folds, seeds):
    res = []
    for train_keys, eval_key in folds:
        tr = pd.concat([data[s] for s in train_keys], ignore_index=True)
        ev = data[eval_key]
        p = m.predict(m.fit(tr, feats, cats, params, seeds=seeds), ev, feats, cats)
        res.append(roc_auc_score(1 - ev["survived"], p))
    return res


def sample_params(rng):
    return dict(max_depth=int(rng.choice([4, 5, 6, 7, 8])), learning_rate=float(rng.choice([0.01, 0.015, 0.02, 0.03])),
                n_estimators=int(rng.choice([400, 600, 900, 1200])), subsample=float(rng.choice([0.6, 0.7, 0.8, 0.9])),
                colsample_bytree=float(rng.choice([0.15, 0.2, 0.3, 0.4])), min_child_weight=int(rng.choice([10, 20, 40, 80])),
                reg_lambda=float(rng.choice([5.0, 20.0, 50.0, 100.0])), gamma=float(rng.choice([0.0, 2.0, 5.0, 10.0])))


def main():
    t0 = time.time()
    log = {"folds": "A: 2020->2021, B: 2020~2021->2022"}
    data, cols = build_data()
    cats = {c: sorted(set().union(*[set(d[c].dropna()) for d in data.values()])) for c in m.CAT_FEATURES}
    folds = [(("train_2020",), "train_2021"), (("train_2020", "train_2021"), "train")]
    base_feats = list(m.FEATURES)
    print(f"[{time.time() - t0:.0f}s] 데이터 준비 끝: " + ", ".join(f"{s} {len(d):,}" for s, d in data.items()), flush=True)

    # 1. 피처 묶음 선택
    seeds = (0, 1)
    base = fold_auc(data, cats, base_feats, m.PARAMS, folds, seeds)
    print(f"기준 T_tuned_all 폴드 AUC A {base[0]:.4f} / B {base[1]:.4f}", flush=True)
    chosen, rows = [], []
    for name, c in cols.items():
        r = fold_auc(data, cats, base_feats + c, m.PARAMS, folds, seeds)
        d = [r[0] - base[0], r[1] - base[1]]
        keep = d[0] > 0 and d[1] > 0 and np.mean(d) >= 0.0005
        rows.append((name, len(c), d[0], d[1], keep))
        if keep:
            chosen += c
        print(f"  {name}: A {d[0]:+.4f} / B {d[1]:+.4f} -> {'채택' if keep else '제외'}  [{time.time() - t0:.0f}s]", flush=True)
    feats = base_feats + chosen
    log["feature_groups"] = [{"group": n, "n": nn, "foldA": a, "foldB": b, "chosen": kp} for n, nn, a, b, kp in rows]
    log["features_added"] = chosen
    print(f"채택 피처 {len(chosen)}개 -> 총 {len(feats)}개: {chosen}", flush=True)

    # 2. 설정 탐색
    rng = np.random.default_rng(42)
    cands = [("T_tuned 설정", dict(m.PARAMS))] + [(f"후보{i + 1}", sample_params(rng)) for i in range(N_CAND)]
    scored = []
    for name, params in cands:
        r = fold_auc(data, cats, feats, params, folds, (0,))
        scored.append((float(np.mean(r)), r, name, params))
        print(f"  {name}: A {r[0]:.4f} B {r[1]:.4f} 평균 {np.mean(r):.4f}  {params}  [{time.time() - t0:.0f}s]", flush=True)
    scored.sort(key=lambda x: -x[0])
    best_mean, best_r, best_name, best = scored[0]
    log["search"] = [{"name": n, "foldA": r[0], "foldB": r[1], "mean": s, "params": p} for s, r, n, p in scored]
    print(f"\n채택 설정: {best_name} (폴드 평균 {best_mean:.4f}) {best}", flush=True)

    # 3. val 한 번
    tr = pd.concat([data[s] for s in ("train_2020", "train_2021", "train")], ignore_index=True)
    va = data["val"]
    y = (1 - va["survived"]).values
    ind = va["업종"].astype(str).values
    is4 = np.isin(ind, OLD4)
    OUT.mkdir(parents=True, exist_ok=True)
    p_base = m.predict(m.fit(tr, base_feats, cats, m.PARAMS), va, base_feats, cats)
    models = m.fit(tr, feats, cats, best, save_dir=OUT / "models")
    p_new = m.predict(models, va, feats, cats)
    # 참고: 같은 구성 + CatBoost Ordered 평균
    def cprep(df):
        X = df[feats].copy()
        for c in m.CAT_FEATURES:
            X[c] = X[c].astype(str)
        return X
    pc = []
    for s in (0, 1, 2):
        cb = CatBoostClassifier(boosting_type="Ordered", depth=min(best["max_depth"], 8), learning_rate=0.03, iterations=600, l2_leaf_reg=20, rsm=0.2,
                                random_seed=s, thread_count=-1, verbose=0, cat_features=list(m.CAT_FEATURES))
        cb.fit(cprep(tr), 1 - tr["survived"])
        pc.append(cb.predict_proba(cprep(va))[:, 1])
    p_blend = 0.5 * p_new + 0.5 * np.mean(pc, axis=0)
    # 같은 학습 행에서 4업종만 학습한 T_tuned (원래 서비스 후보) 참고
    tr4 = tr[tr["업종"].astype(str).isin(OLD4)]
    p_t4 = m.predict(m.fit(tr4, base_feats, cats, m.PARAMS), va, base_feats, cats)

    models_out = {"T_tuned (4업종만 학습)": p_t4, "T_tuned_all (기준)": p_base, f"T_max_all ({len(feats)}피처, 탐색 설정)": p_new,
                  "T_max_all + CatBoost 평균 (참고)": p_blend}
    for label, mask in (("38업종 전체", np.ones(len(y), bool)), ("기존 4업종", is4)):
        yy, ii = y[mask], ind[mask]
        rng = np.random.default_rng(0)
        boots = [b for b in (rng.choice(len(yy), len(yy)) for _ in range(500)) if yy[b].min() != yy[b].max()]
        ok = [i for i in np.unique(ii) if yy[ii == i].min() != yy[ii == i].max()]
        within = lambda q: np.average([roc_auc_score(yy[ii == i], q[ii == i]) for i in ok], weights=[(ii == i).sum() for i in ok])
        kk = int(round(yy.mean() * len(yy)))
        f1 = lambda q: f1_score(yy, (q >= np.sort(q)[::-1][kk - 1]).astype(int))
        b = p_base[mask]
        print(f"\n### {label} (val {mask.sum():,}행, 폐업률 {yy.mean():.1%})\n\n| 모델 | 학습 행 | 피처 | AUC [95% CI] | T_tuned_all 대비 [쌍체 95% CI] | 업종 내 가중평균 | PR-AUC | F1 |\n|---|---:|---:|---|---|---:|---:|---:|")
        for name, p in models_out.items():
            if mask is not None and name.startswith("T_tuned (4"):
                pass
            q = p[mask]
            auc = roc_auc_score(yy, q)
            lo, hi = np.percentile([roc_auc_score(yy[bb], q[bb]) for bb in boots], [2.5, 97.5])
            dd = [roc_auc_score(yy[bb], q[bb]) - roc_auc_score(yy[bb], b[bb]) for bb in boots]
            rel = "기준" if name.startswith("T_tuned_all") else f"{auc - roc_auc_score(yy, b):+.4f} [{np.percentile(dd, 2.5):+.4f}, {np.percentile(dd, 97.5):+.4f}]"
            nrow = len(tr4) if name.startswith("T_tuned (4") else len(tr)
            nf = len(base_feats) if name.startswith(("T_tuned (4", "T_tuned_all")) else len(feats)
            print(f"| {name} | {nrow:,} | {nf} | {auc:.4f} [{lo:.4f}~{hi:.4f}] | {rel} | {within(q):.4f} | {average_precision_score(yy, q):.3f} | {f1(q):.3f} |", flush=True)
        if label == "기존 4업종":
            print("\n업종별 AUC (기존 4업종):")
            for name, p in models_out.items():
                print(f"  {name}: " + ", ".join(f"{i} {roc_auc_score(yy[ii == i], p[mask][ii == i]):.4f}" for i in OLD4))
    spec = {"version": "T_max_all", "features": feats, "added_kosis": chosen, "xgb_params": best, "categorical": m.CAT_FEATURES, "categories": cats,
            "percentile_by_year": m.PCT, "train": "관측 2020~2022 인허가 연결 38업종", "selection": "학습 연도 안 시간순 폴드 2개 (val 미사용)",
            "val_auc_38": float(roc_auc_score(y, p_new)), "val_auc_old4": float(roc_auc_score(y[is4], p_new[is4])), "xgboost_version": m.xgb.__version__}
    (OUT / "features.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "search_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n저장: {OUT}  (총 {time.time() - t0:.0f}초)")


if __name__ == "__main__":
    main()
