"""
상권 임대료 피처 (시점별). 한국부동산원 임대동향조사 "지역별 임대료 - 소규모 상가"(천원/㎡)의 부산 상권 20곳을 점포에 연결한다.
기간이 나뉜 파일(2020, 2021, 2022Q1~2024Q2, 2024Q3~2026Q2)을 이어 2020Q1~2026Q2의 분기 시리즈로 쓴다.

시점: 관측 시점 T 연도의 4분기 값을 쓴다 (2020~2024년 시점 모두 그 시점의 값, 시점 문제 없음).
변화율은 같은 해 1분기 대비 4분기이다. 파일마다 상권 이름 표기와 상권 구성이 조금 다르다
("서면/전포"와 "서면전포", 2020년에는 사직야구장·수영역이 없고 개금역은 2024Q3부터 있다). 그 분기에 값이 있는 상권만 쓴다.

상권은 읍면동 경계가 없어서 상권 중심 좌표를 정하고(대부분 해당 지하철역, 남항동·송정해수욕장은 대략 좌표),
점포에서 가까운 상권의 임대료를 쓴다. "현대백화점주변"은 위치가 불분명해 제외했다.

  임대료_최근접상권    가장 가까운 상권의 임대료(천원/㎡)
  최근접상권거리      그 상권 중심까지 거리(m). 멀수록 상권 밖(외곽)이다
  임대료_가중평균      반경 3km 안 상권들의 임대료를 거리 역제곱으로 가중 평균 (없으면 부산 전체값)
  임대료_상대         임대료_가중평균 / 부산 전체 임대료
  임대료_변화율        가장 가까운 상권의 같은 해 1분기 -> 4분기 변화율
  일임대료_추정        임대료_가중평균 x 인허가_시설면적 x 1000 / 30 (원/일, 면적이 있는 점포만)
  매출_대_임대료       동업종_점포당일매출 / 일임대료_추정

파일은 `임대동향 지역별 임대료*_{상가유형}.csv` 형식이다. 같은 유형의 파일은 열 위치가 달라도 자동으로 이어 붙인다.
지금은 "소규모 상가"만 피처로 만든다. 중대형 상가·집합상가 파일이 들어오면 TYPES에 추가하고 피처 이름을 넣으면 된다.
한계: 상권 단위 값이라 같은 상권 안 점포는 모두 같다. 상권 중심 좌표는 근사치다.

입력: data/raw/임대동향 지역별 임대료*_소규모 상가.csv (CP949), data/interim/..._hourly_{T}_{비교}.csv
출력: data/interim/sangga_4industries_rent_{T}_{비교}.csv
"""
import re
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.spatial import cKDTree

import access_features as acc
from build_labels import PAIRS, to_xy

ROOT = Path(__file__).resolve().parent.parent
RENT_DIR = ROOT / "data" / "raw"
INTERIM_DIR = ROOT / "data" / "interim"
RADIUS_M = 3000
MIN_DIST_M = 100
TYPE = "소규모 상가"

# 상권 -> 중심 (역 이름 또는 (위도, 경도))
CENTERS = {
    "개금역": "개금", "경성대/부경대": "경성부경대", "광안리": "광안", "구서동/금정구청": "구서", "남포동": "남포",
    "남항동": (35.0925, 129.0365), "덕천역": "덕천", "동래역": "동래", "부산대학앞": "부산대", "부산역": "부산",
    "부전시장": "부전", "사상역": "사상", "사직야구장": "종합운동장", "서면/전포": "서면",
    "송정해수욕장": (35.1787, 129.1997), "수영역": "수영", "연산로터리": "연산", "온천장": "온천장",
    "하단역": "하단", "해운대": "해운대",
}
NEW_COLS = ["임대료_최근접상권", "최근접상권거리", "임대료_가중평균", "임대료_상대", "임대료_변화율", "일임대료_추정", "매출_대_임대료"]


def norm_name(name):
    """파일마다 "서면/전포"와 "서면전포"처럼 표기가 달라 '/'와 공백을 없애 같은 상권으로 맞춘다."""
    return str(name).replace("/", "").replace(" ", "").strip()


