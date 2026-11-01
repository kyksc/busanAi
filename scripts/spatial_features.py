"""
반경 300m 경쟁 피처를 계산해 4업종 필터셋에 붙인다 (PRD 7.3 "경쟁" 그룹).

전체점포수 / 동종업종수 계산은 기준시점의 "전체 업종" 스냅샷을 모집단으로 써야 한다
(4업종만 봐서는 경쟁 밀도를 알 수 없다). 좌표는 PRD 7.4 규칙대로 EPSG:5179로
변환한 뒤 유클리드 거리로 반경 질의를 수행한다 (대량 반경 연산이라 KD-tree 사용).

입력: data/raw/상가(상권)정보_부산_{기준}.csv        (전체 업종, 기준시점 전수)
      data/interim/sangga_4industries_{기준}_{비교}.csv (라벨링 + 4업종 필터셋)
출력: data/interim/sangga_4industries_spatial_{기준}_{비교}.csv
      추가 컬럼: 반경300m_전체점포수, 반경300m_동종업종수, 반경300m_밀도
      (자기 자신은 반경 질의에서 제외한다)

같은 가게가 번호 여러 개로 중복 등록된 경우(build_labels 4차 보정)는 한 가게로 센다.
"""
import csv
import os
from pathlib import Path

import numpy as np
from pyproj import Transformer
from scipy.spatial import cKDTree

from build_labels import PAIRS, duplicate_group_ids, load_rows
_SUF = ("" if os.environ.get("CITY", "부산") == "부산" else "_seoul") + ("_q" if os.environ.get("QUARTERLY") else "")

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
INTERIM_DIR = Path(__file__).resolve().parent.parent / "data" / ("interim" + _SUF)

CITY = os.environ.get("CITY", "부산")
RAW_NAME_TEMPLATE = "상가(상권)정보_" + CITY + "_{period}.csv"
RADIUS_M = 300

_transformer = Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)


def load_population(period):
    """기준시점 전체 업종 스냅샷을 로드하고 EPSG:5179 좌표와 중복 묶음 id를 붙인다."""
    rows = load_rows(period)
    ids = [r["상가업소번호"] for r in rows]
    subcats = np.array([r["상권업종소분류명"] for r in rows])
    xs, ys = _transformer.transform([float(r["경도"]) for r in rows], [float(r["위도"]) for r in rows])
    return ids, subcats, np.column_stack([xs, ys]), np.array(duplicate_group_ids(rows))


def build_pair(base_period, compare_period):
    ids, subcats, coords, gids = load_population(base_period)
    id_to_idx = {sid: i for i, sid in enumerate(ids)}
    tree = cKDTree(coords)

    in_path = INTERIM_DIR / f"sangga_4industries_{base_period}_{compare_period}.csv"
    out_path = INTERIM_DIR / f"sangga_4industries_spatial_{base_period}_{compare_period}.csv"

    with open(in_path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames + ["반경300m_전체점포수", "반경300m_동종업종수", "반경300m_밀도"]
        rows = list(reader)

    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            idx = id_to_idx[row["상가업소번호"]]
            neighbor_idxs = [i for i in tree.query_ball_point(coords[idx], r=RADIUS_M) if gids[i] != gids[idx]]

            total_count = len(set(gids[neighbor_idxs])) if neighbor_idxs else 0
            my_subcat = row["상권업종소분류명"]
            same_count = len({gids[i] for i in neighbor_idxs if subcats[i] == my_subcat})
            density = same_count / total_count if total_count > 0 else 0.0

            row["반경300m_전체점포수"] = total_count
            row["반경300m_동종업종수"] = same_count
            row["반경300m_밀도"] = f"{density:.4f}"
            writer.writerow(row)

    print(f"[{base_period} -> {compare_period}] {len(rows)}건 공간 피처 결합 완료 -> {out_path}")


def main():
    for base_period, compare_period in PAIRS:
        build_pair(base_period, compare_period)


if __name__ == "__main__":
    main()
