"""T_bc3h_seoul(부산+서울 합쳐 학습한 61피처 모델) 서빙 파일 만들기.

모델은 상철 `T_bc3h_seoul_20261115.zip` 그대로 쓰고, 여기서는 도시별 기준표와 동 점수표만 만든다.

- 입력: data/processed/versions/T_bc3h (부산), data/processed/versions/T_bc3h_seoul (서울, 모델 3개 포함)
- 출력: model/t_bc3h_seoul/
    xgb_s0~2.json              모델 (두 도시 공용)
    busan/, seoul/             도시별 폴더. predict(store, model_dir=...)에 그대로 넣으면 된다
        features.json          17_save_model과 같은 형식 (백분위 기준표·서비스 기본값은 그 도시 2024-12 스냅샷)
        score_ref.json         점수 기준 = 그 도시 val 2023 점포 예측 분포
        area_scores.json       11_area_scores와 같은 방식의 동 점수표 + city 열, 구는 도시 이름을 뗀 값
        dongs.json             구별 행정동 목록
- 백분위는 도시별로 계산한다 (상철: 전체 행에 add_features 먼저 → 그다음 매칭·건물 필터).
  이렇게 해야 상철 기록(val 부산 0.6798·서울 0.6838, test 부산 0.6385·서울 0.6620)과 같게 나온다

실행: .venv/bin/python scripts/make_bc3h_seoul_serving.py
"""
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from model.predict import (AGE, AREA, BRAND_MATCH, GRID, RANK_SRC, SHARE, _interp, _load, _text,  # noqa: E402
                           hidden_features, plain, survival_and_contribs)

VERSIONS = ROOT / 'data' / 'processed' / 'versions'
SEOUL_DIR = VERSIONS / 'T_bc3h_seoul'
CITY_FILES = {'부산': (VERSIONS / 'T_bc3h', ''), '서울': (SEOUL_DIR, 'seoul_')}
CITY_DIR = {'부산': 'busan', '서울': 'seoul'}  # 출력 폴더 이름 (영어)
OUT = ROOT / 'model' / 't_bc3h_seoul'
LABEL = 'survived'
MIN_SITES = 5

BUSAN_SPEC = json.loads((ROOT / 'model' / 'features.json').read_text(encoding='utf-8'))  # 서빙 중인 T_bc3h
TEAM = json.loads((SEOUL_DIR / 'features.json').read_text(encoding='utf-8'))
assert TEAM['features'] == BUSAN_SPEC['features'], '피처 목록이 T_bc3h와 다름'
FEATURES, CAT_FEATURES = TEAM['features'], TEAM['categorical']
PCT_FEATURES = BUSAN_SPEC['percentile_features']
MODEL_FILES = TEAM['model_files']


def add_features(x):
    """학습 때와 같은 변환. 한 도시·한 시점 전체 행에 먼저 적용한 뒤 필터한다"""
    x = x.copy()
    for c in PCT_FEATURES:
        x[c] = x[c].rank(pct=True)
    x[SHARE] = x['반경300m_동종업종수'] / x['반경300m_전체점포수'].replace(0, np.nan)
    by_ind = x.groupby('업종', observed=True)
    for d, s in RANK_SRC.items():
        x[d] = by_ind[s].rank(pct=True)
    return x


def keep(d):
    return (d['인허가_매칭'] == 1) & (d['건물_상태'] == '정상')


def frame(df):
    X = df[FEATURES].copy()
    for c in CAT_FEATURES:
        X[c] = pd.Categorical(X[c].astype(str), categories=TEAM['categories'][c])
    return X


def value_pct_table(series):
    s = series.dropna()
    t = pd.DataFrame({'v': s, 'p': s.rank(pct=True)}).groupby('v')['p'].max().sort_index()
    return {'values': [round(float(v), 6) for v in t.index], 'pct': [round(float(p), 6) for p in t.values]}


def auc(df, boosters, spec):
    """예측만 (SHAP 없이). 반환 = (필터한 행, 폐업 확률, AUC)"""
    import xgboost as xgb
    m = add_features(df)
    m = m[keep(m)]
    dm = xgb.DMatrix(frame(m), enable_categorical=True)
    p_close = np.mean([b.predict(dm) for b in boosters], axis=0)  # 모델 출력 = 폐업 확률
    return m, p_close, roc_auc_score(1 - m[LABEL].to_numpy(), p_close)


