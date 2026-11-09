"""생존 모델 예측: 업종 내 백분위 점수 + SHAP 요인 상위 3개 (사람이 읽는 문장 포함).

백엔드 사용 예:
    from model.predict import predict
    r = predict({'업종': '카페', '구': '부산진구', '반경300m_동종업종수': 12, ..., '업종점포증감률': 0.03})
    r['score']                              # 0~100
    [f['text'] for f in r['positive']]      # ['반경 300m 안 가게 1,204곳 (상위 8%)', ...]

- 모델 폴더(기본 `model/`)의 features.json·score_ref.json·모델 파일을 읽어 동작한다. 폴더만 바꾸면 v3(`model/`)·T_tuned(`model/t_tuned/`)
  모두 같은 코드로 예측한다: `predict(store, model_dir=MODEL_DIR / 't_tuned')`
  - 모델 파일: `model_files`(여러 시드, 예측 평균) 또는 `model_file`(하나)
  - 출력 방향: features.json `train.label`이 '1 = 폐업'이면 폐업 확률로 보고 생존 = 1 − 평균, SHAP 부호도 뒤집는다
- 입력은 원래 값으로 넣는다. 여기서 바꾸는 것:
  - 추세 피처(`percentile_features`, 예: 0.03 = +3%) → 최근 스냅샷 안 백분위
  - 파생 피처(`derived`가 있을 때): `동종업종비중`, 업종 내 백분위 3개 → 직접 계산 (입력에 넣지 않는다)
- `인허가_영업연수`는 새로 여는 가게라 항상 0. `인허가_시설면적`은 없으면 업종 중앙값
- 브랜드 피처(`브랜드_*`)는 선택 입력. 넣지 않으면 `브랜드_매칭` = 0, 나머지는 결측 (학습 때 브랜드가 연결되지 않은 점포와 같다)
- 요인에서 빼는 것: features.json `shap_exclude`, 입력하지 않았거나 값이 없는 피처(면적 기본값·브랜드 미입력·역이용객수 결측 등),
  문장이 없는 피처(`업종경기_*`: 전국 업종 지수라 같은 업종이면 어느 동이든 같은 값)
- 파생 피처의 SHAP은 원래 피처에 더해 한 요인으로 보여 준다 (예: `동종업종수_업종내백분위` → `반경300m_동종업종수`)
- 수치 피처 값이 없으면 None으로 넣는다 (XGBoost가 결측으로 처리)
- SHAP은 XGBoost 내장 TreeSHAP(`pred_contribs`). 값은 로그 오즈 단위, 양수 = 생존 쪽, 음수 = 폐업 쪽. 모델이 여럿이면 모델별 SHAP 평균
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
BRAND_MATCH = '브랜드_매칭'

# 파생 피처 → 원래 피처. 업종 내 백분위는 계산에 쓰고, 요인 표시는 원래 피처로 합친다
RANK_SRC = {'시설면적_업종내백분위': AREA, '영업연수_업종내백분위': AGE, '동종업종수_업종내백분위': '반경300m_동종업종수'}
SHARE = '동종업종비중'  # 반경300m_동종업종수 / 반경300m_전체점포수 = 반경300m_밀도와 같은 값
SHAP_MERGE = {**RANK_SRC, SHARE: '반경300m_밀도'}

# 피처 → 문장. fmt(값, 업종) → 본문, rank = "상위/하위 x%"를 붙일지, near = 작을수록 좋은 쪽으로 읽는 값(거리)
# 단위가 확실하지 않은 동 단위 매출·이동 조합은 숫자 없이 순위만 보여 준다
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
    '이동_대_인구비': {'label': '동 인구 대비 유동', 'fmt': lambda v, ind: '동 인구 대비 오가는 사람', 'rank': True},
    '동업종_점포당일매출': {'label': '동네 업종 가게당 매출', 'fmt': lambda v, ind: '동네 같은 업종군 가게당 하루 카드매출', 'rank': True},
    '업종관련_점포당이동량': {'label': '동네 업종 가게당 유동', 'fmt': lambda v, ind: '동네 같은 업종군 가게당 오가는 사람', 'rank': True},
    '동업종_매출_대_인구': {'label': '동 인구 대비 업종 매출', 'fmt': lambda v, ind: '동 인구 대비 같은 업종군 카드매출', 'rank': True},
    BRAND_MATCH: {'label': '브랜드 통계', 'fmt': lambda v, ind: '공정위 통계가 있는 브랜드' if v == 1 else '공정위 통계가 없는 브랜드', 'rank': False},
    '브랜드_가맹점수': {'label': '브랜드 가맹점 수', 'fmt': lambda v, ind: f'브랜드 가맹점 전국 {v:,.0f}곳', 'rank': True},
    '브랜드_폐점률': {'label': '브랜드 폐점률', 'fmt': lambda v, ind: f'브랜드 폐점률 {v:.1%}', 'rank': True},
    '브랜드_신규개점률': {'label': '브랜드 신규 개점률', 'fmt': lambda v, ind: f'브랜드 신규 개점률 {v:.1%}', 'rank': True},
    '브랜드_명의변경률': {'label': '브랜드 명의변경률', 'fmt': lambda v, ind: f'브랜드 명의변경률 {v:.1%}', 'rank': True},
    '브랜드_평균매출': {'label': '브랜드 평균 매출', 'fmt': lambda v, ind: f'브랜드 가맹점 평균 매출 연 {v / 1e5:,.1f}억 원', 'rank': True},  # 천원
    '브랜드_면적당매출': {'label': '브랜드 면적당 매출', 'fmt': lambda v, ind: f'브랜드 3.3㎡당 매출 연 {v / 10:,.0f}만 원', 'rank': True},  # 천원
    '브랜드_창업비용': {'label': '브랜드 창업비용', 'fmt': lambda v, ind: f'브랜드 창업비용 {v / 10:,.0f}만 원', 'rank': True},  # 천원
    '브랜드_부산점포수': {'label': '브랜드 부산 가맹점 수', 'fmt': lambda v, ind: f'브랜드 부산 가맹점 {v:,.0f}곳', 'rank': True},
    '브랜드_부산비중': {'label': '브랜드 부산 비중', 'fmt': lambda v, ind: f'브랜드 가맹점 중 부산 비중 {v:.1%}', 'rank': True},
    '브랜드_직영비율': {'label': '브랜드 직영 비율', 'fmt': lambda v, ind: f'브랜드 직영점 비율 {v:.1%}', 'rank': True},
    # T_bc3h: 건물(건축물대장 표제부)·병원. 문장 없는 비용대비수요 4개는 면적·브랜드 입력으로 계산되는 값이라 요인에서 뺀다
    '건물_연면적_log': {'label': '건물 연면적', 'fmt': lambda v, ind: f'건물 연면적 {np.expm1(v):,.0f}㎡', 'rank': True},
    '건물_대지면적_log': {'label': '건물 대지면적', 'fmt': lambda v, ind: f'건물 대지면적 {np.expm1(v):,.0f}㎡', 'rank': True},
    '건물_용적률': {'label': '건물 용적률', 'fmt': lambda v, ind: f'건물 용적률 {v:,.0f}%', 'rank': True},
    '건물_지상층수': {'label': '건물 지상 층수', 'fmt': lambda v, ind: f'건물 지상 {v:.0f}층', 'rank': True},
    '건물_지하층수': {'label': '건물 지하 층수', 'fmt': lambda v, ind: f'건물 지하 {v:.0f}층', 'rank': True},
    '건물_승강기수': {'label': '건물 승강기 수', 'fmt': lambda v, ind: f'건물 승강기 {v:.0f}대', 'rank': True},
    '건물_주차대수': {'label': '건물 주차 대수', 'fmt': lambda v, ind: f'건물 주차 {v:,.0f}대', 'rank': True},
    '건물_세대수': {'label': '건물 세대·가구·호 수', 'fmt': lambda v, ind: f'건물 세대·가구·호 {v:,.0f}개', 'rank': True},
    '건물_근생': {'label': '근린생활시설 건물', 'fmt': lambda v, ind: '근린생활시설 건물' if v >= 0.5 else '근린생활시설이 아닌 건물', 'rank': False},
    '건물_주거용': {'label': '주거용 건물', 'fmt': lambda v, ind: '주거용 건물' if v >= 0.5 else '주거용이 아닌 건물', 'rank': False},
    '건물_판매업무': {'label': '판매·업무시설 건물', 'fmt': lambda v, ind: '판매·업무시설 건물' if v >= 0.5 else '판매·업무시설이 아닌 건물', 'rank': False},
    '건물_숙박위락': {'label': '숙박·위락시설 건물', 'fmt': lambda v, ind: '숙박·위락시설 건물' if v >= 0.5 else '숙박·위락시설이 아닌 건물', 'rank': False},
    '건물_비철근': {'label': '건물 구조', 'fmt': lambda v, ind: '철근콘크리트 외 구조 건물' if v >= 0.5 else '철근콘크리트 구조 건물', 'rank': False},
    '건물_필지내동수': {'label': '같은 필지 건물 수', 'fmt': lambda v, ind: f'같은 필지 건물 {v:.0f}동', 'rank': True},
    '건물_연식': {'label': '건물 연식', 'fmt': lambda v, ind: f'건물 사용승인 후 {v:.0f}년', 'rank': True},
    '최근접_종합병원거리': {'label': '종합병원 거리', 'fmt': lambda v, ind: f'가장 가까운 종합병원까지 {v:,.0f}m', 'rank': True, 'near': True},
    '반경1km_병원병상수': {'label': '주변 병원 병상 수', 'fmt': lambda v, ind: f'반경 1km 안 병원 병상 {v:,.0f}개', 'rank': True},
    '반경300m_의원수': {'label': '주변 의원 수', 'fmt': lambda v, ind: f'반경 300m 안 의원 {v:,.0f}곳', 'rank': True},
}


@lru_cache(maxsize=None)
def _load(model_dir=MODEL_DIR):
    """(spec, ref, boosters) — boosters는 모델 파일 순서대로 담은 목록"""
    model_dir = Path(model_dir)
    spec = json.loads((model_dir / 'features.json').read_text(encoding='utf-8'))
    ref = json.loads((model_dir / 'score_ref.json').read_text(encoding='utf-8'))
    boosters = []
    for name in spec.get('model_files') or [spec['model_file']]:
        b = xgb.Booster()
        b.load_model(model_dir / name)
        boosters.append(b)
    return spec, ref, boosters


def predicts_closure(spec):
    """모델 출력이 폐업 확률이면 True (T_tuned 계열), 생존 확률이면 False (v3)"""
    return str(spec.get('train', {}).get('label', '')).startswith('1 = 폐업')


def _interp(value, table):
    return float(np.interp(value, table['values'], table['pct']))


def _to_frame(store, spec):
    row = dict(store)
    row[AGE] = spec['service_defaults'][AGE]
    row.setdefault(AREA, None)
    if spec.get('brand_features'):
        row.setdefault(BRAND_MATCH, 0)
        for f in spec['brand_features']:
            row.setdefault(f, None)
    derived = spec.get('derived', {})
    inputs = [f for f in spec['features'] if f != SHARE and f not in derived.get('rank_features', {})]

    missing = [f for f in inputs if f not in row]
    if missing:
        raise KeyError(f'입력에 없는 피처: {missing}')
    for c in spec['categorical']:
        if row[c] not in spec['categories'][c]:
            raise ValueError(f'{c} 값 {row[c]!r}은 학습에 없던 값이다. 가능한 값: {spec["categories"][c]}')

    if row[AREA] is None:
        row[AREA] = spec['service_defaults']['인허가_시설면적_업종중앙값'][row['업종']]
    if SHARE in spec['features']:  # 학습 때처럼 원래 값으로 계산 (백분위 변환 전)
        total = row['반경300m_전체점포수']
        row[SHARE] = row['반경300m_동종업종수'] / total if total else None
    for d in derived.get('rank_features', {}):  # 원래 값 → 2024-12 같은 업종 안 순위 (0~1)
        v = row[RANK_SRC[d]]
        row[d] = None if v is None else _interp(v, derived['rank_ref']['by_feature'][d][row['업종']])
    for c in spec['percentile_features']:  # 원래 값 → 최근 스냅샷 안 백분위 (0~1). 처음 보는 값은 이웃 사이 보간
        if row[c] is not None:
            row[c] = _interp(row[c], spec['percentile_ref']['by_feature'][c])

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


def survival_and_contribs(X, spec, boosters):
    """여러 행의 (생존 확률, 생존 쪽 SHAP DataFrame). 파생 피처의 SHAP은 원래 피처 열에 더한다"""
    dm = xgb.DMatrix(X, enable_categorical=True)
    p = np.mean([b.predict(dm) for b in boosters], axis=0)
    contrib = np.mean([b.predict(dm, pred_contribs=True)[:, :-1] for b in boosters], axis=0)  # 마지막 열은 기준값(bias)
    if predicts_closure(spec):
        p, contrib = 1 - p, -contrib
    c = pd.DataFrame(contrib, columns=spec['features'], index=X.index)
    for d, src in SHAP_MERGE.items():
        if d in c.columns:
            if src in c.columns:
                c[src] += c[d]
            c = c.drop(columns=d)
    return p, c


def hidden_features(spec, given):
    """요인에서 뺄 피처: shap_exclude(파생은 원래 피처로), 입력하지 않았거나 값이 없는 피처, 문장이 없는 피처"""
    hide = {SHAP_MERGE.get(f, f) for f in spec['shap_exclude']}
    hide |= {f for f in spec['features'] if given.get(f) is None or pd.isna(given.get(f))}
    hide |= {f for f in spec['features'] if f not in FEATURE_TEXT}
    return hide


def plain(v):  # numpy 값 → 파이썬 기본형 (JSON 변환용)
    return v.item() if isinstance(v, np.generic) else v


def predict(store, k=3, model_dir=MODEL_DIR):
    """가게 하나의 점수(0~100)와 생존 쪽·폐업 쪽 요인 상위 k개를 돌려준다.

    반환:
        {'score': 업종 내 백분위 (0~100, 높을수록 1년 생존 가능성이 높음),
         'p_survive_raw': 모델 생존 확률 (v3는 scale_pos_weight 때문에 실제 비율과 다름, 표시용 아님),
         'positive': [{'feature', 'value', 'shap', 'text'}, ...],  # 생존 쪽
         'negative': [...]}                                          # 폐업 쪽
        value는 사용자가 넣은 원래 값 (추세 피처도 백분위가 아닌 원래 값), text는 화면에 보여줄 문장
    """
    spec, ref, boosters = _load(Path(model_dir))
    industry = store['업종']
    X = _to_frame(store, spec)
    p, contrib = survival_and_contribs(X, spec, boosters)
    p = float(p[0])
    score = float(np.interp(p, ref['by_industry'][industry], GRID))

    # 사용자가 넣지 않은 값(면적 기본값·브랜드 미입력·결측)은 이유가 될 수 없다
    s = contrib.iloc[0].drop(sorted(hidden_features(spec, store) & set(contrib.columns)))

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
