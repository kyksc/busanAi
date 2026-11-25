"""저장된 T_bc3h_seoul 모델(부산+서울 61피처)을 시험 구간(관측 2024-12 -> 생존 2025-12)으로 한 번 평가한다.

규칙: 시험 구간은 최종 후보에서 한 번만 본다 (experiments.md 맨 위). 이 결과로 모델·피처를 다시 고르지 않는다.
모델은 data/processed/versions/T_bc3h_seoul/models/xgb_s*.json 을 그대로 불러온다 (학습 관측 2020~2022, 다시 학습하지 않음)
입력: data/interim/bc3h{,_seoul}_{val,test}.parquet (city_bc3h_cache.py)
실행: .venv/Scripts/python.exe scripts/eval_bc3h_seoul_test.py
"""
import json

import pandas as pd
import xgboost as xgb

import feature_combo_experiment as fc
import make_t_tuned as m
from seoul_bc3h_experiment import metrics

VER = m.ROOT / "data" / "processed" / "versions" / "T_bc3h_seoul"


def main():
    spec = json.loads((VER / "features.json").read_text(encoding="utf-8"))
    feats, cats = spec["features"], spec["categories"]
    models = []
    for f in spec["model_files"]:
        clf = xgb.XGBClassifier()
        clf.load_model(VER / "models" / f)
        models.append(clf)
    print("| 평가 | 점포 | 폐업률 | AUC [95% CI] | 업종 내 가중평균 | PR-AUC | F1(폐업) |\n|---|---:|---:|---|---:|---:|---:|")
    for city, suf in (("부산", ""), ("서울", "_seoul")):
        for split in ("val", "test"):
            d = pd.read_parquet(fc.CACHE / f"bc3h{suf}_{split}.parquet")
            p = m.predict(models, d, feats, cats)
            print(f"| {city} {split} | {len(d):,} | {1 - d['survived'].mean():.1%} | {metrics(d, p)} |", flush=True)


if __name__ == "__main__":
    main()
