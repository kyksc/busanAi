"""채택 구성 B + C3 + H (61피처) 모델을 학습해 버전 폴더로 저장한다 (2026-11-06 채택, experiments.md 2026-11-05).

피처: 38업종 T_tuned_all 39개 + B 건물 15개 + C3 비용대비수요 4개 + H 병원 3개 (설정·시드는 make_t_tuned와 같다)
모집단: 관측 시점에 건물이 확인되는 점포(건물_상태 == 정상). 서비스에서는 건물이 늘 현재 존재해 같은 조건이다
학습: 관측 2020~2022 (서빙 T_tuned_all과 같은 범위) -> val(2023 관측) 평가. 같은 점포의 기준 39피처와 같이 낸다. 시험 구간(test)은 쓰지 않는다
출력: data/processed/versions/T_bc3h/{models/xgb_s*.json, features.json}
실행: .venv/Scripts/python.exe scripts/make_bc3h.py
"""
import json

import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

import feature_combo_experiment as fc
import kosis_feature_experiment as kx
import make_t_tuned as m
import neighborhood_experiment as nb

OUT = m.ROOT / "data" / "processed" / "versions" / "T_bc3h"


def main():
    data = fc.build()
    for s, d in data.items():
        data[s] = d[d["건물_상태"] == "정상"].reset_index(drop=True)
    data = nb.add_features(data)
    groups = fc.groups_of(data)
    parts = {"B 건물": groups["B 건물"], "C3 비용대비수요": fc.C_GROUPS["C3 비용대비수요"], "H 병원": nb.H_COLS}
    feats = m.FEATURES + [c for cols in parts.values() for c in cols]
    cats = {c: sorted(set().union(*[set(d[c].dropna()) for d in data.values()])) for c in m.CAT_FEATURES}

    train_splits, eval_split, _ = kx.WINDOWS["val"]
    tr = pd.concat([data[s] for s in train_splits], ignore_index=True)
    va = data[eval_split]
    print(f"학습 {len(tr):,}행 (폐업률 {1 - tr['survived'].mean():.1%}) -> val {len(va):,}행, 피처 {len(feats)}개", flush=True)
    models = m.fit(tr, feats, cats, m.PARAMS, save_dir=OUT / "models")
    preds = {"기준 T_tuned_all": (m.predict(m.fit(tr, m.FEATURES, cats, m.PARAMS), va, m.FEATURES, cats), len(m.FEATURES)),
             "B + C3 + H": (m.predict(models, va, feats, cats), len(feats))}
    fc.report(data, "val", preds, "기준 T_tuned_all")

    y, p = (1 - va["survived"]).values, preds["B + C3 + H"][0]
    spec = {
        "model_version": "T_bc3h", "model_files": [f"xgb_s{s}.json" for s in m.SEEDS],
        "origin": "scripts/make_bc3h.py, 2026-11-06 채택 (experiments.md 2026-11-05)",
        "train": {"years": "관측 2020~2022 -> 라벨 2021~2023", "filter": "인허가 연결 38업종, 건물_상태 == 정상",
                  "rows": len(tr), "params": m.PARAMS, "seeds": list(m.SEEDS), "label": "1 = 폐업"},
        "val": {"rows": len(va), "auc": round(roc_auc_score(y, p), 4), "pr_auc": round(average_precision_score(y, p), 4)},
        "features": feats, "groups": {"기준 T_tuned_all": m.FEATURES, **parts},
        "categorical": m.CAT_FEATURES, "categories": cats,
        "service_inputs": {
            "B 건물": "점포 지번코드 -> data/raw/building/표제부_부산.csv (feature_combo_experiment.building_lots). 같은 필지 주건축물 중 연면적 최대 동",
            "C3 비용대비수요": "점포 면적(입력 또는 업종 중앙값), 건물 연면적(B), 브랜드 매출·창업비용(기존 브랜드 피처)으로 계산 (feature_combo_experiment.combo_features)",
            "H 병원": "점포 좌표 -> 현재 영업 중인 LOCALDATA 건강_병원·건강_의원 (neighborhood_experiment.facility_features)",
        },
    }
    (OUT / "features.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"저장: {OUT}", flush=True)


if __name__ == "__main__":
    main()
