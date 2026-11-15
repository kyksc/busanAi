"""부산 + 서울 61피처(B + C3 + H) 모델을 학습해 버전 폴더로 저장한다 (2026-11-06 서비스 범위 서울 확대, experiments.md 같은 날).

피처·설정·시드는 make_bc3h.py(부산만, T_bc3h)와 같다. 도시는 피처로 넣지 않는다. 범주 `구`는 두 도시 구를 합친 목록 (서울은 '서울 중구'처럼 도시 이름을 붙임)
브랜드_부산점포수·브랜드_부산비중은 이름만 그대로이고 값은 그 점포가 있는 도시(부산 또는 서울)의 점포 수·비중이다
학습: 두 도시 관측 2020~2022 -> 도시별 val(2023 관측) 평가. 시험 구간(test)은 쓰지 않는다
입력: data/interim/bc3h{,_seoul}_{스플릿}.parquet (city_bc3h_cache.py)
출력: data/processed/versions/T_bc3h_seoul/{models/xgb_s*.json, features.json}
실행: .venv/Scripts/python.exe scripts/make_bc3h_seoul.py
"""
import json

import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

import make_t_tuned as m
from seoul_bc3h_experiment import load, metrics

OUT = m.ROOT / "data" / "processed" / "versions" / "T_bc3h_seoul"
BASE = json.loads((m.ROOT / "data" / "processed" / "versions" / "T_bc3h" / "features.json").read_text(encoding="utf-8"))


def main():
    btr, bva = load("")
    str_, sva = load("_seoul")
    feats = BASE["features"]
    tr = pd.concat([btr.assign(도시="부산"), str_.assign(도시="서울")], ignore_index=True)
    cats = {c: sorted(set(tr[c].dropna())) for c in m.CAT_FEATURES}
    print(f"학습 {len(tr):,}행 (부산 {len(btr):,} / 서울 {len(str_):,}, 폐업률 {1 - tr['survived'].mean():.1%}), 피처 {len(feats)}개", flush=True)
    models = m.fit(tr, feats, cats, m.PARAMS, save_dir=OUT / "models")
    val = {}
    for city, va in (("부산", bva), ("서울", sva)):
        p = m.predict(models, va, feats, cats)
        y = (1 - va["survived"]).values
        val[city] = {"rows": len(va), "closure_rate": round(float(y.mean()), 4),
                     "auc": round(roc_auc_score(y, p), 4), "pr_auc": round(average_precision_score(y, p), 4)}
        print(f"{city} val {len(va):,}행: AUC [CI] | 업종 내 | PR-AUC | F1 = {metrics(va, p)}", flush=True)
    spec = {
        "model_version": "T_bc3h_seoul", "model_files": [f"xgb_s{s}.json" for s in m.SEEDS],
        "origin": "scripts/make_bc3h_seoul.py, 2026-11-06 (experiments.md '서울 61피처 평가')",
        "cities": ["부산", "서울"],
        "train": {"years": "관측 2020~2022 -> 라벨 2021~2023", "filter": "인허가 연결 38업종, 건물_상태 == 정상",
                  "rows": len(tr), "rows_by_city": {"부산": len(btr), "서울": len(str_)},
                  "params": m.PARAMS, "seeds": list(m.SEEDS), "label": "1 = 폐업"},
        "val": val,
        "features": feats, "groups": BASE["groups"],
        "categorical": m.CAT_FEATURES, "categories": cats,
        "notes": {
            "구": "서울 구는 '서울 강남구'처럼 도시 이름을 붙인 값 (중구·강서구가 부산과 이름이 같아서). 부산 구는 T_bc3h·서빙과 같은 값",
            "브랜드_부산점포수·브랜드_부산비중": "이름은 T_bc3h와 맞추려고 그대로. 값은 점포가 있는 도시의 공정위 지역별 가맹점 수·비중 "
                                    "(서울은 data/raw/ftc_brand_area_서울_{연도}.csv). 요인 문장의 '부산'은 도시 이름으로 바꿔야 한다",
            "역이용객수": "서울은 서울교통공사 1~8호선만 실적이 있어 최근접역이 9호선·신분당·코레일이면 결측 (서울 점포 약 14%)",
        },
        "service_inputs": {
            **BASE["service_inputs"],
            "서울 원천": "표제부 data/raw/building/표제부_서울.csv, 인허가 data/raw/license_서울/ (부산 LOCALDATA와 같은 열), "
                      "38업종 기본 피처는 C:/busanAi-ext/run_seoul.sh (CITY=서울)",
        },
    }
    (OUT / "features.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"저장: {OUT}", flush=True)


if __name__ == "__main__":
    main()
