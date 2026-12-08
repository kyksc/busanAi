"""
data/processed의 라벨셋 각각에서 PRD 3.1 대상 4개 업종만 추려 data/interim에 저장한다.

입력: data/processed/sangga_labeled_{기준}_{비교}.csv (build_labels.py의 PAIRS 전체)
출력: data/interim/sangga_4industries_{기준}_{비교}.csv

업종 매칭은 상권업종소분류명 기준 정확일치다 (대/중/소분류 실측 결과,
4개 업종 모두 소분류명이 유일하게 대상과 일치해 모호성이 없음을 확인했다).
"""
import csv
from collections import Counter
import os
from pathlib import Path

from build_labels import PAIRS
_SUF = ("" if os.environ.get("CITY", "부산") == "부산" else "_seoul") + ("_q" if os.environ.get("QUARTERLY") else "")

IN_DIR = Path(__file__).resolve().parent.parent / "data" / ("processed" + _SUF)
OUT_DIR = Path(__file__).resolve().parent.parent / "data" / ("interim" + _SUF)
OUT_DIR.mkdir(parents=True, exist_ok=True)

TARGET_SUBCATEGORIES = {"카페", "편의점", "미용실", "치킨"}


def filter_pair(base_period, compare_period):
    in_path = IN_DIR / f"sangga_labeled_{base_period}_{compare_period}.csv"
    out_path = OUT_DIR / f"sangga_4industries_{base_period}_{compare_period}.csv"

    with open(in_path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames
        rows = [row for row in reader if row["상권업종소분류명"] in TARGET_SUBCATEGORIES]

    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    by_industry = Counter(r["상권업종소분류명"] for r in rows)
    by_industry_survived = Counter((r["상권업종소분류명"], r["survived"]) for r in rows)

    print(f"[{base_period} -> {compare_period}] 총 {len(rows)}건 -> {out_path}")
    for industry, total in sorted(by_industry.items(), key=lambda x: -x[1]):
        survived = by_industry_survived[(industry, "1")]
        closed = by_industry_survived[(industry, "0")]
        print(f"  {industry}: {total}건 (생존 {survived} / 폐업 {closed}, 폐업률 {closed/total:.1%})")
    print()


def main():
    for base_period, compare_period in PAIRS:
        filter_pair(base_period, compare_period)


if __name__ == "__main__":
    main()
