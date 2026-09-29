"""
부산 상가업소정보 스냅샷 쌍을 비교해 생존/폐업 라벨을 만든다.

PRD 8.1 연도 기준 분할에 맞춰 생성한다:
  학습(추가): 2020-12 -> 2021-12, 2021-12 -> 2022-12  (코로나 기간이라 폐업 양상이 다를 수 있음)
  학습: 2022-12 관측 -> 2023-12 생존
  검증: 2023-12 관측 -> 2024-12 생존
  테스트: 2024-12 관측 -> 2025-12 생존

1차 판정: 기준시점 상가업소번호가 비교시점에도 있으면 생존, 없으면 폐업.

2차 보정 (PRD 7.2 "부재 != 폐업"): 번호가 사라진 점포 중 같은 가게가 새 번호로 다시 등록된 경우를
생존으로 되돌린다. 2022->2023 실측에서 4업종 "폐업"의 약 22%가 같은 자리·같은 상호로 번호만
바뀐 경우였다. 비교시점에 새로 생긴 번호(기준시점에 없던 번호) 중 반경 50m 안에서 다음 중 하나면
같은 가게로 본다:
  - 정규화 상호 유사도 >= 0.8                    (수작업 검수 100건 중 98건 정확)
  - 한쪽 상호가 다른 쪽의 접두어이고, 도로명주소와 업종 대분류가 같음
    ("컴포즈" -> "컴포즈커피", "60계" -> "60계부산" 같은 표기 변경)
이미 있던 번호와는 비교하지 않는다. 옆 건물의 같은 브랜드 다른 지점이 폐업 점포를 "살려내는"
오매칭을 막기 위해서다.

3차 보정 (원본 발행 공백): 202212->202312 쌍에서 "폐업" 27,980건 중 4,867건(17.4%)이 상호·행정동·
업종이 완전히 같은 채로 상가업소번호 그대로 202412에 재등장한다. 다른 쌍(202012->202112 등)은
같은 방식으로 확인해도 0~1%만 재등장해 202312 원본 발행분 자체가 일부 누락됐던 것으로 보인다
(202312 전체 행수 152,326건은 앞뒤 분기 160,678/161,440건보다 5% 적다). 비교시점에 없어진 번호가
그다음 분기(비교시점+1) 원본에 그대로(같은 번호로) 다시 나타나면 발행 공백으로 보고 생존으로
되돌린다. 2차 보정과 달리 상호 유사도가 아니라 번호 자체가 같아야 하므로 오매칭 여지가 없다.

입력: data/raw/상가(상권)정보_부산_{기준시점}.csv, {비교시점+1}.csv
출력: data/processed/sangga_labeled_{기준시점}_{비교시점}.csv
      survived, 라벨보정(비어 있음 | ID재등록 | 발행공백), 매칭상가업소번호, 매칭거리m
"""
import csv
import re
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
from pyproj import Transformer
from scipy.spatial import cKDTree

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "processed"
OUT_DIR.mkdir(parents=True, exist_ok=True)

RAW_NAME_TEMPLATE = "상가(상권)정보_부산_{period}.csv"

PAIRS = [
    ("202012", "202112"),  # 학습(추가): 2020 관측 -> 2021 생존
    ("202112", "202212"),  # 학습(추가): 2021 관측 -> 2022 생존
    ("202212", "202312"),  # 학습: 2022 관측 -> 2023 생존
    ("202312", "202412"),  # 검증: 2023 관측 -> 2024 생존
    ("202412", "202512"),  # 테스트: 2024 관측 -> 2025 생존
]

# 비교시점 바로 다음 분기. 3차 보정(발행 공백 확인)에서만 쓴다.
AFTER_COMPARE = {
    "202112": "202212",
    "202212": "202312",
    "202312": "202412",
    "202412": "202512",
    "202512": "202606",
}

KEEP_COLUMNS = [
    "상가업소번호", "상호명", "지점명",
    "상권업종대분류명", "상권업종중분류명", "상권업종소분류명",
    "시군구명", "행정동명", "법정동명",
    "도로명주소", "경도", "위도",
]
LABEL_COLUMNS = ["survived", "라벨보정", "매칭상가업소번호", "매칭거리m"]

MATCH_RADIUS_M = 50
NAME_SIMILARITY = 0.8

_transformer = Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)

# PRD 7.3.1 (4)에서 확인된 한글<->영문 표기 4건
ALIAS_MAP = {
    "CU": "씨유",
    "GS25": "지에스25",
    "BBQ": "비비큐",
    "BHC": "비에이치씨",
}
_SPECIAL_CHARS_RE = re.compile(r"[^0-9A-Z가-힣一-鿿]")


def normalize_name(raw_name):
    # 원본에 전각 문자가 섞여 있음 ("GS２５초량일신")
    name = unicodedata.normalize("NFKC", raw_name).strip().upper()
    for eng, kor in ALIAS_MAP.items():
        name = name.replace(eng, kor)
    return _SPECIAL_CHARS_RE.sub("", name)