def build_reference(city, folder, prefix, boosters):
    """features.json·score_ref.json (17_save_model 5장과 같은 방식, 도시별)"""
    val = pd.read_parquet(folder / f'{prefix}val.parquet')
    snap = pd.read_parquet(folder / f'{prefix}test.parquet')  # 관측 2024-12 (라벨은 기준표에 쓰지 않는다)
    for d in (val, snap):
        d['업종'] = d['업종'].astype(str)

    area_median = {k: (None if pd.isna(v) else v) for k, v in
                   snap[snap['인허가_매칭'] == 1].groupby('업종')['인허가_시설면적'].median().round(1).items()}
    spec = {
        'model_version': 'T_bc3h_seoul',
        'city': city,
        'model_files': [f'../{f}' for f in MODEL_FILES],
        'data_version': 'T_bc3h_seoul',
        'origin': f"상철 T_bc3h_seoul_20261115.zip 모델(부산+서울 합쳐 학습). 기준표는 {city} 데이터로 "
                  'scripts/make_bc3h_seoul_serving.py',
        'train': TEAM['train'],
        'val_auc_2023': None,
        'features': FEATURES,
        'categorical': CAT_FEATURES,
        'categories': TEAM['categories'],
        'percentile_features': PCT_FEATURES,
        'percentile_ref': {'source': f'관측 2024-12 {city} 스냅샷 전체 점포, 고유값별 rank(pct=True)',
                           'by_feature': {c: value_pct_table(snap[c]) for c in PCT_FEATURES}},
        'derived': {
            SHARE: BUSAN_SPEC['derived'][SHARE],
            'rank_features': BUSAN_SPEC['derived']['rank_features'],
            'rank_ref': {'source': f'관측 2024-12 {city} 스냅샷 같은 업종 전체 점포, 고유값별 rank(pct=True)',
                         'by_feature': {d: {ind: value_pct_table(g[s]) for ind, g in snap.groupby('업종')}
                                        for d, s in RANK_SRC.items()}},
        },
        'service_defaults': {AGE: 0, '인허가_시설면적_업종중앙값': area_median},
        'shap_exclude': BUSAN_SPEC['shap_exclude'],
        'brand_features': BUSAN_SPEC['brand_features'],
        'notes': TEAM.get('notes', {}),
        'output': BUSAN_SPEC['output'],
    }

    va, p_close, val_auc = auc(val, boosters, spec)
    spec['val_auc_2023'] = round(val_auc, 4)
    ind_va = va['업종'].to_numpy()
    p_surv = 1 - p_close
    num_feats = [f for f in FEATURES if f not in CAT_FEATURES and f != SHARE and f not in RANK_SRC]
    ref = {
        'source': f'val 2023 {city} 매칭·건물 확인 점포, T_bc3h_seoul 모델 3개 평균 예측 생존 확률 (1 - 폐업 확률)',
        'grid': 'np.linspace(0, 100, 101) 분위수',
        'by_industry': {ind: [round(float(v), 6) for v in np.percentile(p_surv[ind_va == ind], GRID)]
                        for ind in sorted(set(ind_va))},
        'value_source': f'관측 2024-12 {city} 스냅샷 같은 업종 전체 점포의 피처 원래 값 분위수 (요인 문장의 상위 x%용)',
        'value_by_industry': {ind: {f: [round(float(v), 6) for v in np.nanpercentile(g[f].astype(float), GRID)]
                                    for f in num_feats if g[f].notna().any()}
                              for ind, g in snap.groupby('업종')},
    }
    return spec, ref, snap


