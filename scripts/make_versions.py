"""
피처 구성별 parquet 버전을 따로 저장한다. 같은 질문을 버전마다 돌려 답이 달라지는지 비교하기 위한 용도.

입력: data/processed/{train_2020,train_2021,train,val,test}.parquet (build_dataset.py 결과)
출력: data/processed/versions/{버전}/{스플릿}.parquet + features.json (git 미추적, 드라이브로 공유)

버전 (2026-10-03 val AUC는 docs/data/extra_features.md §12, 서비스 기준 / 전체):
  A_base       핵심 + 인허가 영업연수·면적                          0.651 / 0.688
  B_prev_all   A + 1인가구비율·세대당인구 + 이전에 추가한 그룹 전부      0.646 / 0.680
  E_all        B + 이동(8) + 매출 조합(9)                          0.644 / 0.682
  F_compact    A + 이동(8) + 매출 조합(9)                          0.652 / 0.691
  G_hourly     F + 시간대별 소비매출(7) + 생활인구 주거·직장·방문(8) + 시간 조합(4)
  H_hourly_rent  G + 상권 임대료(7)

각 parquet에는 메타 컬럼, 라벨(survived), 필터용 컬럼(인허가_매칭, 신규개업)과 그 버전의 피처 컬럼만 들어 있다.
값은 원본 그대로다 (결측은 NaN). features.json의 percentile_by_year에 있는 컬럼은 학습 전에 스플릿(연도)
안에서 백분위로 바꿔 쓴다 (2023-12 원본 누락 때문, leakage_checklist.md §3).
"""
import json
from pathlib import Path

import pandas as pd

from build_dataset import (CATEGORICAL, EXTRA_CATEGORICAL, EXTRA_FEATURES, FEATURE_GROUPS, FEATURES, META, PERCENTILE_BY_YEAR,
                           SPLIT_NAMES)

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"
OUT_DIR = PROCESSED / "versions"

CORE12 = ["반경300m_동종업종수", "반경300m_전체점포수", "반경300m_밀도", "최근접역거리", "역이용객수", "대로변여부",
          "동총인구", "20대비율", "30-40대비율", "동점포증감률", "업종점포증감률", "프랜차이즈여부"]
HOUSE = ["1인가구비율", "세대당인구"]
CAT = ["업종", "구"]
PREV_GROUPS = ["license_size", "anchor_poi", "floor", "past_closure", "spot_history", "flow", "land_price", "license_kind"]

A = CAT + CORE12 + FEATURE_GROUPS["license_basic"]
MOB_SALES = FEATURE_GROUPS["mobility"] + FEATURE_GROUPS["sales_proxy"]
B = A + HOUSE + [f for g in PREV_GROUPS for f in FEATURE_GROUPS[g]]
HOURLY = FEATURE_GROUPS["hourly_sales"] + FEATURE_GROUPS["living_pop"] + FEATURE_GROUPS["hourly_combo"]
G = A + MOB_SALES + HOURLY
VERSIONS = {
    "A_base": A,
    "B_prev_all": B,
    "E_all": B + MOB_SALES,
    "F_compact": A + MOB_SALES,
    "I_brand": A + MOB_SALES + FEATURE_GROUPS["industry_index"] + FEATURE_GROUPS["brand"],  # 이동·매출 + 업종 경기 + 공정위 브랜드 통계
    # 중복 제거 + 불필요한 그룹 제거: I_brand에서 이동·매출 조합·본사 정보를 빼고 업종 경기·브랜드(본사 제외)만 남김.
    # val 0.706 (I_brand 53개와 같고 피처 31개). docs/data/feature_selection_fine.md 참고
    "J_best": A + FEATURE_GROUPS["industry_index"] + [f for f in FEATURE_GROUPS["brand"] if not f.startswith("본사_")],
}
# 2026-10-10 정리: F 이후는 I_brand, J_best, K_robust, N_allfeat만 남긴다. 나머지는 더 이상 만들지 않는다 (정의만 남겨 둔다).
# 옛 G_best/H_index/L_30feat/M_ensemble 결과는 docs/data/version_comparison.md 이력과 version_names.md에 있다.
ARCHIVED_VERSIONS = {
    "G_best": A + MOB_SALES + ["행정동명"],  # F 피처 + 강한 규제 + 행정동명 (val 0.656)
    "H_index": A + MOB_SALES + FEATURE_GROUPS["industry_index"] + ["행정동명"],  # G + 업종 경기 4개 (val 0.658)
    "G_hourly": G,
    "H_hourly_rent": G + FEATURE_GROUPS["rent"],
    "L_rent": A + MOB_SALES + FEATURE_GROUPS["industry_index"] + FEATURE_GROUPS["rent"],
}
# F 이후 남긴 버전은 구와 함께 행정동명(범주형)을 피처로 쓴다. A, B, E, F는 발표 자료와 같도록 구만 쓴다.
WITH_DONG = ["I_brand", "J_best"]
for _v in WITH_DONG:
    VERSIONS[_v] = VERSIONS[_v] + ["행정동명"]
