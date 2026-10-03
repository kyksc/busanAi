"""
최종 학습셋을 parquet으로 만든다 (PRD 7.5 data/processed, 12장 5주차).

입력: data/interim/sangga_4industries_landprice_{T}_{비교}.csv (모든 피처가 붙은 마지막 중간본)
출력: data/processed/{train,val,test}.parquet

피처는 PRD 7.3의 15개 + 프랜차이즈 여부 1개. 결측은 채우지 않고 NaN으로 둔다
(XGBoost는 결측을 직접 처리하고, 채우는 방식은 모델 담당이 정할 일이다).
식별·표시용 메타 컬럼(상가업소번호, 상호명, 좌표 등)은 학습에 쓰지 말 것.
특히 `라벨보정`은 비교시점 정보로 만든 값이라 피처로 쓰면 누수다.

`신규개업`(0/1)은 모집단 결정(PRD 11.1) 전이라 피처가 아닌 별도 컬럼으로 둔다.
T-1·T-2·T 스냅샷만으로 만들어 누수는 없다 (new_openings.py를 먼저 실행해야 함).

EXTRA_FEATURES는 PRD 7.3.2 추가 피처 후보다. 핵심 16개(FEATURES)와 따로 두고,
v2.1 기준 모델에 하나씩 더해 검증 성능이 오를 때만 채택한다.
"""
from pathlib import Path

import pandas as pd

from build_labels import PAIRS

INTERIM_DIR = Path(__file__).resolve().parent.parent / "data" / "interim"
OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "processed"

SPLIT_NAMES = {"202012": "train_2020", "202112": "train_2021", "202212": "train", "202312": "val", "202412": "test"}

LABEL = "survived"

FEATURES = {
    # 업종
    "상권업종소분류명": "업종",
    # 경쟁
    "반경300m_동종업종수": "반경300m_동종업종수",
    "반경300m_전체점포수": "반경300m_전체점포수",
    "반경300m_밀도": "반경300m_밀도",
    # 접근성
    "최근접역거리": "최근접역거리",
    "역이용객수": "역이용객수",
    "대로변여부": "대로변여부",
    # 인구
    "동총인구": "동총인구",
    "20대비율": "20대비율",
    "30-40대비율": "30-40대비율",
    "1인가구비율": "1인가구비율",
    "세대당인구": "세대당인구",
    # 추세
    "동점포증감률": "동점포증감률",
    "업종점포증감률": "업종점포증감률",
    # 지역
    "시군구명": "구",
    # 점포 특성
    "is_franchise": "프랜차이즈여부",
}
EXTRA_FEATURES = [
    "반경300m_앵커점포수", "최근접앵커거리", "반경300m_병의원수", "반경300m_학원수", "1층여부",
    "주소_과거1년_폐업수", "반경50m_과거1년_폐업수", "반경300m_동종_과거1년_폐업률",
    "주소_과거1년_폐업률", "반경50m_과거1년_폐업률",
    "인허가_매칭", "인허가_영업연수", "인허가_시설면적", "인허가_다중이용업소", "인허가_의자수", "인허가_1층",
    "자리_10년_폐업수", "자리_3년_폐업수", "자리_평균영업연수",
    "반경300m_동종_신규허가_1년", "반경300m_동종_폐업신고_1년", "반경300m_동종_순증률",
    "공시지가", "공시지가_동내백분위",
]
CATEGORICAL = ["업종", "구"]

EXTRA_CATEGORICAL = ["인허가_업태"]

META = ["상가업소번호", "상호명", "지점명", "행정동명", "도로명주소", "경도", "위도", "최근접역명", "라벨보정",
        "인허가_관리번호"]


def build_split(base_period, compare_period):
    in_path = INTERIM_DIR / f"sangga_4industries_landprice_{base_period}_{compare_period}.csv"
    df = pd.read_csv(in_path, encoding="utf-8-sig", dtype=str, keep_default_na=False)

    out = df[META].copy()
    for src, dst in FEATURES.items():
        col = df[src].replace("", pd.NA)
        out[dst] = col.astype("category") if dst in CATEGORICAL else pd.to_numeric(col)
    for col in EXTRA_FEATURES:
        out[col] = pd.to_numeric(df[col].replace("", pd.NA))
    for col in EXTRA_CATEGORICAL:
        out[col] = df[col].replace("", pd.NA).astype("category")
    new_ids = pd.read_csv(INTERIM_DIR / f"new_openings_{base_period}.csv", dtype=str)
    out["신규개업"] = df["상가업소번호"].isin(new_ids.loc[new_ids["신규개업"] == "1", "상가업소번호"]).astype(int)
    out[LABEL] = df[LABEL].astype(int)
    out["관측시점"] = base_period
    out["생존판정시점"] = compare_period

    split = SPLIT_NAMES[base_period]
    out_path = OUT_DIR / f"{split}.parquet"
    out.to_parquet(out_path, index=False)

    feature_cols = list(FEATURES.values()) + EXTRA_FEATURES
    missing = out[feature_cols].isna().mean()
    missing = missing[missing > 0]
    print(f"[{split}] {base_period} -> {compare_period}: {len(out)}건, 핵심 {len(FEATURES)}개 + 추가 후보 {len(EXTRA_FEATURES)}개 -> {out_path}")
    print(f"  생존율 {out[LABEL].mean():.1%} (폐업 {(1 - out[LABEL]).sum()}건), 신규개업 {out['신규개업'].sum()}건")
    print(f"  결측 있는 피처: " + ", ".join(f"{c} {r:.1%}" for c, r in missing.items()))
    print()


def main():
    for base_period, compare_period in PAIRS:
        build_split(base_period, compare_period)


if __name__ == "__main__":
    main()