def read_quarters(path):
    """임대동향 CSV를 (상권 x 분기) 표로 읽는다. 앞쪽 지역 열 개수가 파일마다 달라 분기 열을 직접 찾는다."""
    raw = pd.read_csv(path, dtype=str, encoding="cp949", header=None)
    first_q = next(i for i, v in enumerate(raw.iloc[0]) if re.match(r"\d{4}년", str(v)))
    quarters = []
    for label in raw.iloc[0, first_q:]:
        year, q = re.match(r"(\d{4})년\s*(\d)분기", str(label)).groups()
        quarters.append(f"{year}Q{q}")
    data = raw.iloc[3:]
    data = data[data.iloc[:, 1].str.strip() == "부산"]  # 시도 열
    out = data.iloc[:, first_q:].apply(pd.to_numeric, errors="coerce")
    out.columns = quarters
    out.index = data.iloc[:, first_q - 1].map(norm_name)  # 상권 이름은 분기 열 바로 앞 열이다
    return out


def rent_series(kind=TYPE):
    """같은 상가 유형의 모든 파일을 이은 상권 x 분기 표. 겹치는 분기는 뒤 파일 값을 쓴다."""
    files = sorted(RENT_DIR.glob(f"임대동향 지역별 임대료*_{kind}.csv"))
    if not files:
        raise FileNotFoundError(f"임대동향 지역별 임대료*_{kind}.csv 가 없다")
    series = read_quarters(files[0])
    for f in files[1:]:
        series = read_quarters(f).combine_first(series)
    return series[sorted(series.columns)]


def quarter_for(series, t_year):
    """시점 T 연도의 (4분기, 1분기) 컬럼. 데이터가 없으면 가장 이른 분기로 대신한다 (변화율은 None)."""
    q4, q1 = f"{t_year}Q4", f"{t_year}Q1"
    if q4 in series.columns and q1 in series.columns:
        return q4, q1
    return series.columns[0], None


def center_coords():
    names, coords = acc.load_stations()
    by_name = {}
    for n, xy in zip(names, coords):
        by_name.setdefault(n, xy)
    to_5179 = Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)
    out = {}
    for region, ref in CENTERS.items():
        out[norm_name(region)] = tuple(by_name[ref]) if isinstance(ref, str) else to_5179.transform(ref[1], ref[0])
    return out


def build_pair(base_period, compare_period, series, centers):
    in_path = INTERIM_DIR / f"sangga_4industries_hourly_{base_period}_{compare_period}.csv"
    out_path = INTERIM_DIR / f"sangga_4industries_rent_{base_period}_{compare_period}.csv"
    df = pd.read_csv(in_path, dtype=str, encoding="utf-8-sig", keep_default_na=False)
    pts = to_xy(df.to_dict("records"))

    q_t, q_start = quarter_for(series, int(base_period[:4]))
    # 그 분기에 값이 있는 상권만 쓴다 (예: 개금역은 2024Q3부터 있다)
    regions = [r for r in centers if r in series.index and pd.notna(series.loc[r, q_t])
               and (not q_start or pd.notna(series.loc[r, q_start]))]
    cxy = np.array([centers[r] for r in regions])
    level = series.loc[regions, q_t].to_numpy(dtype=float)
    busan = float(series.loc["부산", q_t])
    change = (series.loc[regions, q_t] / series.loc[regions, q_start] - 1).to_numpy(dtype=float) if q_start else np.full(len(regions), np.nan)

    tree = cKDTree(cxy)
    dist, idx = tree.query(pts, k=1)
    df["임대료_최근접상권"], df["최근접상권거리"], df["임대료_변화율"] = level[idx], dist, change[idx]
    weighted = np.full(len(df), busan)
    for i, within in enumerate(tree.query_ball_point(pts, RADIUS_M)):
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
    print(f"[T={base_period}] 사용 분기 {q_t}({'시점 값' if q_start else '가장 이른 분기로 대체'}), 부산 {busan}, "
          f"임대료 중앙값 {np.median(weighted):.1f}")


def main():
    series = rent_series()
    centers = center_coords()
    print(f"{TYPE}: 상권 {len(series) - 1}개, 분기 {series.columns[0]}~{series.columns[-1]} ({len(series.columns)}개)")
    for base_period, compare_period in PAIRS:
        build_pair(base_period, compare_period, series, centers)


if __name__ == "__main__":
    main()
