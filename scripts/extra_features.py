"""
추가 피처 1단계 (PRD 7.3.2 ①, 기존 상가 원본에서 파생). 핵심 16개와 별도로 v2.1 이후 실험용.

  반경300m_앵커점포수  T 스냅샷에서 반경 300m 안의 앵커 브랜드 점포 수 (자기 자신 제외)
  최근접앵커거리       가장 가까운 앵커 브랜드 점포까지 거리(m)
  반경300m_병의원수    보건의료 > 의원·병원
  반경300m_학원수      교육 > 일반 교육·기타 교육
  1층여부              층정보 "1" -> 1, 다른 층(지하 포함) -> 0, 비어 있으면 결측 (4업종 40~48% 결측)

앵커 브랜드 선정: PRD 예시인 스타벅스는 원본에 2023-12까지 0~3건뿐이다가 2024-12에 136건이
한꺼번에 등록된다 (직영점이 그전 원본에 빠져 있던 것으로 보임). 그대로 쓰면 test에만 값이 생기는
가짜 신호가 되므로 제외했다. 맥도날드(2022 135 -> 2024 45건), 올리브영, 다이소도 연도별 편차가
크거나 부산 실제 매장 수보다 훨씬 적어 제외했다. 2020~2024 건수가 안정적인 브랜드만 쓴다.

시점 규칙: 모두 T 스냅샷만 사용한다 (누수 없음).

입력: data/raw/상가(상권)정보_부산_{T}.csv (전체 업종)
      data/interim/sangga_4industries_access_{T}_{비교}.csv
출력: data/interim/sangga_4industries_extra_{T}_{비교}.csv
"""
import csv
from pathlib import Path

import numpy as np
from pyproj import Transformer
from scipy.spatial import cKDTree

from build_labels import PAIRS, duplicate_group_ids, normalize_name

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
INTERIM_DIR = Path(__file__).resolve().parent.parent / "data" / "interim"

RADIUS_M = 300
ANCHOR_BRANDS = ("파리바게뜨", "투썸플레이스", "롯데리아")
CLINIC = ("보건의료", {"의원", "병원"})
ACADEMY = ("교육", {"일반 교육", "기타 교육"})
NEW_COLS = ["반경300m_앵커점포수", "최근접앵커거리", "반경300m_병의원수", "반경300m_학원수", "1층여부"]

_transformer = Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)


def to_xy(rows):
    xs, ys = _transformer.transform([float(r["경도"]) for r in rows], [float(r["위도"]) for r in rows])
    return np.column_stack([xs, ys])


def load_snapshot(period):
    with open(RAW_DIR / f"상가(상권)정보_부산_{period}.csv", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def in_category(row, category):
    major, middles = category
    return row["상권업종대분류명"] == major and row["상권업종중분류명"].strip() in middles


def floor_flag(value):
    value = value.strip()
    if not value:
        return ""
    return 1 if value == "1" else 0


def build_pair(base_period, compare_period):
    snapshot = load_snapshot(base_period)
    by_id = {r["상가업소번호"]: r for r in snapshot}
    # 중복 등록된 가게는 한 번만 센다. 대상 점포 자신이 중복 묶음의 다른 번호로 남아 있으면
    # 아래 자기 제외가 안 되므로, 대상 점포가 속한 묶음 id로 비교한다.
    gid_by_id = dict(zip(by_id, duplicate_group_ids(snapshot)))
    seen = set()
    unique = []
    for r in snapshot:
        if gid_by_id[r["상가업소번호"]] not in seen:
            seen.add(gid_by_id[r["상가업소번호"]])
            unique.append(r)
    snapshot = unique
    groups = {
        "anchor": [r for r in snapshot if normalize_name(r["상호명"]).startswith(ANCHOR_BRANDS)],
        "clinic": [r for r in snapshot if in_category(r, CLINIC)],
        "academy": [r for r in snapshot if in_category(r, ACADEMY)],
    }
    trees = {k: (cKDTree(to_xy(v)), {gid_by_id[r["상가업소번호"]] for r in v}) for k, v in groups.items()}

    in_path = INTERIM_DIR / f"sangga_4industries_access_{base_period}_{compare_period}.csv"
    out_path = INTERIM_DIR / f"sangga_4industries_extra_{base_period}_{compare_period}.csv"
    with open(in_path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames + NEW_COLS
        rows = list(reader)

    points = to_xy(rows)

    def count_within(key):
        tree, ids = trees[key]
        counts = np.array([len(n) for n in tree.query_ball_point(points, RADIUS_M)])
        # 자기 자신이 그 그룹이면 제외 (4업종 중 앵커 브랜드는 투썸플레이스 카페)
        return counts - np.array([gid_by_id[r["상가업소번호"]] in ids for r in rows], dtype=int)

    anchor_n, clinic_n, academy_n = count_within("anchor"), count_within("clinic"), count_within("academy")
    anchor_tree, anchor_ids = trees["anchor"]
    dists, idxs = anchor_tree.query(points, k=2)
    anchor_list = groups["anchor"]

    for i, row in enumerate(rows):
        own_gid = gid_by_id[row["상가업소번호"]]
        own = own_gid in anchor_ids and gid_by_id[anchor_list[idxs[i][0]]["상가업소번호"]] == own_gid
        row["반경300m_앵커점포수"] = anchor_n[i]
        row["최근접앵커거리"] = f"{dists[i][1] if own else dists[i][0]:.1f}"
        row["반경300m_병의원수"] = clinic_n[i]
        row["반경300m_학원수"] = academy_n[i]
        row["1층여부"] = floor_flag(by_id[row["상가업소번호"]]["층정보"])

    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    floor_known = [r["1층여부"] for r in rows if r["1층여부"] != ""]
    print(f"[T={base_period}] 추가 피처 결합 -> {out_path.name}")
    print(f"  원본 전체: 앵커 {len(groups['anchor'])} / 병의원 {len(groups['clinic'])} / 학원 {len(groups['academy'])}")
    print(f"  4업종 중앙값: 앵커수 {np.median(anchor_n):.0f}, 앵커거리 {np.median(dists[:, 0]):.0f}m, "
          f"병의원 {np.median(clinic_n):.0f}, 학원 {np.median(academy_n):.0f}")
    print(f"  1층여부: 결측 {1 - len(floor_known) / len(rows):.1%}, 알려진 것 중 1층 {np.mean(floor_known):.1%}")
    print()


def main():
    for base_period, compare_period in PAIRS:
        build_pair(base_period, compare_period)


if __name__ == "__main__":
    main()
