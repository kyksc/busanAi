"""
가게 단위 추가 피처 2묶음 (2026-10-08). 이미 받아 둔 자료에서 더 뽑는다.

1) 브랜드 추세 (brand_trend): 브랜드 통계를 한 해 값이 아니라 변화로 본다. 통계 기준 연도는 brand_features.py와 같다 (T-1, 최소 2019).
   브랜드_폐점률_변화     통계 기준 연도의 폐점률 - 그 전해 폐점률
   브랜드_폐점률_평균     최근 3개년(있는 해만) 폐점률 평균
   브랜드_가맹점증감률    (가맹점 수 - 전해 가맹점 수) / 전해 가맹점 수
   브랜드_매출증감률      평균 매출의 전해 대비 증감률
   (T=2020은 기준 연도가 2019라 전해 통계가 없어 변화 피처가 결측)
2) 인허가 세부 (license_detail): 연결된 인허가 행(인허가_관리번호)의 남은 컬럼. 폐업 후 값이 바뀔 수 있는
   최종수정시점·전화번호·등급은 쓰지 않는다 (누수 위험).
   인허가_위생업태       위생업태명 (범주)
   인허가_종사자수       남성 + 여성 종사자 수 (음식점 17%, 미용 39%만 값이 있다)
   인허가_1인운영        종사자 수가 1명 이하면 1
   인허가_영업장주변     영업장 주변 구분 (범주, 음식점 21%)
   인허가_건물지상층수, 인허가_건물지하층수, 인허가_침대수 (미용)
   종사자 수 등은 인허가 원본의 가장 최근 신고값이라 T 이후 변경이 섞일 수 있다.

입력: data/interim/sangga_4industries_grid_{T}_{비교}.csv, data/raw/ftc_brand_stats_*.csv, data/raw/license/*.csv
출력: data/interim/sangga_4industries_store_{T}_{비교}.csv
"""
from pathlib import Path

import pandas as pd

from brand_features import RAW_DIR, load_stats, match
from build_labels import PAIRS, normalize_name

ROOT = Path(__file__).resolve().parent.parent
INTERIM_DIR = ROOT / "data" / "interim"
LICENSE_DIR = RAW_DIR / "license"
LICENSE_FILES = ["식품_휴게음식점", "식품_일반음식점", "생활_미용업", "기타_담배소매업"]
TREND_COLS = ["브랜드_폐점률_변화", "브랜드_폐점률_평균", "브랜드_가맹점증감률", "브랜드_매출증감률"]
DETAIL_COLS = ["인허가_위생업태", "인허가_종사자수", "인허가_1인운영", "인허가_영업장주변", "인허가_건물지상층수",
               "인허가_건물지하층수", "인허가_침대수"]


def close_rate(r):
    closed = (r.ctrtEndCnt or 0) + (r.ctrtCncltnCnt or 0)
    base = r.frcsCnt + closed
    return closed / base if base else None


def trend_values(name, industry, indexes, year, is_fr=False):
    """indexes: {연도: 브랜드 인덱스}. 기준 연도 year(그 해 통계에 브랜드가 없으면 전해, 전전해)의 매칭 행과 그 전해·전전해 행으로 추세를 만든다."""
    r0 = None
    for y0 in (year, year - 1, year - 2):
        if y0 in indexes:
            r0 = match(name, industry, indexes[y0], is_fr)
            if r0 is not None:
                year = y0
                break
    if r0 is None:
        return {}
    r1 = match(name, industry, indexes[year - 1], is_fr) if (year - 1) in indexes else None
    r2 = match(name, industry, indexes[year - 2], is_fr) if (year - 2) in indexes else None
    rates = [x for x in (close_rate(r0), close_rate(r1) if r1 is not None else None, close_rate(r2) if r2 is not None else None) if x is not None]
    out = {}
    if rates:
        out["브랜드_폐점률_평균"] = sum(rates) / len(rates)
    if r1 is not None:
        c0, c1 = close_rate(r0), close_rate(r1)
        if c0 is not None and c1 is not None:
            out["브랜드_폐점률_변화"] = c0 - c1
        if r1.frcsCnt and r1.frcsCnt > 0:
            out["브랜드_가맹점증감률"] = (r0.frcsCnt - r1.frcsCnt) / r1.frcsCnt
        if r0.avrgSlsAmt and r1.avrgSlsAmt and r0.avrgSlsAmt > 0 and r1.avrgSlsAmt > 0:
            out["브랜드_매출증감률"] = (r0.avrgSlsAmt - r1.avrgSlsAmt) / r1.avrgSlsAmt
    return out


