"""서비스 모델(T_tuned_all) 입력을 만들 때 필요한 기준 분포를 만든다 -> model_ref.json (1분 안팎).

  ind_ref        업종별 인허가_시설면적·인허가_영업연수·반경300m_동종업종수의 정렬된 값 (파생 백분위 3개의 기준).
                 학습 때 make_t_tuned.add_features는 스플릿 안 같은 업종 전체 점포에서 rank(pct=True)를 했다.
                 서비스 기준 시점(2025-12)과 가장 가까운 test 스플릿(관측 2024-12)을 쓴다.
  area_median    업종별 인허가_시설면적 중앙값 (면적을 입력하지 않았을 때 대신 넣는다). train 스플릿 인허가 연결 점포.
                 면적이 절반 넘게 비어 있는 업종은 null (비워 둔다)
  tenure_median  업종별 인허가_영업연수 중앙값 (영업연수를 모를 때 0이 아니라 이 값을 쓴다)

입력: 38업종 학습 parquet (기본 C:/busanAi-ext/data/processed, BUSANAI_TRAIN_DIR로 바꾼다)
실행: python build_model_ref.py
"""
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

import predictor as p

TRAIN_DIR = Path(os.getenv("BUSANAI_TRAIN_DIR", "C:/busanAi-ext/data/processed"))


def add_features(x, spec):
    """make_t_tuned.add_features와 같다: 추세 2개는 스플릿 안 백분위, 파생 4개 (같은 업종 안 백분위 포함)."""
    x = x.copy()
    for c in spec["percentile_by_year"]:
        x[c] = x[c].rank(pct=True)
    x["동종업종비중"] = x["반경300m_동종업종수"] / x["반경300m_전체점포수"].replace(0, np.nan)
    by = x.groupby("업종", observed=True)
    for derived, src in p.RANK_SRC.items():
        x[derived] = by[src].rank(pct=True)
    return x


def model_frame(split, spec):
    """학습 parquet 한 스플릿 -> 모델 입력 (인허가 연결 점포만). 학습 때와 같은 순서로 변환한다."""
    d = add_features(pd.read_parquet(TRAIN_DIR / f"{split}.parquet"), spec)
    d = d[d["인허가_매칭"] == 1].reset_index(drop=True)
    cats = spec["categories_models_all_years" if p.MODEL_SET == "models_all_years" else "categories_models"]
    for c in spec["categorical"]:
        d[c] = pd.Categorical(d[c].astype(str), categories=cats[c])
    return d


def main():
    spec = json.loads((p.VERSIONS_DIR / p.VERSION / "features.json").read_text(encoding="utf-8"))
    test = pd.read_parquet(TRAIN_DIR / "test.parquet")
    train = pd.read_parquet(TRAIN_DIR / "train.parquet")
    train = train[train["인허가_매칭"] == 1]
    ind_ref, area_median, tenure_median = {}, {}, {}
    for ind in p.INDUSTRIES:
        t = test[test["업종"].astype(str) == ind]
        ind_ref[ind] = {src: sorted(float(v) for v in t[src].dropna()) for src in p.RANK_SRC.values()}
        tr = train[train["업종"].astype(str) == ind]
        # 학습 데이터에서 면적이 절반 넘게 비어 있는 업종(편의점 95%)은 기본값도 비워 둔다. 중앙값을 넣으면 학습과 다른 입력이 된다
        area_median[ind] = float(tr["인허가_시설면적"].median()) if tr["인허가_시설면적"].notna().mean() >= 0.5 else None
        tenure_median[ind] = float(tr["인허가_영업연수"].median())
    p.MODEL_REF_PATH.write_text(json.dumps({"ind_ref": ind_ref, "area_median": area_median, "tenure_median": tenure_median},
                                           ensure_ascii=False), encoding="utf-8")
    print({k: {s: len(v) for s, v in cols.items()} for k, cols in ind_ref.items()})
    print("면적 중앙값", area_median, "영업연수 중앙값", tenure_median)


if __name__ == "__main__":
    main()
