"""
2022-12 / 2023-12 부산 상가업소정보 스냅샷을 비교해 생존/폐업 라벨을 만든다.

입력: data/raw/sangga_busan_202212.csv (기준 시점)
      data/raw/sangga_busan_202312.csv (비교 시점)
출력: data/processed/sangga_labeled_202212_202312.csv
      - 2022-12 시점에 존재하던 가게 각각에 대해
        survived = 1 (2023-12에도 존재) / 0 (2023-12에 없음 = 폐업)
"""
import csv
from pathlib import Path

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "processed"
OUT_DIR.mkdir(parents=True, exist_ok=True)

BASE_PATH = RAW_DIR / "sangga_busan_202212.csv"
COMPARE_PATH = RAW_DIR / "sangga_busan_202312.csv"
OUT_PATH = OUT_DIR / "sangga_labeled_202212_202312.csv"

KEEP_COLUMNS = [
    "상가업소번호", "상호명",
    "상권업종대분류명", "상권업종중분류명", "상권업종소분류명",
    "시군구명", "행정동명", "법정동명",
    "도로명주소", "경도", "위도",
]


def load_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader)


def main():
    base_rows = load_rows(BASE_PATH)
    compare_rows = load_rows(COMPARE_PATH)
    compare_ids = {r["상가업소번호"] for r in compare_rows}

    with open(OUT_PATH, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=KEEP_COLUMNS + ["survived"])
        writer.writeheader()
        survived_count = 0
        closed_count = 0
        for row in base_rows:
            survived = 1 if row["상가업소번호"] in compare_ids else 0
            survived_count += survived
            closed_count += 1 - survived
            out_row = {col: row.get(col, "") for col in KEEP_COLUMNS}
            out_row["survived"] = survived
            writer.writerow(out_row)

    total = survived_count + closed_count
    print(f"총 {total}건 라벨링 완료 -> {OUT_PATH}")
    print(f"생존 {survived_count}건 ({survived_count/total:.1%}) / 폐업 {closed_count}건 ({closed_count/total:.1%})")

    print("\n[업종대분류별 폐업률 상위 5]")
    from collections import defaultdict
    cat_total = defaultdict(int)
    cat_closed = defaultdict(int)
    for row in base_rows:
        cat = row["상권업종대분류명"]
        cat_total[cat] += 1
        if row["상가업소번호"] not in compare_ids:
            cat_closed[cat] += 1
    rates = sorted(
        ((cat, cat_closed[cat] / cat_total[cat], cat_total[cat]) for cat in cat_total if cat_total[cat] >= 500),
        key=lambda x: -x[1],
    )
    for cat, rate, n in rates[:5]:
        print(f"  {cat}: {rate:.1%} (표본 {n}건)")


if __name__ == "__main__":
    main()
