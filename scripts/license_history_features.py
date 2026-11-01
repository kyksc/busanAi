"""
인허가 이력 기반 피처. 인허가는 수십 년치 개업·폐업 날짜가 있어 상가정보(2019-12~)보다 길고 정확하다.
모두 T 이전 날짜만 쓴다 (누수 없음).

[그 자리의 장기 이력] 점포 좌표 반경 10m(같은 건물 수준), 음식점·제과점·미용업 인허가 전체
  자리_10년_폐업수       (T-10년, T]에 폐업한 업소 수
  자리_3년_폐업수        (T-3년, T]에 폐업한 업소 수
  자리_평균영업연수      (T-10년, T]에 폐업한 업소들의 평균 영업 기간(년). 없으면 결측

[주변 동종 업종의 흐름] 반경 300m, 같은 업종 인허가만 (DEFINITIONS)
  반경300m_동종_신규허가_1년   (T-1년, T]에 인허가
  반경300m_동종_폐업신고_1년   (T-1년, T]에 폐업
  반경300m_동종_순증률         (신규 - 폐업) / T-1년 시점 영업 중 수. 분모 0이면 결측
  상가정보 추세 피처와 달리 날짜 기반이라 2023-12 원본 누락의 영향을 받지 않는다.

입력: data/raw/license/*.csv, data/interim/sangga_4industries_license_{T}_{비교}.csv
출력: data/interim/sangga_4industries_licensehist_{T}_{비교}.csv
"""
import csv
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from build_labels import PAIRS, to_xy
from license_features import load_license

INTERIM_DIR = Path(__file__).resolve().parent.parent / "data" / "interim"

SPOT_SOURCES = ["식품_휴게음식점", "식품_일반음식점", "식품_제과점영업", "생활_미용업"]
SPOT_RADIUS_M = 10
FLOW_RADIUS_M = 300
CVS_BRANDS = r"씨유|CU|지에스|GS25|세븐일레븐|이마트24|미니스톱|위드미|바이더웨이"

# 업종 -> (인허가 파일, 조건). 조건은 load_license 결과 DataFrame에 대한 불리언 마스크 함수
DEFINITIONS = {
    "카페": [("식품_휴게음식점", lambda d: d.kind.isin(["커피숍", "다방", "전통찻집", "떡카페"]))],
    "치킨": [("식품_일반음식점", lambda d: d.kind.isin(["호프/통닭", "통닭(치킨)"]))],
    "미용실": [("생활_미용업", lambda d: d.kind == "일반미용업")],
    "편의점": [("식품_휴게음식점", lambda d: d.kind == "편의점"),
              ("기타_담배소매업", lambda d: d.norm.str.contains(CVS_BRANDS))],
}
NEW_COLS = ["자리_10년_폐업수", "자리_3년_폐업수", "자리_평균영업연수",
            "반경300m_동종_신규허가_1년", "반경300m_동종_폐업신고_1년", "반경300m_동종_순증률"]


def count_in_radius(df, points, radius):
    if df.empty:
        return [[] for _ in range(len(points))]
    return cKDTree(df[["x", "y"]].values).query_ball_point(points, radius)


def build_pair(base_period, compare_period, spot_all, flow_all):
    t = pd.Timestamp(f"{base_period[:4]}-{base_period[4:]}-01") + pd.offsets.MonthEnd(0)
    y1, y3, y10 = t - pd.DateOffset(years=1), t - pd.DateOffset(years=3), t - pd.DateOffset(years=10)

    in_path = INTERIM_DIR / f"sangga_4industries_license_{base_period}_{compare_period}.csv"
    out_path = INTERIM_DIR / f"sangga_4industries_licensehist_{base_period}_{compare_period}.csv"
    with open(in_path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames + NEW_COLS
        rows = list(reader)
    points = to_xy(rows)

    closed10 = spot_all[(spot_all.close > y10) & (spot_all.close <= t)].reset_index(drop=True)
    years_open = ((closed10.close - closed10.open).dt.days / 365.25).values
    recent = (closed10.close > y3).values
    for row, idx in zip(rows, count_in_radius(closed10, points, SPOT_RADIUS_M)):
        row["자리_10년_폐업수"] = len(idx)
        row["자리_3년_폐업수"] = int(recent[idx].sum()) if idx else 0
        valid = years_open[idx][~np.isnan(years_open[idx])] if idx else []
        row["자리_평균영업연수"] = f"{np.mean(valid):.2f}" if len(valid) else ""

    for industry, lic in flow_all.items():
        opened = lic[(lic.open > y1) & (lic.open <= t)]
        closed = lic[(lic.close > y1) & (lic.close <= t)]
        active_before = lic[(lic.open <= y1) & (lic.close.isna() | (lic.close > y1))]
        idx = [i for i, r in enumerate(rows) if r["상권업종소분류명"] == industry]
        pts = points[idx]
        n_new = [len(n) for n in count_in_radius(opened, pts, FLOW_RADIUS_M)]
        n_closed = [len(n) for n in count_in_radius(closed, pts, FLOW_RADIUS_M)]
        n_base = [len(n) for n in count_in_radius(active_before, pts, FLOW_RADIUS_M)]
        for i, a, b, c in zip(idx, n_new, n_closed, n_base):
            rows[i]["반경300m_동종_신규허가_1년"] = a
            rows[i]["반경300m_동종_폐업신고_1년"] = b
            rows[i]["반경300m_동종_순증률"] = f"{(a - b) / c:.4f}" if c else ""
        print(f"  [T={base_period}] {industry}: 동종 인허가 신규 {len(opened)} / 폐업 {len(closed)} / 1년 전 영업 {len(active_before)}, "
              f"점포당 평균 신규 {np.mean(n_new):.1f} 폐업 {np.mean(n_closed):.1f}")

    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    spot = np.array([r["자리_10년_폐업수"] for r in rows])
    print(f"  [T={base_period}] 자리 10년 폐업수 평균 {spot.mean():.2f}, 0인 점포 {np.mean(spot == 0):.0%}")


def main():
    cache = {}

    def get(name):
        if name not in cache:
            cache[name] = load_license(name)
        return cache[name]

    spot_all = pd.concat([get(n) for n in SPOT_SOURCES], ignore_index=True)
    flow_all = {ind: pd.concat([get(n)[cond(get(n))] for n, cond in parts], ignore_index=True)
                for ind, parts in DEFINITIONS.items()}
    for base_period, compare_period in PAIRS:
        build_pair(base_period, compare_period, spot_all, flow_all)


if __name__ == "__main__":
    main()
