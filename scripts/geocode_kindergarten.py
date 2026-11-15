"""
부산교육청 유치원 명부(주소만 있음)에 좌표를 붙인다. 지오코딩 API 없이 이미 가진 좌표 데이터의 도로명주소와 맞춘다.

  1) "○○초등학교병설유치원"은 그 학교의 좌표 (전국초중등학교위치표준데이터)
  2) 상가정보·학교 표준데이터의 도로명주소가 같으면 그 좌표
  3) LOCALDATA 인허가 전 업종의 도로명주소가 같으면 그 좌표 (EPSG:5174 -> WGS84)
주소 비교 키는 "구 도로명 건물번호" (괄호 안 동 이름, 층·호는 버린다). 2026-11-05 기준 335곳 중 324곳을 맞췄다.

입력: data/raw/부산광역시교육청 유아교육과) 유치원 명부(2026).xlsx (설립일·폐원 정보 없음, 2026년 한 장)
출력: data/interim/kindergarten_2026.csv (유치원명, 구분, 주소, 경도, 위도, 방법)
"""
import glob
import re
from pathlib import Path

import pandas as pd
from pyproj import Transformer

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "interim" / "kindergarten_2026.csv"
TM = Transformer.from_crs("EPSG:5174", "EPSG:4326", always_xy=True)


def norm(addr):
    """'부산광역시 부산진구 백양대로320번길 40 (당감동)' -> '부산진구 백양대로320번길 40'"""
    a = re.sub(r"\(.*?\)", "", str(addr)).replace("부산광역시", "").strip()
    m = re.match(r"(\S+[구군])\s+(?:\S+[읍면]\s+)?(\S+(?:로|길))\s*(\d+(?:-\d+)?)", a)
    return f"{m.group(1)} {m.group(2)} {m.group(3)}" if m else None


def main():
    k = pd.read_excel(RAW / "부산광역시교육청 유아교육과) 유치원 명부(2026).xlsx", header=2, dtype=str).dropna(subset=["유치원명"])
    k["키"] = k["주소"].map(norm)
    sch = pd.read_csv(sorted(glob.glob(str(RAW / "school" / "전국초중등학교위치표준데이터_*.csv")))[-1], dtype=str, encoding="utf-8-sig")
    sch = sch[sch["시도교육청명"].str.contains("부산", na=False)]
    by_school = {n: (float(x), float(y)) for n, x, y in zip(sch["학교명"], sch["경도"], sch["위도"])}

    by_addr = {}
    for p in sorted(RAW.glob("상가(상권)정보_부산_*.csv")):
        d = pd.read_csv(p, dtype=str, encoding="utf-8-sig", usecols=["도로명주소", "경도", "위도"]).dropna()
        by_addr.update({norm(a): (float(x), float(y)) for a, x, y in zip(d["도로명주소"], d["경도"], d["위도"])})
    by_addr.update({norm(a): (float(x), float(y)) for a, x, y in zip(sch["소재지도로명주소"], sch["경도"], sch["위도"])})

    need = set(k["키"].dropna()) - set(by_addr)
    by_license = {}
    for p in glob.glob(str(RAW / "license" / "*.csv")):
        head = pd.read_csv(p, dtype=str, encoding="cp949", encoding_errors="replace", nrows=0).columns
        col = "도로명전체주소" if "도로명전체주소" in head else "도로명주소" if "도로명주소" in head else None
        if col is None or "좌표정보(X)" not in head:
            continue
        d = pd.read_csv(p, dtype=str, encoding="cp949", encoding_errors="replace", usecols=[col, "좌표정보(X)", "좌표정보(Y)"],
                        low_memory=False).dropna()
        d["키"] = d[col].map(norm)
        d = d[d["키"].isin(need)]
        for key, x, y in zip(d["키"], pd.to_numeric(d["좌표정보(X)"], errors="coerce"), pd.to_numeric(d["좌표정보(Y)"], errors="coerce")):
            if pd.notna(x) and pd.notna(y):
                by_license.setdefault(key, TM.transform(x, y))

    rows = []
    for name, key in zip(k["유치원명"], k["키"]):
        m = re.match(r"(.+학교)병설", name)
        if m and m.group(1) in by_school:
            rows.append((*by_school[m.group(1)], "학교명"))
        elif key in by_addr:
            rows.append((*by_addr[key], "주소"))
        elif key in by_license:
            rows.append((*by_license[key], "인허가주소"))
        else:
            rows.append((None, None, None))
    k[["경도", "위도", "방법"]] = pd.DataFrame(rows, index=k.index)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    k[["유치원명", "구분", "교육지원청명", "주소", "경도", "위도", "방법"]].to_csv(OUT, index=False, encoding="utf-8-sig")
    print(k["방법"].value_counts(dropna=False).to_string())
    print(f"저장: {OUT} ({k['경도'].notna().sum()} / {len(k)}곳 좌표)")


if __name__ == "__main__":
    main()
