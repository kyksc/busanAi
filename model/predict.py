"""v3 생존 모델 예측: 업종 내 백분위 점수 + SHAP 요인 상위 3개.

백엔드 사용 예:
    from model.predict import predict
    predict({'업종': '카페', '구': '부산진구', '반경300m_동종업종수': 12, ..., '업종점포증감률': 0.03})

- 입력 피처 순서·범주·기본값은 같은 폴더의 features.json, 점수 기준은 score_ref.json을 따른다 (notebooks/10_save_v3.ipynb)
- 추세 피처(`동점포증감률`·`업종점포증감률`)는 원래 값(비율, 예: 0.03 = +3%)으로 넣는다. 여기서 백분위로 바꾼다
- `인허가_영업연수`는 새로 여는 가게라 항상 0. `인허가_시설면적`은 없으면 업종 중앙값
- 수치 피처 값이 없으면 None으로 넣는다 (XGBoost가 결측으로 처리)
- SHAP은 XGBoost 내장 TreeSHAP(`pred_contribs`). 값은 로그 오즈 단위, 양수 = 생존 쪽, 음수 = 폐업 쪽
"""
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

MODEL_DIR = Path(__file__).resolve().parent
GRID = np.linspace(0, 100, 101)
AGE = '인허가_영업연수'
AREA = '인허가_시설면적'


@lru_cache(maxsize=1)
def _load():
    spec = json.loads((MODEL_DIR / 'features.json').read_text(encoding='utf-8'))
    score_ref = json.loads((MODEL_DIR / 'score_ref.json').read_text(encoding='utf-8'))['by_industry']
    booster = xgb.Booster()
    booster.load_model(MODEL_DIR / spec['model_file'])
    return spec, score_ref, booster


def _to_frame(store, spec):
    row = dict(store)
    row[AGE] = spec['service_defaults'][AGE]
    row.setdefault(AREA, None)

    missing = [f for f in spec['features'] if f not in row]
    if missing:
        raise KeyError(f'입력에 없는 피처: {missing}')
    for c in spec['categorical']:
        if row[c] not in spec['categories'][c]:
            raise ValueError(f'{c} 값 {row[c]!r}은 학습에 없던 값이다. 가능한 값: {spec["categories"][c]}')

    if row[AREA] is None:
        row[AREA] = spec['service_defaults']['인허가_시설면적_업종중앙값'][row['업종']]
    for c in spec['percentile_features']:  # 원래 값 → 최근 스냅샷 안 백분위 (0~1). 처음 보는 값은 이웃 사이 보간
        if row[c] is not None:
            ref = spec['percentile_ref']['by_feature'][c]
            row[c] = float(np.interp(row[c], ref['values'], ref['pct']))

    X = pd.DataFrame([{f: row[f] for f in spec['features']}])
    for c in spec['features']:
        if c in spec['categorical']:
            X[c] = pd.Categorical(X[c], categories=spec['categories'][c])
        else:
            X[c] = pd.to_numeric(X[c], errors='raise').astype(float)
    return X, row


def predict(store, k=3):
    """가게 하나의 점수(0~100)와 생존 쪽·폐업 쪽 요인 상위 k개를 돌려준다.

    반환:
        {'score': 업종 내 백분위 (0~100, 높을수록 1년 생존 가능성이 높음),
         'p_survive_raw': 모델 원래 확률 (scale_pos_weight 때문에 실제 비율과 다름, 표시용 아님),
         'positive': [{'feature', 'value', 'shap'}, ...],  # 생존 쪽
         'negative': [...]}                                  # 폐업 쪽
        value는 사용자가 넣은 원래 값 (추세 피처도 백분위가 아닌 원래 값)
    """
    spec, score_ref, booster = _load()
    X, _ = _to_frame(store, spec)
    dm = xgb.DMatrix(X, enable_categorical=True)

    p = float(booster.predict(dm)[0])
    score = float(np.interp(p, score_ref[store['업종']], GRID))

    contrib = booster.predict(dm, pred_contribs=True)[0][:-1]  # 마지막 열은 기준값(bias)
    s = pd.Series(contrib, index=spec['features']).drop(spec['shap_exclude'])
    shown = dict(store)
    shown[AREA] = X.at[0, AREA] if store.get(AREA) is None else store[AREA]

    def plain(v):  # numpy 값 → 파이썬 기본형 (JSON 변환용)
        return v.item() if isinstance(v, np.generic) else v

    def fmt(ser):
        return [{'feature': f, 'value': plain(shown.get(f)), 'shap': round(float(v), 3)} for f, v in ser.items()]

    return {
        'score': round(score, 1),
        'p_survive_raw': round(p, 4),
        'positive': fmt(s[s > 0].sort_values(ascending=False).head(k)),
        'negative': fmt(s[s < 0].sort_values().head(k)),
    }
