"""
신규 개업 점포 판정 + 모집단 비교표 (PRD 7.2-3, 11.1 "전체 점포 vs 신규 개업만").

신규 개업(T) = T 스냅샷에 있고 직전 스냅샷(T-1)에 없던 점포. 단 다음은 신규가 아니다:
  - ID 재등록: T-1에서 사라진 점포가 T에 새 번호로 다시 등록된 경우 (build_labels 2차 보정과 같은 매칭)
  - 발행 공백 복귀: T-1에는 없지만 T-2에는 같은 번호로 있던 경우 (202312 원본 누락 -> 202412에서 "신규"처럼 보임)
  - 기존 점포 중복등록: T-1부터 있던 가게와 T에서 중복 묶음(build_labels 4차 보정 규칙)인 새 번호
202012는 T-2(201812) 원본이 없어 발행 공백 복귀 확인을 생략한다.

신규 여부는 T-1, T-2, T 스냅샷만 쓰므로 누수 없이 피처로도 쓸 수 있다.

입력: data/raw/상가(상권)정보_부산_{T-2, T-1, T}.csv
      data/interim/sangga_4industries_{T}_{비교}.csv (라벨)
출력: data/interim/new_openings_{T}.csv  (상가업소번호, 신규개업)
      docs/data/population_report.md     (연도별·업종별 전체 vs 신규 생존/폐업 표)
"""
import csv
from pathlib import Path

import pandas as pd

from build_labels import PAIRS, find_duplicate_groups, find_reregistered, load_rows

ROOT = Path(__file__).resolve().parent.parent
INTERIM_DIR = ROOT / "data" / "interim"
REPORT_PATH = ROOT / "docs" / "data" / "population_report.md"

TARGET_SUBCATEGORIES = {"카페", "편의점", "미용실", "치킨"}
PREV = {"202012": "201912", "202112": "202012", "202212": "202112", "202312": "202212", "202412": "202312"}
SPLIT_NAMES = {"202012": "train_2020", "202112": "train_2021", "202212": "train", "202312": "val", "202412": "test"}


def load_ids(period):
    with open(ROOT / "data" / "raw" / f"상가(상권)정보_부산_{period}.csv", encoding="utf-8-sig", newline="") as f:
        return {row["상가업소번호"] for row in csv.DictReader(f)}


def new_opening_ids(period):
    prev = PREV[period]
    curr_rows, prev_rows = load_rows(period), load_rows(prev)
    curr_ids = {r["상가업소번호"] for r in curr_rows}
    prev_ids = {r["상가업소번호"] for r in prev_rows}
    prev2 = PREV.get(prev)
    prev2_ids = load_ids(prev2) if prev2 else set()

    appeared = [r for r in curr_rows if r["상가업소번호"] not in prev_ids]
    vanished = [r for r in prev_rows if r["상가업소번호"] not in curr_ids]
    reregistered = {m["상가업소번호"] for m, _ in find_reregistered(vanished, appeared).values()}

    # 이미 있던 가게를 다른 표기로 또 등록한 것 ("지에스25화명" 옆에 새로 생긴 "GS25화명")
    duplicate_of_existing = set()
    for group in find_duplicate_groups(curr_rows):
        ids = [curr_rows[i]["상가업소번호"] for i in group]
        if any(sid in prev_ids for sid in ids):
            duplicate_of_existing.update(ids)

    new_ids = {
        r["상가업소번호"] for r in appeared
        if r["상가업소번호"] not in reregistered and r["상가업소번호"] not in prev2_ids
        and r["상가업소번호"] not in duplicate_of_existing
    }
    stats = {"appeared": len(appeared), "reregistered": len(reregistered),
             "gap_return": sum(1 for r in appeared if r["상가업소번호"] in prev2_ids),
             "duplicate": sum(1 for r in appeared if r["상가업소번호"] in duplicate_of_existing), "new": len(new_ids)}
    return new_ids, stats


