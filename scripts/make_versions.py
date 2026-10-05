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

from build_dataset import (CATEGORICAL, EXTRA_CATEGORICAL, FEATURE_GROUPS, META, PERCENTILE_BY_YEAR,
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
    "G_hourly": G,
    "H_hourly_rent": G + FEATURE_GROUPS["rent"],
    "J_best": A + MOB_SALES,  # 자동 선택 결과: 피처 구성은 F와 같고 규제를 강하게 건 설정 (docs/data/feature_selection.md)
    "K_index": A + MOB_SALES + FEATURE_GROUPS["industry_index"],  # J_best + 업종 경기(서비스업생산지수)
    "L_rent": A + MOB_SALES + FEATURE_GROUPS["industry_index"] + FEATURE_GROUPS["rent"],  # K + 시점별 상권 임대료
    "M_brand": A + MOB_SALES + FEATURE_GROUPS["industry_index"] + FEATURE_GROUPS["brand"],  # K + 공정위 브랜드 통계
    # 중복 제거 + 불필요한 그룹 제거: M_brand에서 이동·매출 조합·본사 정보를 빼고 업종 경기·브랜드(본사 제외)만 남김.
    # val 0.706 (M_brand 53개와 같고 피처 31개). docs/data/feature_selection_fine.md 참고
    "N_best": A + FEATURE_GROUPS["industry_index"] + [f for f in FEATURE_GROUPS["brand"] if not f.startswith("본사_")],
}
DEFAULT_PARAMS = dict(max_depth=3, learning_rate=0.05, n_estimators=300, subsample=0.8, colsample_bytree=0.8)
# 연도 옮겨 가는 2폴드 평균 AUC 0.6455 (기본 설정의 F는 0.6381). A_base 피처 + 같은 방식 0.6446과 동률
_STRONG_REGULARIZATION = dict(max_depth=3, learning_rate=0.015, n_estimators=600, subsample=0.7, colsample_bytree=0.25,
                              min_child_weight=40)
VERSION_PARAMS = {"J_best": _STRONG_REGULARIZATION, "K_index": _STRONG_REGULARIZATION, "L_rent": _STRONG_REGULARIZATION,
                  "M_brand": _STRONG_REGULARIZATION, "N_best": _STRONG_REGULARIZATION}
VAL_AUC = {"A_base": "0.651 / 0.688", "B_prev_all": "0.646 / 0.680", "E_all": "0.644 / 0.682", "F_compact": "0.652 / 0.691",
           "G_hourly": "docs/data/version_comparison.md 참고", "H_hourly_rent": "docs/data/version_comparison.md 참고",
           "J_best": "docs/data/version_comparison.md 참고", "K_index": "docs/data/version_comparison.md 참고",
           "L_rent": "docs/data/version_comparison.md 참고", "M_brand": "docs/data/version_comparison.md 참고",
           "N_best": "docs/data/version_comparison.md 참고"}
KEEP = META + ["관측시점", "생존판정시점", "survived", "신규개업", "인허가_매칭"]


def main():
    for version, feats in VERSIONS.items():
        out_dir = OUT_DIR / version
        out_dir.mkdir(parents=True, exist_ok=True)
        cols = KEEP + [f for f in feats if f not in KEEP]
        for split in SPLIT_NAMES.values():
            df = pd.read_parquet(PROCESSED / f"{split}.parquet")
            df[cols].to_parquet(out_dir / f"{split}.parquet", index=False)
        spec = {
            "version": version,
            "features": feats,
            "n_features": len(feats),
            "categorical": [c for c in CATEGORICAL + EXTRA_CATEGORICAL if c in feats],
            "percentile_by_year": [c for c in PERCENTILE_BY_YEAR if c in feats],
            "xgb_params": {**DEFAULT_PARAMS, **VERSION_PARAMS.get(version, {})},
            "label": "survived (1 = 생존, 0 = 폐업)",
            "train_filter_note": "서비스 기준 평가는 인허가_매칭 == 1 점포만. 이 컬럼은 필터용이라 피처에 넣지 않았다 (E·B·A 모두 제외)",
            "never_feature": [c for c in KEEP if c not in ("인허가_매칭",)] + ["인허가_매칭"],
            "val_auc_service_basis_vs_all": VAL_AUC[version],
        }
        (out_dir / "features.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{version}: 피처 {len(feats)}개, 스플릿 {len(SPLIT_NAMES)}개 -> {out_dir}")


if __name__ == "__main__":
    main()
