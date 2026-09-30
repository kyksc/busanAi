"""
인허가 피처: 상가정보 점포를 행정안전부 인허가 데이터와 매칭해 점포 단위 정보를 붙인다.

  인허가_매칭        인허가 업소와 매칭됐으면 1
  인허가_영업연수    T 시점 기준 인허가일자로부터 지난 햇수. 상가정보로는 2019-12 이후만 추적되고
                     번호가 바뀌면 끊기지만, 인허가일자는 실제 개업 시점이다.
  인허가_시설면적    시설총규모(㎡). 휴게·일반음식점은 시설총규모, 미용업은 소재지면적, 담배소매업은 없음
  인허가_다중이용업소  다중이용업소 여부 (음식점만. Y=1)
  인허가_의자수      미용업만
  인허가_1층         미용업 사용시작지상층이 1이면 1 (상가정보 층정보보다 훨씬 잘 채워져 있음)
  인허가_업태        인허가 업태구분명 (커피숍, 일반조리판매, 호프/통닭, 일반미용업 ...). 범주형
  인허가_관리번호      매칭된 인허가 레코드의 관리번호. 식별자라 학습에 쓰지 말 것 (라벨 검증 조인용)
  (종사자수 컬럼은 음식점에서 거의 비어 있어 쓰지 않는다)

업종별 후보 파일은 SOURCES에서 정한다. 편의점은 식품 인허가 대상이 아니라 담배소매업 지정과
휴게음식점(업태 "편의점")으로 찾는다.

매칭 (T 시점 영업 중인 인허가만 후보):
  인허가일자 <= T 이고 (폐업일자 없음 또는 > T). 폐업일자 값 자체는 쓰지 않으므로 누수 없음.
  반경 40m 안, 정규화 상호 유사도 >= 0.6 또는 한쪽이 다른 쪽의 접두어. 여럿이면 가장 가까운 것.
  카페·치킨은 휴게음식점과 일반음식점 모두 후보 (카페를 일반음식점으로 신고한 경우가 많다).
  2022-12 매칭률 카페 66% / 치킨 66% / 미용실 68%, 매칭 거리 중앙값 약 2m.

주의: 시설총규모는 인허가 원본의 최신값이라 T 이후 변경 신고가 반영됐을 수 있다 (면적 변경은 드묾).
좌표는 EPSG:5174 (중부원점 TM, Bessel).

원본: https://file.localdata.go.kr (부산광역시 인허가 전체, 목록은 docs/data/license_catalog.md)
입력: data/raw/license/{분야}_{업종}.csv (CP949)
      data/interim/sangga_4industries_history_{T}_{비교}.csv
출력: data/interim/sangga_4industries_license_{T}_{비교}.csv
"""
import csv
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.spatial import cKDTree

from build_labels import PAIRS, normalize_name, to_xy

LICENSE_DIR = Path(__file__).resolve().parent.parent / "data" / "raw" / "license"
INTERIM_DIR = Path(__file__).resolve().parent.parent / "data" / "interim"

# 업종 -> 매칭 후보 인허가 파일 (data/raw/license/{파일}.csv). 파일 목록은 docs/data/license_catalog.md
FOOD = ["식품_휴게음식점", "식품_일반음식점"]
SOURCES = {
    "카페": FOOD,
    "치킨": FOOD,
    "미용실": ["생활_미용업"],
    "편의점": ["기타_담배소매업", "식품_휴게음식점"],  # 편의점은 식품 인허가 대상이 아니라 담배소매 지정으로 찾는다
}
MATCH_RADIUS_M = 40
NAME_SIMILARITY = 0.6
NEW_COLS = ["인허가_매칭", "인허가_영업연수", "인허가_시설면적", "인허가_다중이용업소", "인허가_의자수", "인허가_1층",
            "인허가_업태", "인허가_관리번호"]

_tm_to_5179 = Transformer.from_crs("EPSG:5174", "EPSG:5179", always_xy=True)


