"""전체 연도(관측 2020~2024) 서빙 모델 학습 (부산+서울, 61피처, T_bc3h_seoul과 같은 설정).

입력: data/interim/all_years/bc3h_all_years.parquet (상철 2026-11-26, 933,209행. 백분위 변환·대상 점포 필터 끝난 표)
출력: model/t_bc3h_all/xgb_s{0,1,2}.json, train_info.json

1. 재현 확인: 스플릿 train_2020·train_2021·train(관측 2020~2022)만으로 학습 → val(2023)에서
   T_bc3h_seoul 기록(부산 0.6798, 서울 0.6838)·받은 모델 예측과 같은지 확인. 다르면 멈춘다
2. 전체 연도 학습: 관측 2020~2024 전부. 시험 볼 데이터가 남지 않으므로 성능은 1단계 모델의 기존 test 숫자로 보고한다
   (마지막 해 2024→2025 라벨은 인허가 폐업신고 일치율 92%로 가장 덜 정확함, README)

실행: .venv/bin/python -u scripts/train_all_years.py
"""
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import roc_auc_score
from xgboost import XGBClassifier

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "interim" / "all_years" / "bc3h_all_years.parquet"
SERVING = ROOT / "model" / "t_bc3h_seoul"  # 상철 T_bc3h_seoul 모델 (비교용)
OUT = ROOT / "model" / "t_bc3h_all"
TRAIN_SPLITS = ["train_2020", "train_2021", "train"]

spec = json.loads((SERVING / "seoul" / "features.json").read_text(encoding="utf-8"))
FEATURES, CATS = spec["features"], spec["categories"]
PARAMS, SEEDS = spec["train"]["params"], spec["train"]["seeds"]
RECORD = {"부산": 0.6798, "서울": 0.6838}


def frame(df):
    X = df[FEATURES].copy()
    for c in spec["categorical"]:
        X[c] = pd.Categorical(X[c].astype(str), categories=CATS[c])
    return X


def fit(df, tag):
    models = []
    for s in SEEDS:
        t = time.time()
        m = XGBClassifier(tree_method="hist", enable_categorical=True, random_state=s, n_jobs=-1, **PARAMS)
        m.fit(frame(df), 1 - df["survived"])  # 1 = 폐업
        models.append(m)
        print(f"  [{tag}] 시드 {s} 학습 {time.time() - t:.0f}초")
    return models


def closure_prob(models, df):
    return np.mean([m.predict_proba(frame(df))[:, 1] for m in models], axis=0)


def main():
    d = pd.read_parquet(DATA)
    unknown = {c: sorted(set(d[c].astype(str)) - set(CATS[c])) for c in spec["categorical"]}
    assert not any(unknown.values()), f"학습 범주에 없는 값: {unknown}"
    print(f"전체 {len(d):,}행, 스플릿 {d['스플릿'].value_counts().to_dict()}")

    # ---------- 1. 재현 확인 ----------
    tr, va = d[d["스플릿"].isin(TRAIN_SPLITS)], d[d["스플릿"] == "val"]
    print(f"\n1. 재현 확인: 학습 {len(tr):,}행 (기록 {spec['train']['rows']:,}), val {len(va):,}행")
    models = fit(tr, "2020~2022")
    p = closure_prob(models, va)
    dm = xgb.DMatrix(frame(va), enable_categorical=True)
    given = [SERVING / f.removeprefix("../") for f in spec["model_files"]]  # model/t_bc3h_seoul/xgb_s*.json (git 밖)
    p_given = np.mean([xgb.Booster(model_file=str(f)).predict(dm) for f in given], axis=0)
    y = (1 - va["survived"]).to_numpy()
    repro = {}
    for city in ["부산", "서울"]:
        k = (va["도시"] == city).to_numpy()
        a, b = roc_auc_score(y[k], p[k]), roc_auc_score(y[k], p_given[k])
        repro[city] = {"val_auc_재학습": round(a, 4), "val_auc_받은모델": round(b, 4), "기록": RECORD[city]}
        print(f"  {city} val AUC 재학습 {a:.4f} / 받은 모델 {b:.4f} / 기록 {RECORD[city]}")
    diff = float(np.abs(p - p_given).max())
    print(f"  받은 모델과 예측 차이 최대 {diff:.6f}, 상관 {np.corrcoef(p, p_given)[0, 1]:.6f}")
    assert all(abs(v["val_auc_재학습"] - RECORD[c]) < 0.0015 for c, v in repro.items()), "재현 실패 — 데이터·설정 확인"

    # ---------- 2. 전체 연도 학습 ----------
    print(f"\n2. 전체 연도 학습: {len(d):,}행 (관측 2020~2024)")
    models = fit(d, "2020~2024")
    OUT.mkdir(parents=True, exist_ok=True)
    for s, m in zip(SEEDS, models):
        m.save_model(OUT / f"xgb_s{s}.json")
    dm_all = xgb.DMatrix(frame(va), enable_categorical=True)
    p_reload = np.mean([xgb.Booster(model_file=str(OUT / f"xgb_s{s}.json")).predict(dm_all) for s in SEEDS], axis=0)
    print(f"  저장 후 다시 불러온 예측 차이 최대 {float(np.abs(p_reload - closure_prob(models, va)).max()):.2e}")

    rows = d.groupby(["도시", "연도"]).size().unstack(0).to_dict()
    (OUT / "train_info.json").write_text(json.dumps({
        "model_version": "T_bc3h_all",
        "model_files": [f"xgb_s{s}.json" for s in SEEDS],
        "data": "data/interim/all_years/bc3h_all_years.parquet (상철 2026-11-26)",
        "train": {"years": "관측 2020~2024 → 라벨 2021~2025", "rows": len(d), "rows_by_city_year": rows,
                  "params": PARAMS, "seeds": SEEDS, "label": "1 = 폐업", "features": "T_bc3h_seoul과 같은 61개"},
        "reproduction_check": {"train": "관측 2020~2022", "val_2023": repro, "max_pred_diff_vs_given": round(diff, 6)},
        "performance": "이 모델은 시험 데이터가 남지 않는다. 성능은 같은 설정의 관측 2020~2022 모델 test: 부산 0.6385, 서울 0.6620",
        "caution": "마지막 해(2024→2025) 라벨은 인허가 폐업신고 일치율 92%로 가장 덜 정확함",
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  저장 → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