# K_robust: 검증 연도(val)를 쓰지 않고 학습 연도 안의 시간 순서 폴드로만 고른 피처 (select_robust.py, docs/data/robust_selection.md)
_ROBUST = ROOT / "docs" / "data" / "robust_selection.json"
if _ROBUST.exists():
    VERSIONS["K_robust"] = json.loads(_ROBUST.read_text(encoding="utf-8"))["selected"]
# N_allfeat: 만들어 둔 후보 피처를 전부 넣은 비교용 버전 (정적 피처, 효과 없던 피처 포함). 앙상블 평균에는 넣지 않는다.
VERSIONS["N_allfeat"] = [c for c in dict.fromkeys(list(FEATURES.values()) + EXTRA_FEATURES + EXTRA_CATEGORICAL + ["행정동명"]) if c != "인허가_매칭"]  # 인허가_매칭은 필터용이라 피처에서 뺀다
DEFAULT_PARAMS = dict(max_depth=3, learning_rate=0.05, n_estimators=300, subsample=0.8, colsample_bytree=0.8)
# 연도 옮겨 가는 2폴드 평균 AUC 0.6455 (기본 설정의 F는 0.6381). A_base 피처 + 같은 방식 0.6446과 동률
_STRONG_REGULARIZATION = dict(max_depth=3, learning_rate=0.015, n_estimators=600, subsample=0.7, colsample_bytree=0.25,
                              min_child_weight=40)
VERSION_PARAMS = {"I_brand": _STRONG_REGULARIZATION, "J_best": _STRONG_REGULARIZATION,
                  "K_robust": {**_STRONG_REGULARIZATION, "colsample_bytree": 0.25},
                  "N_allfeat": {**_STRONG_REGULARIZATION, "colsample_bytree": 0.25}}  # 탐색한 설정은 내부 폴드에서 +0.0006이라 쓰지 않음
# 피처 수별 버전(L_30feat 등)은 2026-10-10에 정리했다. select_by_size.py가 만든 docs/data/best_by_size.json은 그대로 둔다.
SIZE_VERSIONS = {}
VAL_AUC = {"A_base": "0.651 / 0.688", "B_prev_all": "0.646 / 0.680", "E_all": "0.644 / 0.682", "F_compact": "0.652 / 0.691",
           "G_hourly": "docs/data/version_comparison.md 참고", "H_hourly_rent": "docs/data/version_comparison.md 참고",
           "L_rent": "docs/data/version_comparison.md 참고", "I_brand": "docs/data/version_comparison.md 참고",
           "J_best": "docs/data/version_comparison.md 참고"}
KEEP = META + ["관측시점", "생존판정시점", "survived", "신규개업", "인허가_매칭"]


def main():
    for version, feats in VERSIONS.items():
        out_dir = OUT_DIR / version
        out_dir.mkdir(parents=True, exist_ok=True)
        # 구는 지역 점수 집계에 필요해 피처가 아니어도 넣는다 (피처 수별 버전 일부는 구가 피처에 없다)
        cols = KEEP + [f for f in feats if f not in KEEP] + ([] if "구" in feats else ["구"])
        for split in SPLIT_NAMES.values():
            df = pd.read_parquet(PROCESSED / f"{split}.parquet")
            df[cols].to_parquet(out_dir / f"{split}.parquet", index=False)
        spec = {
            "version": version,
            "features": feats,
            "n_features": len(feats),
            "categorical": [c for c in CATEGORICAL + EXTRA_CATEGORICAL + ["행정동명"] if c in feats],
            "percentile_by_year": [c for c in PERCENTILE_BY_YEAR if c in feats],
            "xgb_params": {**DEFAULT_PARAMS, **VERSION_PARAMS.get(version, {})},
            "label": "survived (1 = 생존, 0 = 폐업)",
            "train_filter_note": "서비스 기준 평가는 인허가_매칭 == 1 점포만. 이 컬럼은 필터용이라 피처에 넣지 않았다 (E·B·A 모두 제외)",
            "never_feature": [c for c in KEEP if c not in ("인허가_매칭", "행정동명") or (c == "행정동명" and "행정동명" not in feats)] + ["인허가_매칭"] + ([] if "구" in feats else ["구"]),
            "val_auc_service_basis_vs_all": VAL_AUC.get(version, "docs/data/best_by_size.md 참고"),
        }
        if version in SIZE_VERSIONS:
            r = SIZE_VERSIONS[version]
            spec["selection"] = {"method": "best_by_size (후진 제거·전진 선택 중 높은 쪽)", "mean_auc_2folds": round(r["auc"], 4),
                                 "fold_2022": round(r["folds"][0], 4), "fold_val_2023": round(r["folds"][1], 4),
                                 "matched_auc": round(r["matched_auc"], 4)}
        (out_dir / "features.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{version}: 피처 {len(feats)}개, 스플릿 {len(SPLIT_NAMES)}개 -> {out_dir}")


if __name__ == "__main__":
    main()
