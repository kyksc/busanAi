"""
상권 임대료 피처. 한국부동산원 임대동향조사 "지역별 임대료 - 소규모 상가"(천원/㎡, 2024년 3분기~2026년 2분기)의
부산 상권 20곳을 점포에 연결한다.

상권은 읍면동 경계가 없어서 상권 중심 좌표를 정하고(대부분 해당 지하철역 위치, 역이 없는 남항동·송정해수욕장은
대략의 좌표), 점포에서 가까운 상권의 임대료를 쓴다. "현대백화점주변"은 위치가 불분명해 제외했다.

  임대료_최근접상권    가장 가까운 상권의 2024Q3 소규모 상가 임대료(천원/㎡)
  최근접상권거리      그 상권 중심까지 거리(m). 멀수록 상권 밖(외곽)이다
  임대료_가중평균      반경 3km 안 상권들의 임대료를 거리 역제곱으로 가중 평균 (없으면 부산 전체값)
  임대료_상대         임대료_가중평균 / 부산 전체 임대료
  임대료_변화율        가장 가까운 상권의 2024Q3 -> 2026Q2 변화율
  일임대료_추정        임대료_가중평균 x 인허가_시설면적 x 1000 / 30 (원/일, 면적이 있는 점포만)
  매출_대_임대료       동업종_점포당일매출 / 일임대료_추정 (임대료 부담, 클수록 여유)

한계: 임대료는 2024Q3 이후 값뿐이라 모든 시점 T(2020~2024)에 같은 값을 쓴다 (미래 정보 혼입, 공시지가·유동 피처와 같은
성격). 상권 단위라 같은 상권 안 점포는 모두 같은 값이고, 상권 중심 좌표는 근사치다.

입력: data/raw/임대동향 지역별 임대료(2024년3분기~)_소규모 상가.csv (CP949), data/interim/..._hourly_{T}_{비교}.csv
출력: data/interim/sangga_4industries_rent_{T}_{비교}.csv
"""
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.spatial import cKDTree

import access_features as acc
from build_labels import PAIRS, to_xy

ROOT = Path(__file__).resolve().parent.parent
RENT_PATH = ROOT / "data" / "raw" / "임대동향 지역별 임대료(2024년3분기~)_소규모 상가.csv"
INTERIM_DIR = ROOT / "data" / "interim"
RADIUS_M = 3000
MIN_DIST_M = 100

# 상권 -> 중심 (역 이름 또는 (위도, 경도))
CENTERS = {
    "개금역": "개금", "경성대/부경대": "경성부경대", "광안리": "광안", "구서동/금정구청": "구서", "남포동": "남포",
    "남항동": (35.0925, 129.0365), "덕천역": "덕천", "동래역": "동래", "부산대학앞": "부산대", "부산역": "부산",
    "부전시장": "부전", "사상역": "사상", "사직야구장": "종합운동장", "서면/전포": "서면",
    "송정해수욕장": (35.1787, 129.1997), "수영역": "수영", "연산로터리": "연산", "온천장": "온천장",
    "하단역": "하단", "해운대": "해운대",
}
NEW_COLS = ["임대료_최근접상권", "최근접상권거리", "임대료_가중평균", "임대료_상대", "임대료_변화율", "일임대료_추정", "매출_대_임대료"]


def rent_table():
    d = pd.read_csv(RENT_PATH, dtype=str, encoding="cp949", header=None, skiprows=3)
    d.columns = ["No", "시도", "중분류", "소분류"] + [f"q{i}" for i in range(8)]
    d = d[d["시도"] == "부산"].copy()
    for c in ["q0", "q7"]:
        d[c] = pd.to_numeric(d[c])
    busan = float(d[d["소분류"] == "부산"]["q0"].iloc[0])
    return d.set_index("소분류"), busan


def center_coords():
    names, coords = acc.load_stations()
    by_name = {}
    for n, xy in zip(names, coords):
        by_name.setdefault(n, xy)
    to_5179 = Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)
    out = {}
    for region, ref in CENTERS.items():
        if isinstance(ref, str):
            out[region] = tuple(by_name[ref])
        else:
            out[region] = to_5179.transform(ref[1], ref[0])
    return out


def build_pair(base_period, compare_period, rent, busan, centers):
    in_path = INTERIM_DIR / f"sangga_4industries_hourly_{base_period}_{compare_period}.csv"
    out_path = INTERIM_DIR / f"sangga_4industries_rent_{base_period}_{compare_period}.csv"
    df = pd.read_csv(in_path, dtype=str, encoding="utf-8-sig", keep_default_na=False)
    pts = to_xy(df.to_dict("records"))

    regions = list(centers)
    cxy = np.array([centers[r] for r in regions])
    level = np.array([rent.loc[r, "q0"] for r in regions])
    change = np.array([rent.loc[r, "q7"] / rent.loc[r, "q0"] - 1 for r in regions])

    dist, idx = cKDTree(cxy).query(pts, k=1)
    df["임대료_최근접상권"], df["최근접상권거리"], df["임대료_변화율"] = level[idx], dist, change[idx]

    weighted = np.full(len(df), busan)
    for i, within in enumerate(cKDTree(cxy).query_ball_point(pts, RADIUS_M)):
        if within:
            d = np.maximum(np.hypot(*(cxy[within] - pts[i]).T), MIN_DIST_M)
            w = 1.0 / d ** 2
            weighted[i] = float((w * level[within]).sum() / w.sum())
    df["임대료_가중평균"], df["임대료_상대"] = weighted, weighted / busan
    area = pd.to_numeric(df["인허가_시설면적"].replace("", pd.NA))
    daily = weighted * area * 1000 / 30
    sales = pd.to_numeric(df["동업종_점포당일매출"].replace("", pd.NA))
    df["일임대료_추정"], df["매출_대_임대료"] = daily, sales / daily

    for col in NEW_COLS:
        df[col] = df[col].map(lambda v: "" if pd.isna(v) else f"{float(v):.6g}")
    df.to_csv(out_path, index=False, encoding="utf-8-sig")
    print(f"[T={base_period}] 최근접 상권 거리 중앙값 {np.median(dist):.0f}m, 3km 안 상권 있음 {np.mean(dist <= RADIUS_M):.1%}, "
          f"임대료 중앙값 {np.median(weighted):.1f}")


def main():
    rent, busan = rent_table()
    centers = center_coords()
    print(f"상권 {len(centers)}개, 부산 전체 임대료 {busan}")
    for base_period, compare_period in PAIRS:
        build_pair(base_period, compare_period, rent, busan, centers)


if __name__ == "__main__":
    main()
