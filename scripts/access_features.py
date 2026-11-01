"""
접근성 피처 3종 (PRD 7.3 "접근성" 그룹).

  최근접역거리  가장 가까운 도시철도역까지 직선거리(m). EPSG:5179 변환 후 KD-tree (PRD 7.4).
  역이용객수    그 최근접역의 T 연도 연간 승차+하차 인원 (PRD 7.3: "T 연도 이전 연간값").
                부산교통공사(1~4호선) 역만 실적이 있어서, 최근접역이 동해선·부산김해경전철이면
                결측(빈 값)으로 둔다. 환승역은 호선별 실적을 합산한다.
  대로변여부    점포 주소의 도로명이 "○○대로"이면 1.
                도로명주소법 시행령상 "대로"는 폭 40m 이상 또는 왕복 8차로 이상 도로에만 붙는다.
                "중앙대로361번길"처럼 대로에서 갈라진 골목은 "길"로 끝나므로 0이 된다.
                (PRD 7.1의 "도로명주소 도로구간" 방식. 코너 점포가 옆길 주소를 쓰는 경우는 놓친다.)

입력: data/raw/도시철도역사정보_표준데이터.csv        (전국 역 좌표)
      data/raw/부산교통공사_역별수송실적_{T}31.csv   (CP949)
      data/interim/sangga_4industries_pop_{T}_{비교}.csv
출력: data/interim/sangga_4industries_access_{T}_{비교}.csv
"""
import csv
import re
from collections import defaultdict
from pathlib import Path

import numpy as np
from pyproj import Transformer
from scipy.spatial import cKDTree

from build_labels import PAIRS

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
INTERIM_DIR = Path(__file__).resolve().parent.parent / "data" / "interim"

STATION_PATH = RAW_DIR / "도시철도역사정보_표준데이터.csv"
RIDERSHIP_TEMPLATE = "부산교통공사_역별수송실적_{period}31.csv"

# 부산 및 인접(양산·김해) 역만 남기는 범위. 최근접 계산이라 약간 넉넉하게 잡는다.
LAT_RANGE = (34.85, 35.45)
LON_RANGE = (128.75, 129.35)

_transformer = Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)
_PAREN_RE = re.compile(r"\(.*?\)")
_ROAD_RE = re.compile(r"(\S+(?:로|길))\s+\d")

# 표준데이터(좌표)와 수송실적의 역명이 다른 경우. 실측으로 확인한 것만 넣는다.
STATION_ALIASES = {
    "경성대부경대": "경성부경대",
    "시립미술관": "벡스코",  # 2호선 205번 역명 변경
}


def normalize_station(name):
    name = _PAREN_RE.sub("", name).replace("·", "").replace(" ", "").strip()
    name = name.removesuffix("역")
    return STATION_ALIASES.get(name, name)


def load_stations():
    """역 좌표를 중복 제거해 로드한다 (같은 역을 여러 기관이 등록한 경우가 있다)."""
    seen = set()
    names, xs, ys = [], [], []
    with open(STATION_PATH, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            try:
                lat, lon = float(row["역위도"]), float(row["역경도"])
            except (TypeError, ValueError):
                continue
            if not (LAT_RANGE[0] <= lat <= LAT_RANGE[1] and LON_RANGE[0] <= lon <= LON_RANGE[1]):
                continue
            name = normalize_station(row["역사명"])
            key = (name, round(lat, 4), round(lon, 4))
            if key in seen:
                continue
            seen.add(key)
            x, y = _transformer.transform(lon, lat)
            names.append(name)
            xs.append(x)
            ys.append(y)
    return names, np.column_stack([xs, ys])


def load_ridership(period):
    """역명 -> 연간 승차+하차 합계 (환승역은 호선 합산)."""
    path = RAW_DIR / RIDERSHIP_TEMPLATE.format(period=period)
    totals = defaultdict(int)
    with open(path, encoding="cp949", newline="") as f:
        for row in csv.DictReader(f):
            name = normalize_station(row["역명"])
            totals[name] += int(row["승차(명)"].replace(",", "")) + int(row["하차(명)"].replace(",", ""))
    return totals


def is_daero(road_address):
    match = _ROAD_RE.search(road_address)
    return 1 if match and match.group(1).endswith("대로") else 0


def build_pair(base_period, compare_period, station_names, station_coords, tree):
    ridership = load_ridership(base_period)

    in_path = INTERIM_DIR / f"sangga_4industries_pop_{base_period}_{compare_period}.csv"
    out_path = INTERIM_DIR / f"sangga_4industries_access_{base_period}_{compare_period}.csv"
    new_cols = ["최근접역명", "최근접역거리", "역이용객수", "대로변여부"]

    with open(in_path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames + new_cols
        rows = list(reader)

    lonlat = np.array([(float(r["경도"]), float(r["위도"])) for r in rows])
    xs, ys = _transformer.transform(lonlat[:, 0], lonlat[:, 1])
    dists, idxs = tree.query(np.column_stack([xs, ys]), k=1)

    no_ridership = 0
    for row, dist, idx in zip(rows, dists, idxs):
        name = station_names[idx]
        row["최근접역명"] = name
        row["최근접역거리"] = f"{dist:.1f}"
        if name in ridership:
            row["역이용객수"] = ridership[name]
        else:
            row["역이용객수"] = ""
            no_ridership += 1
        row["대로변여부"] = is_daero(row["도로명주소"])

    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    daero = sum(r["대로변여부"] for r in rows)
    print(f"[T={base_period}] 접근성 피처 결합 완료 -> {out_path}")
    print(f"  최근접역거리 중앙값 {np.median(dists):.0f}m / 대로변 {daero}건 ({daero/len(rows):.1%})")
    print(f"  역이용객수 결측(최근접역이 부산교통공사 외 노선) {no_ridership}건 ({no_ridership/len(rows):.1%})")
    unmatched = sorted({station_names[i] for i in set(idxs)} - set(ridership))
    print(f"  실적 없는 최근접역 {len(unmatched)}개: {unmatched}")
    print()


def main():
    station_names, station_coords = load_stations()
    tree = cKDTree(station_coords)
    print(f"역 {len(station_names)}개 로드 (부산·인접 범위, 중복 제거)\n")
    for base_period, compare_period in PAIRS:
        build_pair(base_period, compare_period, station_names, station_coords, tree)


if __name__ == "__main__":
    main()
