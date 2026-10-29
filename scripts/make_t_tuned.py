"""T_tuned 모델 만들기 (동민님 notebooks/14_t_tuned.ipynb, 15_save_t_tuned.ipynb 구성을 그대로 재현).

피처 39개 = I_brand 54개 - 정적 13 - 본사 5 - 행정동명 + 파생 4
  파생: 동종업종비중 = 반경300m_동종업종수 / 반경300m_전체점포수, 시설면적·영업연수·동종업종수의 같은 스플릿·같은 업종 안 백분위
설정: depth 6, lr 0.015, 600개, subsample 0.8, colsample 0.2, min_child_weight 20, reg_lambda 20, gamma 5, 시드 3개 평균
학습: 인허가_매칭 == 1 점포만. models/ = 관측 2020~2022 학습(검증용), models_all_years/ = 관측 2020~2024 전체 학습(서비스용).
출력: data/processed/versions/T_tuned/{features.json, models/, models_all_years/}  (parquet는 I_brand 것을 그대로 쓴다)
검증: val(2023 관측 -> 2024) 인허가 연결 점포 AUC를 동민님 값 0.6783과 맞춰 보고, 2022 확인 구간, 같은 점포 J_best와의 쌍체 차이를 낸다.
xgboost는 3.2.0 고정 (3.4에서는 저장 모델 로드 시 범주 오류).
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
VERS = ROOT / "data" / "processed" / "versions"
SRC = VERS / "I_brand"
OUT = VERS / "T_tuned"

SPEC = json.loads((SRC / "features.json").read_text(encoding="utf-8"))
STATIC = ["동_이동량_일평균", "이동_오전_일평균", "이동_오후_일평균", "이동_심야_일평균", "오전이동비율", "오후이동비율", "심야이동비율",
          "동업종_일평균매출", "동업종_일평균건수", "동업종_객단가", "업종관련_이동량", "업종관련_이동당_매출", "동업종_매출_대_이동량"]
DERIVED = ["동종업종비중", "시설면적_업종내백분위", "영업연수_업종내백분위", "동종업종수_업종내백분위"]
RANK_SRC = {"시설면적_업종내백분위": "인허가_시설면적", "영업연수_업종내백분위": "인허가_영업연수", "동종업종수_업종내백분위": "반경300m_동종업종수"}
FEATURES = [f for f in SPEC["features"] if f not in STATIC and not f.startswith("본사_") and f != "행정동명"] + DERIVED
CAT_FEATURES = [c for c in SPEC["categorical"] if c in FEATURES]
PCT = SPEC["percentile_by_year"]
PARAMS = dict(max_depth=6, learning_rate=0.015, n_estimators=600, subsample=0.8, colsample_bytree=0.2, min_child_weight=20, reg_lambda=20.0, gamma=5.0)
SEEDS = (0, 1, 2)
J = json.loads((VERS / "J_best" / "features.json").read_text(encoding="utf-8"))
J_PARAMS = dict(max_depth=3, learning_rate=0.015, n_estimators=600, subsample=0.7, colsample_bytree=0.25, min_child_weight=40)


def add_features(x):
    x = x.copy()
    for c in PCT:
        x[c] = x[c].rank(pct=True)
    x["동종업종비중"] = x["반경300m_동종업종수"] / x["반경300m_전체점포수"].replace(0, np.nan)
    by = x.groupby("업종", observed=True)
    for d, s in RANK_SRC.items():
        x[d] = by[s].rank(pct=True)
    return x


def fit(train, feats, cats, params, seeds=SEEDS, save_dir=None):
    X = train[feats].copy()
    for c, v in cats.items():
        X[c] = pd.Categorical(X[c], categories=v)
    models = []
    for s in seeds:
        m = xgb.XGBClassifier(tree_method="hist", enable_categorical=True, random_state=s, n_jobs=-1, **params)
        m.fit(X, 1 - train["survived"])
        if save_dir:
            save_dir.mkdir(parents=True, exist_ok=True)
            m.save_model(save_dir / f"xgb_s{s}.json")
        models.append(m)
    return models


def predict(models, df, feats, cats):
    X = df[feats].copy()
    for c, v in cats.items():
        X[c] = pd.Categorical(X[c], categories=v)
    return np.mean([m.predict_proba(X)[:, 1] for m in models], axis=0)


def main():
    raw = {s: pd.read_parquet(SRC / f"{s}.parquet") for s in ["train_2020", "train_2021", "train", "val", "test"]}
    frames = {s: add_features(d) for s, d in raw.items()}
    matched = {s: d[d["인허가_매칭"] == 1].reset_index(drop=True) for s, d in frames.items()}
    use4 = ["train_2020", "train_2021", "train", "val"]
    cats4 = {c: sorted(set().union(*[set(matched[s][c].dropna()) for s in use4])) for c in CAT_FEATURES}
    cats5 = {c: sorted(set().union(*[set(d[c].dropna()) for d in matched.values()])) for c in CAT_FEATURES}
    tr = pd.concat([matched[s] for s in ["train_2020", "train_2021", "train"]], ignore_index=True)
    va = matched["val"]
    y = (1 - va["survived"]).values
    print(f"학습 {len(tr):,}행, 검증 {len(va):,}행, 피처 {len(FEATURES)}개 (범주 {CAT_FEATURES}), 폐업률 {y.mean():.1%}")

    models = fit(tr, FEATURES, cats4, PARAMS, save_dir=OUT / "models")
    p = predict(models, va, FEATURES, cats4)
    auc = roc_auc_score(y, p)
    print(f"T_tuned val AUC {auc:.4f} (동민님 0.6783)")

    # J_best 같은 점포 쌍체 비교
    jf = J["features"]
    jfr = {s: raw[s].copy() for s in ("train_2020", "train_2021", "train", "val")}
    for s, d in jfr.items():
        for c in J["percentile_by_year"]:
            d[c] = d[c].rank(pct=True)
    jm = {s: d[d["인허가_매칭"] == 1].reset_index(drop=True) for s, d in jfr.items()}
    jcat = {c: sorted(set().union(*[set(jm[s][c].dropna()) for s in jm])) for c in J["categorical"]}
    jtr = pd.concat([jm[s] for s in ("train_2020", "train_2021", "train")], ignore_index=True)
    jmodels = fit(jtr, jf, jcat, J_PARAMS)
    pj = predict(jmodels, jm["val"], jf, jcat)
    rng = np.random.default_rng(0)
    boots = [rng.choice(len(y), len(y)) for _ in range(500)]
    ci = lambda q: np.percentile([roc_auc_score(y[b], q[b]) for b in boots if y[b].min() != y[b].max()], [2.5, 97.5])
    d = [roc_auc_score(y[b], p[b]) - roc_auc_score(y[b], pj[b]) for b in boots if y[b].min() != y[b].max()]
    ind = va["업종"].astype(str).values
    within = lambda q: np.average([roc_auc_score(y[ind == i], q[ind == i]) for i in np.unique(ind)], weights=[(ind == i).sum() for i in np.unique(ind)])
    k = int(round(y.mean() * len(y)))
    f1 = lambda q: f1_score(y, (q >= np.sort(q)[::-1][k - 1]).astype(int))
    print("| 모델 | 학습 행 | 피처 | AUC [95% CI] | 업종 내 가중평균 | PR-AUC | F1 | J_best 대비 쌍체 95% CI |\n|---|---:|---:|---|---:|---:|---:|---|")
    for name, q, nf, rel in (("J_best", pj, len(jf), "기준"), ("T_tuned", p, len(FEATURES), f"{auc - roc_auc_score(y, pj):+.4f} [{np.percentile(d, 2.5):+.4f}, {np.percentile(d, 97.5):+.4f}]")):
        lo, hi = ci(q)
        print(f"| {name} | {len(tr):,} | {nf} | {roc_auc_score(y, q):.4f} [{lo:.4f}~{hi:.4f}] | {within(q):.4f} | {average_precision_score(y, q):.3f} | {f1(q):.3f} | {rel} |")

    # 2022 확인 구간: 2020+2021 관측으로 학습 -> 2022 관측 평가
    t2 = pd.concat([matched["train_2020"], matched["train_2021"]], ignore_index=True)
    m2 = fit(t2, FEATURES, cats4, PARAMS)
    v2 = matched["train"]
    print(f"2022 확인 (학습 {len(t2):,} -> 평가 {len(v2):,}): AUC {roc_auc_score(1 - v2['survived'], predict(m2, v2, FEATURES, cats4)):.4f} (동민님 0.6596~0.661)")

    # 서비스용: 관측 2020~2024 전체 학습
    full = pd.concat([matched[s] for s in ["train_2020", "train_2021", "train", "val", "test"]], ignore_index=True)
    fit(full, FEATURES, cats5, PARAMS, save_dir=OUT / "models_all_years")
    spec = {"version": "T_tuned", "n_features": len(FEATURES), "features": FEATURES, "categorical": CAT_FEATURES,
            "percentile_by_year": PCT, "xgb_params": PARAMS, "seeds": list(SEEDS),
            "base_version": "I_brand (parquet는 I_brand 것을 쓴다)", "removed_static": STATIC, "removed_other": "본사_* 5개, 행정동명",
            "derived": {"동종업종비중": "반경300m_동종업종수 / 반경300m_전체점포수 (0이면 결측)",
                        **{k: f"{v}의 같은 스플릿·같은 업종 안 백분위 (rank pct)" for k, v in RANK_SRC.items()}},
            "categories_models": cats4, "categories_models_all_years": cats5,
            "train_filter_note": "인허가_매칭 == 1 점포만 학습·평가", "label": "survived (1 = 생존, 0 = 폐업). 모델은 1 - survived(폐업)를 맞힌다",
            "xgboost_version": xgb.__version__, "val_auc_service_basis": round(float(auc), 4)}
    (OUT / "features.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    print("저장:", OUT)


if __name__ == "__main__":
    main()
