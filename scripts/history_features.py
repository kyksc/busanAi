"""
과거 폐업 이력 피처 ("그 자리에서 가게가 자주 바뀌었나"). 추가 수집 없이 상가 스냅샷에서 만든다.

  주소_과거1년_폐업수          T-1에 같은 도로명주소에 있다가 T 전에 폐업한 가게 수 (전 업종)
  반경50m_과거1년_폐업수       반경 50m 안에서 T-1 -> T 사이 폐업한 가게 수 (전 업종)
  반경300m_동종_과거1년_폐업률  반경 300m 안 같은 업종(소분류) 가게 중 T-1 -> T 사이 폐업한 비율
  주소_과거1년_폐업률          T-1에 같은 주소에 있던 가게 중 폐업한 비율 (T-1에 그 주소에 가게가 없었으면 결측)
  반경50m_과거1년_폐업률       T-1에 반경 50m 안에 있던 가게 중 폐업한 비율
  (폐업 "수"는 점포가 많은 건물·번화가일수록 커져 밀도 피처와 겹친다. 비율은 그 효과를 뺀 것)

과거 폐업 판정 (T 이하 스냅샷만 사용, 누수 없음):
  T-1에 있고 T에 없는 번호 중
  - ID 재등록(T에 새 번호로 다시 등록, build_labels 2차 보정과 같은 매칭)은 폐업 아님
  - 중복 등록 묶음(build_labels 4차 보정)은 묶음 전체가 사라져야 폐업 1건
  발행 공백(3차 보정)은 T+1을 봐야 알 수 있어 반영하지 않는다. 그래서 T=2023-12(val)은
  2023-12 원본 누락(약 5%) 때문에 과거 폐업이 부풀려진다 -> 모델 쪽 연도 내 백분위 변환 권장.

입력: data/raw/상가(상권)정보_부산_{T-1, T}.csv (전 업종)
      data/interim/sangga_4industries_extra_{T}_{비교}.csv
출력: data/interim/sangga_4industries_history_{T}_{비교}.csv
"""
import csv
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from build_labels import PAIRS, PREV_PERIOD, find_duplicate_groups, find_reregistered, load_rows, to_xy

INTERIM_DIR = Path(__file__).resolve().parent.parent / "data" / "interim"
NEW_COLS = ["주소_과거1년_폐업수", "반경50m_과거1년_폐업수", "반경300m_동종_과거1년_폐업률",
            "주소_과거1년_폐업률", "반경50m_과거1년_폐업률"]


def past_closures(prev_period, period):
    """T-1 -> T 사이 폐업한 가게 (중복 묶음은 대표 1건) 행 목록과, 비교 모집단(T-1 가게, 대표 1건) 행 목록."""
    prev_rows, curr_rows = load_rows(prev_period), load_rows(period)
    prev_ids = {r["상가업소번호"] for r in prev_rows}
    curr_ids = {r["상가업소번호"] for r in curr_rows}
    vanished = [r for r in prev_rows if r["상가업소번호"] not in curr_ids]
    appeared = [r for r in curr_rows if r["상가업소번호"] not in prev_ids]
    reregistered = set(find_reregistered(vanished, appeared))
    alive = curr_ids | reregistered

    closed_idx = {i for i, r in enumerate(prev_rows) if r["상가업소번호"] not in alive}
    keep = set(range(len(prev_rows)))
    for group in find_duplicate_groups(prev_rows):
        head, rest = group[0], group[1:]
        keep.difference_update(rest)
        if any(i not in closed_idx for i in group):
            closed_idx.discard(head)
    base = [prev_rows[i] for i in sorted(keep)]
    closed = [prev_rows[i] for i in sorted(keep & closed_idx)]
    return base, closed, len(vanished), len(reregistered)


def build_pair(base_period, compare_period):
    prev_period = PREV_PERIOD[base_period]
    base, closed, n_vanished, n_rereg = past_closures(prev_period, base_period)

    in_path = INTERIM_DIR / f"sangga_4industries_extra_{base_period}_{compare_period}.csv"
    out_path = INTERIM_DIR / f"sangga_4industries_history_{base_period}_{compare_period}.csv"
    with open(in_path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames + NEW_COLS
        rows = list(reader)

    closed_by_addr = Counter(r["도로명주소"] for r in closed)
    base_by_addr = Counter(r["도로명주소"] for r in base)
    closed_tree = cKDTree(to_xy(closed))
    base_tree = cKDTree(to_xy(base))
    closed_sub = np.array([r["상권업종소분류명"] for r in closed])
    base_sub = np.array([r["상권업종소분류명"] for r in base])

    points = to_xy(rows)
    near50 = closed_tree.query_ball_point(points, 50)
    base50 = base_tree.query_ball_point(points, 50, return_length=True)
    closed300 = closed_tree.query_ball_point(points, 300)
    base300 = base_tree.query_ball_point(points, 300)

    for i, row in enumerate(rows):
        sub = row["상권업종소분류명"]
        n_closed = int(np.sum(closed_sub[closed300[i]] == sub)) if closed300[i] else 0
        n_base = int(np.sum(base_sub[base300[i]] == sub)) if base300[i] else 0
        row["주소_과거1년_폐업수"] = closed_by_addr.get(row["도로명주소"], 0)
        row["반경50m_과거1년_폐업수"] = len(near50[i])
        row["반경300m_동종_과거1년_폐업률"] = f"{n_closed / n_base:.4f}" if n_base else ""
        n_addr = base_by_addr.get(row["도로명주소"], 0)
        row["주소_과거1년_폐업률"] = f"{row['주소_과거1년_폐업수'] / n_addr:.4f}" if n_addr else ""
        row["반경50m_과거1년_폐업률"] = f"{len(near50[i]) / base50[i]:.4f}" if base50[i] else ""

    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    addr = np.array([r["주소_과거1년_폐업수"] for r in rows])
    rate = np.array([float(r["반경300m_동종_과거1년_폐업률"] or "nan") for r in rows])
    print(f"[T={base_period}] {prev_period} -> {base_period} 사라진 번호 {n_vanished}, 재등록 {n_rereg}, "
          f"과거 폐업(중복 통합) {len(closed)} / 비교 모집단 {len(base)} -> {out_path.name}")
    print(f"  4업종 평균: 주소 폐업수 {addr.mean():.2f}, 반경50m {np.mean([len(n) for n in near50]):.2f}, "
          f"동종 폐업률 {np.nanmean(rate):.3f}")
    print()


def main():
    for base_period, compare_period in PAIRS:
        build_pair(base_period, compare_period)


if __name__ == "__main__":
    main()
