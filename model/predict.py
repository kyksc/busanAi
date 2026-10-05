"""v3 생존 모델 예측: 업종 내 백분위 점수 + SHAP 요인 상위 3개 (사람이 읽는 문장 포함).

백엔드 사용 예:
    from model.predict import predict
    r = predict({'업종': '카페', '구': '부산진구', '반경300m_동종업종수': 12, ..., '업종점포증감률': 0.03})
    r['score']                              # 0~100
    [f['text'] for f in r['positive']]      # ['반경 300m 안 가게 1,204곳 (상위 8%)', ...]

- 입력 피처 순서·범주·기본값은 같은 폴더의 features.json, 점수 기준은 score_ref.json을 따른다 (notebooks/10_save_v3.ipynb)
- 추세 피처(`동점포증감률`·`업종점포증감률`)는 원래 값(비율, 예: 0.03 = +3%)으로 넣는다. 여기서 백분위로 바꾼다
- `인허가_영업연수`는 새로 여는 가게라 항상 0. `인허가_시설면적`은 없으면 업종 중앙값
- 요인에서 빼는 것: `인허가_영업연수`·`업종`, 입력하지 않았거나 값이 없는 피처 (면적 기본값, 역이용객수 결측 등)
- 수치 피처 값이 없으면 None으로 넣는다 (XGBoost가 결측으로 처리)
- SHAP은 XGBoost 내장 TreeSHAP(`pred_contribs`). 값은 로그 오즈 단위, 양수 = 생존 쪽, 음수 = 폐업 쪽
- 문장의 "상위 x%"는 2024-12 기준 부산 같은 업종 점포들 사이에서 그 값의 위치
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

# 피처 → 문장. fmt(값, 업종) → 본문, rank = "상위/하위 x%"를 붙일지, near = 작을수록 좋은 쪽으로 읽는 값(거리)
FEATURE_TEXT = {
    '구': {'label': '지역', 'fmt': lambda v, ind: f'{v} 지역', 'rank': False},
    '반경300m_동종업종수': {'label': '주변 같은 업종 수', 'fmt': lambda v, ind: f'반경 300m 안 {ind} {v:,.0f}곳', 'rank': True},
    '반경300m_전체점포수': {'label': '주변 가게 수', 'fmt': lambda v, ind: f'반경 300m 안 가게 {v:,.0f}곳', 'rank': True},
    '반경300m_밀도': {'label': '주변 같은 업종 비율', 'fmt': lambda v, ind: f'반경 300m 안 가게 중 {ind} 비율 {v:.1%}', 'rank': True},
    '최근접역거리': {'label': '역 거리', 'fmt': lambda v, ind: f'가장 가까운 역까지 {v:,.0f}m', 'rank': True, 'near': True},
    '역이용객수': {'label': '가까운 역 이용객 수', 'fmt': lambda v, ind: f'가까운 역 이용객 연 {v / 1e4:,.0f}만 명', 'rank': True},
    '대로변여부': {'label': '대로변 여부', 'fmt': lambda v, ind: '대로변 위치' if v == 1 else '대로변이 아님', 'rank': False},
    '동총인구': {'label': '동 인구', 'fmt': lambda v, ind: f'동 인구 {v:,.0f}명', 'rank': True},
    '20대비율': {'label': '동 20대 비율', 'fmt': lambda v, ind: f'동 20대 비율 {v:.1%}', 'rank': True},
    '30-40대비율': {'label': '동 30~40대 비율', 'fmt': lambda v, ind: f'동 30~40대 비율 {v:.1%}', 'rank': True},
    '동점포증감률': {'label': '동네 가게 수 변화', 'fmt': lambda v, ind: f'동네 가게 수 1년 새 {v:+.1%}', 'rank': True},
    '업종점포증감률': {'label': '동네 같은 업종 수 변화', 'fmt': lambda v, ind: f'동네 {ind} 수 1년 새 {v:+.1%}', 'rank': True},
    '프랜차이즈여부': {'label': '프랜차이즈 여부', 'fmt': lambda v, ind: '프랜차이즈 가게' if v == 1 else '개인 가게', 'rank': False},
    AREA: {'label': '가게 면적', 'fmt': lambda v, ind: f'가게 면적 {v:,.0f}㎡', 'rank': False},
}


@lru_cache(maxsize=1)
def _load():
    spec = json.loads((MODEL_DIR / 'features.json').read_text(encoding='utf-8'))
    ref = json.loads((MODEL_DIR / 'score_ref.json').read_text(encoding='utf-8'))
    booster = xgb.Booster()
    booster.load_model(MODEL_DIR / spec['model_file'])
    return spec, ref, booster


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
    return X


def _text(feature, value, industry, value_ref):
    t = FEATURE_TEXT[feature]
    body = t['fmt'](value, industry)
    if not t['rank']:
        return body
    pct = float(np.interp(value, value_ref[feature], GRID))  # 같은 업종 점포 중 이 값보다 작은 비율
    hi, lo = ('먼 쪽 상위', '가까운 쪽 상위') if t.get('near') else ('상위', '하위')
    return f'{body} ({hi} {max(1, round(100 - pct))}%)' if pct >= 50 else f'{body} ({lo} {max(1, round(pct))}%)'


def predict(store, k=3):
    """가게 하나의 점수(0~100)와 생존 쪽·폐업 쪽 요인 상위 k개를 돌려준다.

    반환:
        {'score': 업종 내 백분위 (0~100, 높을수록 1년 생존 가능성이 높음),
         'p_survive_raw': 모델 원래 확률 (scale_pos_weight 때문에 실제 비율과 다름, 표시용 아님),
         'positive': [{'feature', 'value', 'shap', 'text'}, ...],  # 생존 쪽
         'negative': [...]}                                          # 폐업 쪽
        value는 사용자가 넣은 원래 값 (추세 피처도 백분위가 아닌 원래 값), text는 화면에 보여줄 문장
    """
    spec, ref, booster = _load()
    industry = store['업종']
    X = _to_frame(store, spec)
    dm = xgb.DMatrix(X, enable_categorical=True)

    p = float(booster.predict(dm)[0])
    score = float(np.interp(p, ref['by_industry'][industry], GRID))

    contrib = booster.predict(dm, pred_contribs=True)[0][:-1]  # 마지막 열은 기준값(bias)
    # 요인에서 빼는 것: 영업연수·업종(features.json shap_exclude), 사용자가 넣지 않은 값(면적 기본값·결측)은 이유가 될 수 없다
    hide = set(spec['shap_exclude']) | {f for f in spec['features'] if store.get(f) is None or pd.isna(store.get(f))}
    s = pd.Series(contrib, index=spec['features']).drop(sorted(hide))

    def plain(v):  # numpy 값 → 파이썬 기본형 (JSON 변환용)
        return v.item() if isinstance(v, np.generic) else v

    def fmt(ser):
        return [{'feature': f, 'value': plain(store[f]), 'shap': round(float(v), 3),
                 'text': _text(f, plain(store[f]), industry, ref['value_by_industry'][industry])}
                for f, v in ser.items()]

    return {
        'score': round(score, 1),
        'p_survive_raw': round(p, 4),
        'positive': fmt(s[s > 0].sort_values(ascending=False).head(k)),
        'negative': fmt(s[s < 0].sort_values().head(k)),
    }