def load_rows(period):
    path = RAW_DIR / RAW_NAME_TEMPLATE.format(period=period)
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def to_xy(rows):
    xs, ys = _transformer.transform([float(r["경도"]) for r in rows], [float(r["위도"]) for r in rows])
    return np.column_stack([xs, ys])


def is_same_store(closed, candidate):
    n0, n1 = normalize_name(closed["상호명"]), normalize_name(candidate["상호명"])
    if not n0 or not n1:
        return False
    if SequenceMatcher(None, n0, n1).ratio() >= NAME_SIMILARITY:
        return True
    short, long_ = sorted([n0, n1], key=len)
    return (
        len(short) >= 2
        and long_.startswith(short)
        and closed["도로명주소"] == candidate["도로명주소"]
        and closed["상권업종대분류명"] == candidate["상권업종대분류명"]
    )


def find_reregistered(closed_rows, new_rows):
    """폐업으로 보이는 점포 -> (새 번호 점포, 거리m). 같은 가게 후보가 여럿이면 가장 가까운 것."""
    if not closed_rows or not new_rows:
        return {}
    new_xy = to_xy(new_rows)
    tree = cKDTree(new_xy)
    closed_xy = to_xy(closed_rows)
    matches = {}
    for row, point, neighbors in zip(closed_rows, closed_xy, tree.query_ball_point(closed_xy, MATCH_RADIUS_M)):
        best = None
        for j in neighbors:
            if is_same_store(row, new_rows[j]):
                dist = float(np.hypot(*(point - new_xy[j])))
                if best is None or dist < best[1]:
                    best = (new_rows[j], dist)
        if best:
            matches[row["상가업소번호"]] = best
    return matches


def load_ids(period):
    path = RAW_DIR / RAW_NAME_TEMPLATE.format(period=period)
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {row["상가업소번호"] for row in csv.DictReader(f)}


def build_pair(base_period, compare_period):
    base_rows = load_rows(base_period)
    compare_rows = load_rows(compare_period)
    base_ids = {r["상가업소번호"] for r in base_rows}
    compare_ids = {r["상가업소번호"] for r in compare_rows}

    closed_rows = [r for r in base_rows if r["상가업소번호"] not in compare_ids]
    new_rows = [r for r in compare_rows if r["상가업소번호"] not in base_ids]
    reregistered = find_reregistered(closed_rows, new_rows)

    after_period = AFTER_COMPARE[compare_period]
    after_ids = load_ids(after_period)
    gap_filled = {
        r["상가업소번호"] for r in closed_rows
        if r["상가업소번호"] not in reregistered and r["상가업소번호"] in after_ids
    }

    out_path = OUT_DIR / f"sangga_labeled_{base_period}_{compare_period}.csv"
    cat_total = defaultdict(int)
    cat_closed = defaultdict(int)
    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=KEEP_COLUMNS + LABEL_COLUMNS)
        writer.writeheader()
        for row in base_rows:
            out_row = {col: row.get(col, "") for col in KEEP_COLUMNS}
            sid = row["상가업소번호"]
            if sid in compare_ids:
                out_row.update(survived=1, 라벨보정="", 매칭상가업소번호="", 매칭거리m="")
            elif sid in reregistered:
                match, dist = reregistered[sid]
                out_row.update(survived=1, 라벨보정="ID재등록",
                               매칭상가업소번호=match["상가업소번호"], 매칭거리m=f"{dist:.0f}")
            elif sid in gap_filled:
                out_row.update(survived=1, 라벨보정="발행공백", 매칭상가업소번호=sid, 매칭거리m="0")
            else:
                out_row.update(survived=0, 라벨보정="", 매칭상가업소번호="", 매칭거리m="")
            writer.writerow(out_row)
            cat = row["상권업종대분류명"]
            cat_total[cat] += 1
            cat_closed[cat] += 1 - out_row["survived"]

    total = len(base_rows)
    closed = sum(cat_closed.values())
    print(f"[{base_period} -> {compare_period}] 총 {total}건 라벨링 완료 -> {out_path}")
    print(f"  번호 소멸 {len(closed_rows)}건 중 ID재등록으로 생존 보정 {len(reregistered)}건 "
          f"({len(reregistered)/len(closed_rows):.1%}), {after_period} 재등장(발행공백)으로 생존 보정 "
          f"{len(gap_filled)}건 ({len(gap_filled)/len(closed_rows):.1%})")
    print(f"  최종 생존 {total - closed}건 ({(total - closed)/total:.1%}) / 폐업 {closed}건 ({closed/total:.1%})")
    rates = sorted(
        ((cat, cat_closed[cat] / cat_total[cat], cat_total[cat]) for cat in cat_total if cat_total[cat] >= 500),
        key=lambda x: -x[1],
    )
    print("  [업종대분류별 폐업률 상위 5]")
    for cat, rate, n in rates[:5]:
        print(f"    {cat}: {rate:.1%} (표본 {n}건)")
    print()


def main():
    for base_period, compare_period in PAIRS:
        build_pair(base_period, compare_period)


if __name__ == "__main__":
    main()
