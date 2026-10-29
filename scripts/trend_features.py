"""
추세 피처: 동점포증감률, 업종점포증감률 (PRD 7.3 "추세" 그룹).

시점 규칙: T-1 -> T 증감만 쓴다. T -> T+1을 쓰면 미래 정보 누수다 (PRD 7.3 표).
각 스플릿의 base_period를 T로 보고, 그 한 분기 전(T-1) 스냅샷과 비교한다.
  학습(T=202212) 은 T-1=202112
  검증(T=202312) 은 T-1=202212
  테스트(T=202412)은 T-1=202312
(모두 data/raw에 이미 있는 분기라 추가 수집 없이 계산 가능하다.)

동점포증감률       = (T 시점 해당 행정동 전체 점포수 - T-1 시점) / T-1 시점
업종점포증감률     = (T 시점 해당 행정동·업종 점포수 - T-1 시점) / T-1 시점
T-1 시점 분모가 0이면 정의할 수 없으므로 빈 값으로 남겨 결측 처리한다 (임의로 0이나 극값을 넣지 않는다).

입력: data/raw/상가(상권)정보_부산_{T-1}.csv, {T}.csv (전체 업종)
      data/interim/sangga_4industries_final_{T}_{비교}.csv
출력: data/interim/sangga_4industries_trend_{T}_{비교}.csv (증감률 2컬럼 추가)
"""
import csv
from collections import Counter
import os
from pathlib import Path

from build_labels import PAIRS, duplicate_group_ids, load_rows
_SUF = ("" if os.environ.get("CITY", "부산") == "부산" else "_seoul") + ("_q" if os.environ.get("QUARTERLY") else "")

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
INTERIM_DIR = Path(__file__).resolve().parent.parent / "data" / ("interim" + _SUF)

CITY = os.environ.get("CITY", "부산")
RAW_NAME_TEMPLATE = "상가(상권)정보_" + CITY + "_{period}.csv"

PREV_PERIOD = {
    "202012": "201912",
    "202112": "202012",
    "202212": "202112",
    "202312": "202212",
    "202412": "202312",
}

if os.environ.get("QUARTERLY"):
    from build_labels import PREV_PERIOD  # noqa: F811


def count_by_dong(period):
    """행정동별 전체 점포수, 행정동x업종소분류별 점포수를 센다. 중복 등록된 가게는 한 번만 센다."""
    rows = load_rows(period)
    dong_total = Counter()
    dong_industry = Counter()
    seen = set()
    for row, gid in zip(rows, duplicate_group_ids(rows)):
        if gid in seen:
            continue
        seen.add(gid)
        dong = row["행정동명"]
        dong_total[dong] += 1
        dong_industry[(dong, row["상권업종소분류명"])] += 1
    return dong_total, dong_industry


def safe_growth_rate(curr, prev):
    if prev == 0:
        return ""  # 결측 처리 (0으로 나눌 수 없음, 임의값 금지)
    return f"{(curr - prev) / prev:.4f}"


def build_pair(base_period, compare_period):
    prev_period = PREV_PERIOD[base_period]
    prev_total, prev_industry = count_by_dong(prev_period)
    curr_total, curr_industry = count_by_dong(base_period)

    in_path = INTERIM_DIR / f"sangga_4industries_final_{base_period}_{compare_period}.csv"
    out_path = INTERIM_DIR / f"sangga_4industries_trend_{base_period}_{compare_period}.csv"

    with open(in_path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames + ["동점포증감률", "업종점포증감률"]
        rows = list(reader)

    missing_dong = 0
    missing_industry = 0
    for row in rows:
        dong = row["행정동명"]
        industry = row["상권업종소분류명"]

        dong_rate = safe_growth_rate(curr_total.get(dong, 0), prev_total.get(dong, 0))
        industry_rate = safe_growth_rate(
            curr_industry.get((dong, industry), 0), prev_industry.get((dong, industry), 0)
        )
        if dong_rate == "":
            missing_dong += 1
        if industry_rate == "":
            missing_industry += 1

        row["동점포증감률"] = dong_rate
        row["업종점포증감률"] = industry_rate

    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"[{prev_period} -> {base_period}] 추세 피처 결합 완료 -> {out_path}")
    print(f"  결측(T-1에 해당 행정동/업종 점포가 0개): 동점포증감률 {missing_dong}건 / 업종점포증감률 {missing_industry}건 (총 {len(rows)}건)")
    print()


def main():
    for base_period, compare_period in PAIRS:
        build_pair(base_period, compare_period)


if __name__ == "__main__":
    main()