def build_area_scores(city, spec, ref, boosters, raw):
    """11_area_scores와 같은 방식. 구 값은 모델 입력('서울 중구')으로 계산하고 저장할 때 도시 이름을 뗀다"""
    site = raw.copy()
    site['구'] = site['구'].astype(str)
    for c in PCT_FEATURES:
        site[c] = site[c].rank(pct=True)
    site[AGE] = 0
    site[AREA] = site['업종'].map(spec['service_defaults']['인허가_시설면적_업종중앙값']).astype(float)
    site[SHARE] = site['반경300m_동종업종수'] / site['반경300m_전체점포수'].replace(0, np.nan)
    for d in spec['derived']['rank_features']:
        by_ind = spec['derived']['rank_ref']['by_feature'][d]
        site[d] = [_interp(v, by_ind[i]) if pd.notna(v) else np.nan for v, i in zip(site[RANK_SRC[d]], site['업종'])]
    site[BRAND_MATCH] = 0
    site[[f for f in spec['brand_features'] if f != BRAND_MATCH]] = np.nan
    site['면적_대_업종중앙값'] = site[AREA] / raw.groupby('업종')[AREA].transform('median')
    site['점포면적_건물비중'] = site[AREA] / np.expm1(site['건물_연면적_log']).replace(0, np.nan)
    print(f'  건물 미확인 자리 제외: {(site["건물_상태"] != "정상").sum():,}곳 / {len(site):,}곳')
    site = site[site['건물_상태'] == '정상']

    key = ['구', '행정동명', '업종']
    rows, contribs = [], {}
    for fr in (0, 1):
        s = site.assign(프랜차이즈여부=fr)
        s['p'], contribs[fr] = survival_and_contribs(frame(s), spec, boosters)
        g = s.groupby(key)['p'].agg(['median', 'size']).reset_index()
        g = g[g['size'] >= MIN_SITES].copy()
        g['프랜차이즈'] = fr
        rows.append(g)
    table = pd.concat(rows, ignore_index=True)
    table['score'] = table.groupby(['업종', '프랜차이즈'])['median'].rank(pct=True) * 100

    hide_base = {'프랜차이즈여부', AREA} | set(spec['brand_features'])
    groups = site.groupby(key).groups

    def reasons(fr, k3, k=3):
        idx = groups[k3]
        mean_c = contribs[fr].loc[idx].mean()
        vals = {'구': k3[0], '업종': k3[2]} | {f: raw.loc[idx, f].median() for f in mean_c.index
                                              if f not in CAT_FEATURES}
        hide = (hide_base | hidden_features(spec, vals)) & set(mean_c.index)
        sr = mean_c.drop(sorted(hide))
        vref = ref['value_by_industry'][k3[2]]
        fmt = lambda ser: [{'feature': f, 'value': plain(vals[f]), 'shap': round(float(v), 3),
                            'text': _text(f, vals[f], k3[2], vref)} for f, v in ser.items()]
        return fmt(sr[sr > 0].sort_values(ascending=False).head(k)), fmt(sr[sr < 0].sort_values().head(k))

    prefix = f'{city} '
    out = []
    for r in table.itertuples():
        pos, neg = reasons(r.프랜차이즈, (r.구, r.행정동명, r.업종))
        out.append({'city': city, '구': r.구.removeprefix(prefix), '행정동': r.행정동명, '업종': r.업종,
                    '프랜차이즈': bool(r.프랜차이즈), 'score': round(float(r.score), 1), 'sites': int(r.size),
                    'positive_factors': [f['text'] for f in pos], 'negative_factors': [f['text'] for f in neg],
                    'positive': pos, 'negative': neg})
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for f in MODEL_FILES:
        shutil.copy2(SEOUL_DIR / 'models' / f, OUT / f)

    summary = {}
    for city, (folder, prefix) in CITY_FILES.items():
        print(f'[{city}]')
        city_dir = OUT / CITY_DIR[city]
        city_dir.mkdir(exist_ok=True)
        # 기준표를 쓰기 전에 모델만 읽어 둔다 (_load는 features.json이 필요하므로 직접 읽음)
        import xgboost as xgb
        boosters = [xgb.Booster(model_file=str(OUT / f)) for f in MODEL_FILES]
        spec, ref, snap = build_reference(city, folder, prefix, boosters)
        _, _, test_auc = auc(snap, boosters, spec)
        spec['test_auc_2024'] = round(test_auc, 4)
        (city_dir / 'features.json').write_text(json.dumps(spec, ensure_ascii=False, indent=1, allow_nan=False),
                                                encoding='utf-8')
        (city_dir / 'score_ref.json').write_text(json.dumps(ref, ensure_ascii=False, allow_nan=False),
                                                 encoding='utf-8')
        print(f'  val AUC {spec["val_auc_2023"]}, test AUC {spec["test_auc_2024"]}')

        spec, ref, boosters = _load(city_dir)  # 백엔드와 같은 방식으로 다시 읽어서 점수표 계산
        snap['업종'] = snap['업종'].astype(str)
        rows = build_area_scores(city, spec, ref, boosters, snap)
        (city_dir / 'area_scores.json').write_text(json.dumps({
            'model_version': 'T_bc3h_seoul',
            'city': city,
            'how': f'2024-12 {city} 같은 업종 점포 자리별 T_bc3h_seoul 예측(영업연수 0, 면적 업종 중앙값, 브랜드 미입력) → '
                   '(구, 행정동, 업종) 중앙값 → 같은 도시·업종·프랜차이즈 설정 안 동 백분위 × 100. 자리 5곳 미만 동 제외. '
                   '요인 = 자리별 SHAP 평균 상위 3개 (값은 동 중앙값). 구는 도시 이름을 뗀 값 (city 열로 구분)',
            'rows': rows,
        }, ensure_ascii=False, indent=1), encoding='utf-8')

        prefix_gu = f'{city} '
        by_gu = {gu.removeprefix(prefix_gu): sorted(g['행정동명'].unique())
                 for gu, g in snap.assign(구=snap['구'].astype(str)).groupby('구')}
        (city_dir / 'dongs.json').write_text(json.dumps({
            'city': city,
            'source': f'관측 2024-12 {city} 스냅샷 행정동 전체',
            'note': '점수표(area_scores.json)에 없는 (구, 행정동, 업종)은 같은 업종 가게 자리가 5곳 미만이라 데이터 부족',
            'by_gu': by_gu,
        }, ensure_ascii=False, indent=1), encoding='utf-8')
        n_dong = sum(len(v) for v in by_gu.values())
        print(f'  점수표 {len(rows):,}행, 구 {len(by_gu)}개, 행정동 {n_dong}개')
        summary[city] = {'val': spec['val_auc_2023'], 'test': spec['test_auc_2024'], 'rows': len(rows)}
    print(summary)


if __name__ == '__main__':
    main()