def load_license_detail():
    parts = []
    for name in LICENSE_FILES:
        d = pd.read_csv(LICENSE_DIR / f"{name}.csv", dtype=str, encoding="cp949", low_memory=False)
        keep = pd.DataFrame({"관리번호": d["관리번호"]})
        keep["인허가_위생업태"] = d["위생업태명"] if "위생업태명" in d else None
        male = pd.to_numeric(d["남성종사자수"], errors="coerce") if "남성종사자수" in d else float("nan")
        female = pd.to_numeric(d["여성종사자수"], errors="coerce") if "여성종사자수" in d else float("nan")
        total = male.add(female, fill_value=0) if hasattr(male, "add") else float("nan")
        known = (male.notna() | female.notna()) if hasattr(male, "notna") else False
        keep["인허가_종사자수"] = total.where(known) if hasattr(total, "where") else float("nan")
        keep["인허가_영업장주변"] = d["영업장주변구분명"] if "영업장주변구분명" in d else None
        for col, src in (("인허가_건물지상층수", "건물지상층수"), ("인허가_건물지하층수", "건물지하층수"), ("인허가_침대수", "침대수")):
            keep[col] = pd.to_numeric(d[src], errors="coerce") if src in d else float("nan")
        parts.append(keep)
    all_ = pd.concat(parts, ignore_index=True).drop_duplicates("관리번호")
    all_["인허가_1인운영"] = (all_["인허가_종사자수"] <= 1).astype(float).where(all_["인허가_종사자수"].notna())
    return all_.set_index("관리번호")


def main():
    detail = load_license_detail()
    stats = {y: load_stats(y) for y in range(2019, 2025)}
    for base_period, compare_period in PAIRS:
        year = max(int(base_period[:4]) - 1, 2019)
        df = pd.read_csv(INTERIM_DIR / f"sangga_4industries_grid_{base_period}_{compare_period}.csv", dtype=str, encoding="utf-8-sig", keep_default_na=False)
        trend = [trend_values(normalize_name(n), ind, stats, year, f == "1") for n, ind, f in zip(df["상호명"], df["상권업종소분류명"], df["is_franchise"])]
        # 통계 기준 연도가 2019로 고정된 T=2020은 전해 통계가 없다
        for c in TREND_COLS:
            df[c] = ["" if t.get(c) is None or pd.isna(t.get(c)) else f"{t[c]:.6g}" for t in trend]
        joined = detail.reindex(df["인허가_관리번호"])
        joined.index = df.index
        for c in DETAIL_COLS:
            df[c] = ["" if pd.isna(x) else (f"{x:g}" if isinstance(x, float) else str(x)) for x in joined[c]]
        out = INTERIM_DIR / f"sangga_4industries_store_{base_period}_{compare_period}.csv"
        df.to_csv(out, index=False, encoding="utf-8-sig")
        has = {c: (df[c] != "").mean() for c in TREND_COLS + DETAIL_COLS}
        matched = (df["인허가_매칭"] == "1")
        print(f"[T={base_period}] 브랜드 추세 값 있음 " + ", ".join(f"{c[3:]} {has[c]:.0%}" for c in TREND_COLS) +
              f" | 인허가 연결 점포 중 종사자수 {(df.loc[matched, '인허가_종사자수'] != '').mean():.0%}, 위생업태 {(df.loc[matched, '인허가_위생업태'] != '').mean():.0%}, "
              f"주변구분 {(df.loc[matched, '인허가_영업장주변'] != '').mean():.0%}")


if __name__ == "__main__":
    main()
