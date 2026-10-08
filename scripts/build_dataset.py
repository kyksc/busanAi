"""
최종 학습셋을 parquet으로 만든다 (PRD 7.5 data/processed, 12장 5주차).

입력: data/interim/sangga_4industries_store_{T}_{비교}.csv (모든 피처가 붙은 마지막 중간본)
출력: data/processed/{train,val,test}.parquet

피처는 PRD 7.3의 15개 + 프랜차이즈 여부 1개. 결측은 채우지 않고 NaN으로 둔다
(XGBoost는 결측을 직접 처리하고, 채우는 방식은 모델 담당이 정할 일이다).
식별·표시용 메타 컬럼(상가업소번호, 상호명, 좌표 등)은 학습에 쓰지 말 것.
특히 `라벨보정`은 비교시점 정보로 만든 값이라 피처로 쓰면 누수다.

`신규개업`(0/1)은 모집단 결정(PRD 11.1) 전이라 피처가 아닌 별도 컬럼으로 둔다.
T-1·T-2·T 스냅샷만으로 만들어 누수는 없다 (new_openings.py를 먼저 실행해야 함).

EXTRA_FEATURES는 PRD 7.3.2 추가 피처 후보다. 핵심 16개(FEATURES)와 따로 두었다.
채택 기준(2026-10-03 변경): 성능을 크게 깎지 않으면 전부 포함한다. 그룹별 정의는 FEATURE_GROUPS,
모델 담당이 읽는 형태는 docs/data/feature_groups.json (이 스크립트가 만든다).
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
    "동_이동량_일평균", "이동_대_인구비", "이동_오전_일평균", "이동_오후_일평균", "이동_심야_일평균",
    "오전이동비율", "오후이동비율", "심야이동비율",
    "동업종_일평균매출", "동업종_일평균건수", "동업종_객단가", "동업종_점포당일매출",
    "업종관련_이동량", "업종관련_점포당이동량", "업종관련_이동당_매출", "동업종_매출_대_이동량", "동업종_매출_대_인구",
    "시간매출_오전_일평균", "시간매출_오후_일평균", "시간매출_심야_일평균", "시간매출_오전비중", "시간매출_심야비중",
    "시간객단가_오후", "시간객단가_심야",
    "생활_방문_오전", "생활_방문_오후", "생활_방문_심야", "생활_직장_오후", "생활_주거_심야",
    "생활_방문비중_오후", "생활_직장비중_오후", "생활_주야간인구비",
    "업종관련_방문인구", "업종관련_점포당방문인구", "업종관련_시간매출", "업종관련_방문당_매출",
    "임대료_최근접상권", "최근접상권거리", "임대료_가중평균", "임대료_상대", "임대료_변화율", "일임대료_추정", "매출_대_임대료",
    "업종경기_수준", "업종경기_모멘텀", "업종경기_전년비", "업종경기_변동성",
    "브랜드_매칭", "브랜드_가맹점수", "브랜드_폐점률", "브랜드_신규개점률", "브랜드_명의변경률", "브랜드_평균매출",
    "브랜드_면적당매출", "브랜드_창업비용", "브랜드_부산점포수", "브랜드_부산비중", "브랜드_직영비율",
    "본사_업력", "본사_브랜드수", "본사_계열사수", "본사_규모", "본사_법인구분",
    "인허가_휴업경험", "인허가_휴업후경과월", "인허가_휴업기간일",
    "브랜드_폐점률_변화", "브랜드_폐점률_평균", "브랜드_가맹점증감률", "브랜드_매출증감률",
    "인허가_종사자수", "인허가_1인운영", "인허가_건물지상층수", "인허가_건물지하층수", "인허가_침대수",
    "격자_종사자", "격자_사업체수", "격자_인구", "격자_가구", "격자_종사자_주변", "격자_인구_주변", "격자_종사자_대_인구",
]
CATEGORICAL = ["업종", "구"]

EXTRA_CATEGORICAL = ["인허가_업태", "인허가_위생업태", "인허가_영업장주변"]

META = ["상가업소번호", "상호명", "지점명", "행정동명", "도로명주소", "경도", "위도", "최근접역명", "라벨보정",
        "인허가_관리번호"]


def build_split(base_period, compare_period):
    in_path = INTERIM_DIR / f"sangga_4industries_store_{base_period}_{compare_period}.csv"
    df = pd.read_csv(in_path, encoding="utf-8-sig", dtype=str, keep_default_na=False)

    out = df[META].copy()
    for src, dst in FEATURES.items():
        col = df[src].replace("", pd.NA)
        out[dst] = col.astype("category") if dst in CATEGORICAL else pd.to_numeric(col)
    for col in EXTRA_FEATURES:
        # 0으로 나눈 비율 피처가 inf로 들어올 수 있어 결측으로 바꾼다 (xgboost가 inf를 받지 못한다)
        out[col] = pd.to_numeric(df[col].replace("", pd.NA)).replace([float("inf"), float("-inf")], pd.NA)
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


FEATURE_GROUPS = {
    "core": list(FEATURES.values()),
    "license_basic": ["인허가_영업연수", "인허가_시설면적"],
    "license_size": ["인허가_다중이용업소", "인허가_의자수", "인허가_1층"],
    "anchor_poi": ["반경300m_앵커점포수", "최근접앵커거리", "반경300m_병의원수", "반경300m_학원수"],
    "floor": ["1층여부"],
    "past_closure": ["주소_과거1년_폐업수", "반경50m_과거1년_폐업수", "반경300m_동종_과거1년_폐업률",
                     "주소_과거1년_폐업률", "반경50m_과거1년_폐업률"],
    "spot_history": ["자리_10년_폐업수", "자리_3년_폐업수", "자리_평균영업연수"],
    "flow": ["반경300m_동종_신규허가_1년", "반경300m_동종_폐업신고_1년", "반경300m_동종_순증률"],
    "land_price": ["공시지가", "공시지가_동내백분위"],
    "mobility": ["동_이동량_일평균", "이동_대_인구비", "이동_오전_일평균", "이동_오후_일평균", "이동_심야_일평균",
                 "오전이동비율", "오후이동비율", "심야이동비율"],
    "sales_proxy": ["동업종_일평균매출", "동업종_일평균건수", "동업종_객단가", "동업종_점포당일매출",
                    "업종관련_이동량", "업종관련_점포당이동량", "업종관련_이동당_매출", "동업종_매출_대_이동량",
                    "동업종_매출_대_인구"],
    "hourly_sales": ["시간매출_오전_일평균", "시간매출_오후_일평균", "시간매출_심야_일평균", "시간매출_오전비중",
                     "시간매출_심야비중", "시간객단가_오후", "시간객단가_심야"],
    "living_pop": ["생활_방문_오전", "생활_방문_오후", "생활_방문_심야", "생활_직장_오후", "생활_주거_심야",
                   "생활_방문비중_오후", "생활_직장비중_오후", "생활_주야간인구비"],
    "hourly_combo": ["업종관련_방문인구", "업종관련_점포당방문인구", "업종관련_시간매출", "업종관련_방문당_매출"],
    "rent": ["임대료_최근접상권", "최근접상권거리", "임대료_가중평균", "임대료_상대", "임대료_변화율", "일임대료_추정",
             "매출_대_임대료"],
    "industry_index": ["업종경기_수준", "업종경기_모멘텀", "업종경기_전년비", "업종경기_변동성"],
    "suspension": ["인허가_휴업경험", "인허가_휴업후경과월", "인허가_휴업기간일"],
    "brand": ["브랜드_매칭", "브랜드_가맹점수", "브랜드_폐점률", "브랜드_신규개점률", "브랜드_명의변경률", "브랜드_평균매출",
              "브랜드_면적당매출", "브랜드_창업비용", "브랜드_부산점포수", "브랜드_부산비중", "브랜드_직영비율",
              "본사_업력", "본사_브랜드수", "본사_계열사수", "본사_규모", "본사_법인구분"],
    "grid": ["격자_종사자", "격자_사업체수", "격자_인구", "격자_가구", "격자_종사자_주변", "격자_인구_주변", "격자_종사자_대_인구"],
    "brand_trend": ["브랜드_폐점률_변화", "브랜드_폐점률_평균", "브랜드_가맹점증감률", "브랜드_매출증감률"],
    "license_detail": ["인허가_위생업태", "인허가_종사자수", "인허가_1인운영", "인허가_영업장주변", "인허가_건물지상층수", "인허가_건물지하층수", "인허가_침대수"],
    "license_kind": ["인허가_업태"],
}
# 2023-12 원본 누락(약 5%)의 영향을 받는 피처. 연도 안 백분위로 바꿔 쓸 것 (leakage_checklist.md §3)
PERCENTILE_BY_YEAR = ["동점포증감률", "업종점포증감률", "주소_과거1년_폐업수", "반경50m_과거1년_폐업수",
                      "반경300m_동종_과거1년_폐업률", "주소_과거1년_폐업률", "반경50m_과거1년_폐업률",
                      "자리_10년_폐업수", "자리_3년_폐업수", "반경300m_동종_신규허가_1년",
                      "반경300m_동종_폐업신고_1년", "반경300m_동종_순증률"]


def write_feature_groups():
    """모델 담당이 읽는 피처 구성 정의. 기준: 성능을 크게 깎지 않으면 전부 포함 (2026-10-03 팀 방침)."""
    import json
    out_path = INTERIM_DIR.parent.parent / "docs" / "data" / "feature_groups.json"
    spec = {
        "rule": "성능을 크게 깎지 않는 피처는 포함한다. 전부 넣어도 val AUC -0.005(매칭 점포 기준) ~ -0.012(전체)",
        "groups": FEATURE_GROUPS,
        "use_all_groups": list(FEATURE_GROUPS),
        "compact_groups": ["core", "license_basic", "mobility", "sales_proxy"],
        "compact_note": "전부 포함보다 val AUC가 높은 구성 (서비스 기준 0.652, 전체 0.691). 전부 포함은 0.644 / 0.682",
        "categorical": CATEGORICAL + EXTRA_CATEGORICAL,
        "percentile_by_year": PERCENTILE_BY_YEAR,
        "train_filter": {"인허가_매칭": 1, "note": "서비스 입력은 항상 매칭=1. 필터로 쓰고 이 컬럼은 피처에서 뺀다 (동민님 제안)"},
        "never_feature": META + ["신규개업", "관측시점", "생존판정시점", "survived"],
        "known_missing": {
            "1인가구비율·세대당인구": "train_2020/2021 전부 결측 (코로나 시기 표시로 쓰일 수 있음, 전부 넣은 상태에서는 해 없음)",
            "인허가_*": "미매칭 점포는 결측, 편의점은 시설면적·의자수 없음",
            "공시지가": "파일이 2026 한 해뿐이라 과거 시점에는 T 이후 가격이 섞임",
        },
    }
    out_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"피처 구성 -> {out_path}")


def main():
    for base_period, compare_period in PAIRS:
        build_split(base_period, compare_period)
    write_feature_groups()


if __name__ == "__main__":
    main()