def main():
    tables, notes = [], []
    for base, compare in PAIRS:
        new_ids, stats = new_opening_ids(base)
        df = pd.read_csv(INTERIM_DIR / f"sangga_4industries_{base}_{compare}.csv", dtype=str, encoding="utf-8-sig")
        df["신규개업"] = df["상가업소번호"].isin(new_ids).astype(int)
        df[["상가업소번호", "신규개업"]].to_csv(INTERIM_DIR / f"new_openings_{base}.csv", index=False, encoding="utf-8-sig")
        df["survived"] = df["survived"].astype(int)
        df["split"] = SPLIT_NAMES[base]
        tables.append(df)
        notes.append(f"| {SPLIT_NAMES[base]} | {PREV[base]}→{base} | {stats['appeared']:,} | {stats['reregistered']:,} "
                     f"| {stats['gap_return']:,} | {stats['duplicate']:,} | {stats['new']:,} |")
        print(f"[T={base}] 부산 전체 새 번호 {stats['appeared']} -> 재등록 {stats['reregistered']}, "
              f"발행공백 복귀 {stats['gap_return']}, 기존 점포 중복등록 {stats['duplicate']}, "
              f"신규 개업 {stats['new']} / 4업종 신규 {df['신규개업'].sum()}")

    all_df = pd.concat(tables)
    order = list(SPLIT_NAMES.values())
    lines = [
        "# 모집단 비교: 전체 점포 vs 신규 개업 (PRD 11.1)",
        "",
        "`scripts/new_openings.py`로 생성. 4업종, 관측시점 T 기준, 생존 판정은 T+1년.",
        "",
        "**신규 개업** = T-1 스냅샷에 없던 번호 중 ID 재등록·발행 공백 복귀·기존 점포 중복등록을 뺀 점포.",
        "(중복등록: T-1부터 있던 가게를 다른 표기로 또 등록한 것. 예: \"지에스25화명\" 옆의 새 번호 \"GS25화명\")",
        "",
        "## 1. 부산 전체(전 업종) 신규 판정 내역",
        "",
        "| 스플릿 | 비교 | T-1에 없던 번호 | ID 재등록 | 발행공백 복귀 | 기존 점포 중복등록 | 신규 개업 |",
        "|---|---|---:|---:|---:|---:|---:|",
        *notes,
        "",
        "## 2. 4업종 합계",
        "",
        "| 스플릿 | 전체 | 전체 폐업률 | 신규 | 신규 비율 | 신규 폐업률 | 신규 폐업 건수 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for split in order:
        s = all_df[all_df.split == split]
        n = s[s.신규개업 == 1]
        lines.append(f"| {split} | {len(s):,} | {1 - s.survived.mean():.1%} | {len(n):,} | {len(n) / len(s):.1%} "
                     f"| {1 - n.survived.mean():.1%} | {(n.survived == 0).sum():,} |")
    lines += ["", "## 3. 업종별 (전체 폐업률 / 신규 건수 / 신규 폐업률 / 신규 폐업 건수)", "",
              "| 스플릿 | " + " | ".join(sorted(TARGET_SUBCATEGORIES)) + " |",
              "|---|" + "---|" * len(TARGET_SUBCATEGORIES)]
    for split in order:
        cells = []
        for ind in sorted(TARGET_SUBCATEGORIES):
            s = all_df[(all_df.split == split) & (all_df["상권업종소분류명"] == ind)]
            n = s[s.신규개업 == 1]
            cells.append(f"{1 - s.survived.mean():.1%} / {len(n):,} / {1 - n.survived.mean():.1%} / {(n.survived == 0).sum()}")
        lines.append(f"| {split} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "## 4. 주의",
        "",
        "- **test 신규 미용실 이상치**: 202412 신규 미용실이 1,010건으로 다른 해(450~560건)의 약 2배이고,",
        "  1년 내 폐업률이 55.9%다. ID 재등록 누락은 아니다 (폐업 565건 중 202606에 같은 상호·주소로",
        "  재등장한 것은 12건). 같은 도로명주소에 상호가 다른 미용실이 여러 개 있는 경우가 많아",
        "  공유미용실(부스 임대)이거나 원본 수집 방식 변화로 추정된다. 원인 미확정.",
        "- **val 신규 수**: 202312 원본이 약 5% 누락돼 있어, 202312에 처음 나타나야 할 점포 일부가 빠졌다.",
        "  반대로 202412에는 202312 누락분이 \"새 번호\"처럼 보여 발행공백 복귀(5,041건)로 걸러냈다.",
        "- 신규 여부 자체는 T-1·T-2·T 스냅샷만 쓰므로 누수가 없다. parquet의 `신규개업` 컬럼으로 제공한다.",
    ]
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"-> {REPORT_PATH}")


if __name__ == "__main__":
    main()