def load_license(name):
    d = pd.read_csv(LICENSE_DIR / f"{name}.csv", dtype=str, encoding="cp949", low_memory=False)
    d = d[d["좌표정보(X)"].fillna("").str.strip() != ""].copy()
    d["x"], d["y"] = _tm_to_5179.transform(d["좌표정보(X)"].astype(float).values, d["좌표정보(Y)"].astype(float).values)
    d["norm"] = d["사업장명"].fillna("").map(normalize_name)
    d["open"] = pd.to_datetime(d["인허가일자"], errors="coerce")
    d["close"] = pd.to_datetime(d["폐업일자"], errors="coerce")
    area_col = next((c for c in ("시설총규모", "소재지면적") if c in d), None)
    d["area"] = pd.to_numeric(d[area_col], errors="coerce") if area_col else float("nan")
    d["multi"] = d["다중이용업소여부"].map({"Y": 1, "N": 0}) if "다중이용업소여부" in d else float("nan")
    d["chairs"] = pd.to_numeric(d["의자수"], errors="coerce") if "의자수" in d else float("nan")
    d["floor"] = pd.to_numeric(d["사용시작지상층"], errors="coerce") if "사용시작지상층" in d else float("nan")
    d["kind"] = d["업태구분명"].fillna("") if "업태구분명" in d else ""
    d["source"] = name
    d["id"] = d["관리번호"]
    return d[["x", "y", "norm", "open", "close", "area", "multi", "chairs", "floor", "kind", "source", "id"]]


def fmt(value, positive_only=False):
    if pd.isna(value) or (positive_only and value <= 0):
        return ""
    return f"{value:g}"


def is_same_name(a, b):
    if not a or not b:
        return False
    return SequenceMatcher(None, a, b).ratio() >= NAME_SIMILARITY or a.startswith(b) or b.startswith(a)


def build_pair(base_period, compare_period, licenses):
    t = pd.Timestamp(f"{base_period[:4]}-{base_period[4:]}-01") + pd.offsets.MonthEnd(0)
    in_path = INTERIM_DIR / f"sangga_4industries_history_{base_period}_{compare_period}.csv"
    out_path = INTERIM_DIR / f"sangga_4industries_license_{base_period}_{compare_period}.csv"
    with open(in_path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames + NEW_COLS
        rows = list(reader)

    for row in rows:
        row.update({c: "" for c in NEW_COLS})
    for industry, lic_all in licenses.items():
        lic = lic_all[(lic_all.open <= t) & (lic_all.close.isna() | (lic_all.close > t))].reset_index(drop=True)
        tree = cKDTree(lic[["x", "y"]].values)
        targets = [r for r in rows if r["상권업종소분류명"] == industry]
        points = to_xy(targets)
        matched = 0
        for row, point, cands in zip(targets, points, tree.query_ball_point(points, MATCH_RADIUS_M)):
            name = normalize_name(row["상호명"])
            best = None
            for j in cands:
                if is_same_name(name, lic.norm[j]):
                    dist = float(np.hypot(*(point - (lic.x[j], lic.y[j]))))
                    if best is None or dist < best[1]:
                        best = (j, dist)
            if best is None:
                row["인허가_매칭"] = 0
                continue
            j = best[0]
            matched += 1
            row["인허가_매칭"] = 1
            row["인허가_영업연수"] = f"{(t - lic.open[j]).days / 365.25:.2f}"
            row["인허가_시설면적"] = fmt(round(lic.area[j], 1), positive_only=True)
            row["인허가_다중이용업소"] = fmt(lic.multi[j])
            row["인허가_의자수"] = fmt(lic.chairs[j], positive_only=True)
            row["인허가_1층"] = "" if pd.isna(lic.floor[j]) or lic.floor[j] <= 0 else int(lic.floor[j] == 1)
            row["인허가_업태"] = lic.kind[j]
            row["인허가_관리번호"] = lic.id[j]
        print(f"  [T={base_period}] {industry}: 매칭 {matched}/{len(targets)} ({matched / len(targets):.0%})")

    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main():
    cache = {name: load_license(name) for names in SOURCES.values() for name in names}
    licenses = {ind: pd.concat([cache[n] for n in names], ignore_index=True) for ind, names in SOURCES.items()}
    for base_period, compare_period in PAIRS:
        build_pair(base_period, compare_period, licenses)


if __name__ == "__main__":
    main()
