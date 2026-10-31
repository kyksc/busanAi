"""점포 지정 모드의 점수 기준표: 2024-12 관측의 인허가 연결 점포(학습 때와 같은 변환)를 서비스 모델로 예측한 폐업 확률 분포.
업종별 정렬 리스트 -> store_ref.json. 서비스 모델(models_all_years)이 이 점포들을 학습에 썼으므로 분포가 약간 좁게 나온다 (참고용 기준)."""
import json

import numpy as np
import pandas as pd

import predictor as p


def main():
    s = p._state()
    spec, cv = s["spec"], s["cv"]
    d = pd.read_parquet(cv.OUT_DIR / p.VERSION / "test.parquet")
    for c in spec["percentile_by_year"]:
        d[c] = d[c].rank(pct=True)
    d = d[d["인허가_매칭"] == 1].reset_index(drop=True)
    _, _, train, val, test = cv.prepare(p.VERSION)
    for c in spec["categorical"]:
        d[c] = pd.Categorical(d[c].astype(str), categories=test[c].cat.categories)
    risk = cv.predict(s["models"], d, spec["features"])
    ref = {ind: sorted(float(r) for r in risk[(d["업종"].astype(str) == ind).values]) for ind in p.INDUSTRIES}
    p.STORE_REF_PATH.write_text(json.dumps(ref), encoding="utf-8")
    print({k: len(v) for k, v in ref.items()})


if __name__ == "__main__":
    main()
