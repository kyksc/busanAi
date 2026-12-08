"""
브랜드 통계 피처. 공정위 "브랜드별 가맹점 현황"(ftc_brand_stats_{연도}.csv)을 프랜차이즈 점포의 브랜드에 연결한다.
점포 상호명이 브랜드명으로 시작하면(최장 접두 일치) 그 브랜드의 통계를 붙인다. 업종이 맞는 브랜드만 후보.

  브랜드_매칭        브랜드와 연결되면 1, 아니면 0 (개인 점포·미등록 브랜드)
  브랜드_가맹점수      그 브랜드의 가맹점 수 (프랜차이즈 규모)
  브랜드_폐점률        (계약 종료 + 계약 해지) / (가맹점 수 + 종료·해지 수)  <- 브랜드 단위 폐업률
  브랜드_신규개점률     신규 개점 수 / 가맹점 수
  브랜드_명의변경률     명의 변경 수 / 가맹점 수
  브랜드_평균매출      가맹점 평균 매출액 (원본 단위 그대로, 0은 결측)
  브랜드_면적당매출     면적(㎡)당 평균 매출액 (0은 결측)
  브랜드_창업비용      브랜드 창업 금액 합계 (가맹금+교육비+보증금+기타, 천원. 인테리어·임대 보증금은 포함되지 않는다)
  브랜드_부산점포수    그 브랜드의 부산 가맹점 수 (공정위 지역별 점포 정보)
  브랜드_부산비중      부산 점포 수 / 전국 점포 수 (부산에서 얼마나 자리 잡은 브랜드인가)
  브랜드_직영비율      전국 직영점 / (가맹점 + 직영점) (본사가 직접 운영하는 비중)
  본사_업력          가맹본부 사업자 등록 후 햇수 (통계 기준년도 - 등록 연도, fetch_ftc_hq.py)
  본사_브랜드수, 본사_계열사수   가맹본부가 운영하는 브랜드 수, 계열사 수
  본사_규모          기업 규모 (대상아님 0, 중소 1, 중견 2, 대기업 3)
  본사_법인구분       원본 개인·법인 구분 코드가 11이면 1 (코드 의미는 문서에 없다)

시점: 관측 시점 T 연도의 **전년도 기준 통계**를 쓴다 (정보공개서는 다음 해에 공개된다). T=2020은 2019, T=2024는 2023.
한계: 프랜차이즈 점포만 값이 있다 (개인 점포는 결측). 상호명 접두 일치라 지점 이름이 앞에 오는 점포는 못 잇는다.
브랜드명이 짧으면(2글자 이하, 씨유 제외) 오매칭 위험이 커서 쓰지 않는다.

입력: data/raw/ftc_brand_stats_{연도}.csv, data/interim/sangga_4industries_index_{T}_{비교}.csv
출력: data/interim/sangga_4industries_brand_{T}_{비교}.csv
"""
import html
import re
from collections import defaultdict
from pathlib import Path

import pandas as pd

from build_labels import PAIRS, normalize_name

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
INTERIM_DIR = ROOT / "data" / "interim"
INDUSTRY_MAP = {
    "카페": {"커피", "음료 (커피 외)", "아이스크림/빙수", "제과제빵"},
    "치킨": {"치킨", "패스트푸드"},
    "편의점": {"편의점", "종합소매점"},
    "미용실": {"이미용"},
}
SHORT_OK = {"씨유"}
NEW_COLS = ["브랜드_매칭", "브랜드_가맹점수", "브랜드_폐점률", "브랜드_신규개점률", "브랜드_명의변경률",
            "브랜드_평균매출", "브랜드_면적당매출", "브랜드_창업비용",
            "브랜드_부산점포수", "브랜드_부산비중", "브랜드_직영비율",
            "본사_업력", "본사_브랜드수", "본사_계열사수", "본사_규모", "본사_법인구분"]


def variants(raw, short=False):
    """브랜드명 변형. short=True이면 2글자 변형만 돌려준다 (2글자는 오매칭 위험이 커서 따로 다룬다)."""
    s = html.unescape(raw or "")
    parts = [re.sub(r"\(.*?\)", "", s)] + re.findall(r"\((.*?)\)", s)
    out = set()
    for p in parts:
        for q in p.split(","):
            n = normalize_name(q)
            if short:
                if len(n) == 2 and n not in SHORT_OK:
                    out.add(n)
            elif len(n) >= 3 or n in SHORT_OK:
                out.add(n)
    return out


def load_stats(year):
    d = pd.read_csv(RAW_DIR / f"ftc_brand_stats_{year}.csv", dtype=str, encoding="utf-8-sig")
    for c in ["frcsCnt", "newFrcsRgsCnt", "ctrtEndCnt", "ctrtCncltnCnt", "nmChgCnt", "avrgSlsAmt", "arUnitAvrgSlsAmt"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d["frcsCnt"] = d["frcsCnt"].fillna(0)
    # 창업 금액(fetch_ftc_brand_startup.py)을 같은 브랜드·법인으로 붙인다. 합계(가맹금+교육비+보증금+기타, 천원)
    startup_path = RAW_DIR / f"ftc_brand_startup_{year}.csv"
    d["smtnAmt"] = float("nan")
    if startup_path.exists():
        s = pd.read_csv(startup_path, dtype=str, encoding="utf-8-sig")
        s["smtnAmt"] = pd.to_numeric(s["smtnAmt"], errors="coerce")
        cost = s.drop_duplicates(["brandNm", "corpNm"]).set_index(["brandNm", "corpNm"])["smtnAmt"]
        d["smtnAmt"] = [cost.get((b, c)) for b, c in zip(d["brandNm"], d["corpNm"])]
    # 브랜드 번호와 지역별 점포 수(fetch_ftc_brand_area.py). 브랜드 목록(ftc_brands_{연도}.csv)의 번호를 브랜드명으로 잇는다
    d["부산_점포"] = d["부산_직영"] = d["전국_가맹"] = d["전국_직영"] = float("nan")
    for col in ("본사_업력", "본사_브랜드수", "본사_계열사수", "본사_규모", "본사_코드"):
        d[col] = float("nan")
    area_path, list_path = RAW_DIR / f"ftc_brand_area_{year}.csv", RAW_DIR / f"ftc_brands_{year}.csv"
    hq_path = RAW_DIR / f"ftc_hq_{year}.csv"
    if list_path.exists():
        ids = pd.read_csv(list_path, dtype=str, encoding="utf-8-sig")
        by_pair = dict(zip(zip(ids["brandNm"], ids["corpNm"]), ids["brandMnno"]))
        by_name = dict(zip(ids["brandNm"], ids["brandMnno"]))
        mnno = [by_pair.get((b, c)) or by_name.get(b) for b, c in zip(d["brandNm"], d["corpNm"])]
        if area_path.exists():
            area = pd.read_csv(area_path, dtype=str, encoding="utf-8-sig").set_index("brandMnno")
            for col, src in (("부산_점포", "부산_가맹점수"), ("부산_직영", "부산_직영점수"),
                             ("전국_가맹", "전국_가맹점수"), ("전국_직영", "전국_직영점수")):
                d[col] = [pd.to_numeric(area[src].get(m), errors="coerce") if m in area.index else None for m in mnno]
        # 가맹본부 정보(fetch_ftc_hq.py): 브랜드 목록의 가맹본부 번호로 잇는다
        if hq_path.exists():
            hq = pd.read_csv(hq_path, dtype=str, encoding="utf-8-sig").drop_duplicates("jnghdqrtrsMnno").set_index("jnghdqrtrsMnno")
            hq_of = dict(zip(ids["brandMnno"], ids["jnghdqrtrsMnno"]))
            hq_ids = [hq_of.get(m) for m in mnno]
            scale = {"대상아님": 0, "중소기업": 1, "중견기업": 2, "대기업": 3}
            reg_year = pd.to_numeric(hq["bzmnRgsDate"].str[:4], errors="coerce")
            d["본사_업력"] = [year - reg_year.get(h) if h in hq.index else None for h in hq_ids]
            d["본사_브랜드수"] = [pd.to_numeric(hq["brandCnt"].get(h), errors="coerce") if h in hq.index else None for h in hq_ids]
            d["본사_계열사수"] = [pd.to_numeric(hq["affltsCnt"].get(h), errors="coerce") if h in hq.index else None for h in hq_ids]
            d["본사_규모"] = [scale.get(hq["entScaleNm"].get(h)) if h in hq.index else None for h in hq_ids]
            d["본사_코드"] = [1 if hq["indvdlCorpSeCd"].get(h) == "11" else 0 if h in hq.index else None for h in hq_ids]
    # 업종별 {변형 상호: 통계 행}. 같은 상호가 여럿이면 가맹점이 많은 쪽
    d["indutyMlsfcNm"] = d["indutyMlsfcNm"].fillna("").str.strip()
    table = {industry: {} for industry in INDUSTRY_MAP}
    short_table = {industry: {} for industry in INDUSTRY_MAP}  # 2글자 브랜드(설빙, 공차 등). 프랜차이즈로 판정된 점포에만 쓴다
    for row in d.sort_values("frcsCnt").itertuples():
        for industry, mids in INDUSTRY_MAP.items():
            # 해마다 업종 분류가 달라지는 치킨 브랜드('기타 외식')는 이름에 닭이 들어가면 치킨으로 본다
            in_industry = row.indutyMlsfcNm in mids or (industry == "치킨" and row.indutyMlsfcNm == "기타 외식" and re.search("치킨|통닭|닭", row.brandNm or ""))
            if in_industry:
                for v in variants(row.brandNm):
                    table[industry][v] = row
                for v in variants(row.brandNm, short=True):
                    short_table[industry][v] = row
    index = {}
    for industry, t in table.items():
        by_prefix = defaultdict(list)
        for v in sorted(t, key=len, reverse=True):
            by_prefix[v[:2]].append(v)
        index[industry] = (t, by_prefix, short_table[industry])
    return index


def match(name, industry, index, is_franchise=False):
    """점포 상호 -> 브랜드 통계 행.
    1) 점포명이 브랜드명으로 시작 (최장 일치)  2) 점포명(3글자 이상)이 브랜드명의 앞부분 (이디야 -> 이디야커피)
    3) 2글자 브랜드(설빙, 공차)는 프랜차이즈로 판정된 점포가 그 이름으로 시작할 때만"""
    t, by_prefix, short = index[industry]
    for v in by_prefix.get(name[:2], []):
        if name.startswith(v):
            return t[v]
    if len(name) >= 3:
        best = None
        for v in by_prefix.get(name[:2], []):
            if v.startswith(name) and (best is None or t[v].frcsCnt > t[best].frcsCnt):
                best = v
        if best is not None:
            return t[best]
    if is_franchise:
        for v, row in short.items():
            if name.startswith(v):
                return row
    return None


def stat_values(r):
    closed = (r.ctrtEndCnt or 0) + (r.ctrtCncltnCnt or 0)
    base = r.frcsCnt + closed
    frcs = max(r.frcsCnt, 1)
    return {
        "브랜드_매칭": 1, "브랜드_가맹점수": r.frcsCnt,
        "브랜드_폐점률": closed / base if base else None,
        "브랜드_신규개점률": (r.newFrcsRgsCnt or 0) / frcs,
        "브랜드_명의변경률": (r.nmChgCnt or 0) / frcs,
        "브랜드_평균매출": r.avrgSlsAmt if r.avrgSlsAmt and r.avrgSlsAmt > 0 else None,
        "브랜드_면적당매출": r.arUnitAvrgSlsAmt if r.arUnitAvrgSlsAmt and r.arUnitAvrgSlsAmt > 0 else None,
        "브랜드_창업비용": r.smtnAmt if r.smtnAmt and r.smtnAmt > 0 else None,
        "브랜드_부산점포수": r.부산_점포 if pd.notna(r.부산_점포) else None,
        "브랜드_부산비중": (r.부산_점포 / (r.전국_가맹 + r.전국_직영)) if pd.notna(r.부산_점포) and (r.전국_가맹 + r.전국_직영) > 0 else None,
        "브랜드_직영비율": (r.전국_직영 / (r.전국_가맹 + r.전국_직영)) if pd.notna(r.전국_가맹) and (r.전국_가맹 + r.전국_직영) > 0 else None,
        "본사_업력": r.본사_업력 if pd.notna(r.본사_업력) else None,
        "본사_브랜드수": r.본사_브랜드수 if pd.notna(r.본사_브랜드수) else None,
        "본사_계열사수": r.본사_계열사수 if pd.notna(r.본사_계열사수) else None,
        "본사_규모": r.본사_규모 if pd.notna(r.본사_규모) else None,
        "본사_법인구분": r.본사_코드 if pd.notna(r.본사_코드) else None,
    }


def build_pair(base_period, compare_period, cache):
    stat_year = max(int(base_period[:4]) - 1, 2019)
    # 브랜드가 그 해 통계에 없으면(예: 2022년 네네치킨) 전해, 전전해 통계로 보충한다. 미래 통계는 쓰지 않는다.
    years = [y for y in (stat_year, stat_year - 1, stat_year - 2) if y >= 2019]
    for y in years:
        if y not in cache:
            cache[y] = load_stats(y)
    indexes = [cache[y] for y in years]
    in_path = INTERIM_DIR / f"sangga_4industries_index_{base_period}_{compare_period}.csv"
    out_path = INTERIM_DIR / f"sangga_4industries_brand_{base_period}_{compare_period}.csv"
    df = pd.read_csv(in_path, dtype=str, encoding="utf-8-sig", keep_default_na=False)

    rows, matched, franchise = [], 0, 0
    for name, industry, is_fr in zip(df["상호명"], df["상권업종소분류명"], df["is_franchise"]):
        r = None
        for index in indexes:
            r = match(normalize_name(name), industry, index, is_fr == "1")
            if r is not None:
                break
        if r is None:
            rows.append({c: None for c in NEW_COLS} | {"브랜드_매칭": 0})
        else:
            matched += 1
            rows.append(stat_values(r))
        franchise += int(is_fr == "1")
    for c in NEW_COLS:
        df[c] = ["" if x[c] is None or pd.isna(x[c]) else f"{float(x[c]):.6g}" for x in rows]
    df.to_csv(out_path, index=False, encoding="utf-8-sig")
    fr = df[df["is_franchise"] == "1"]
    print(f"[T={base_period}] 통계 {stat_year}년 기준: 브랜드 매칭 {matched}/{len(df)} ({matched / len(df):.0%}), "
          f"프랜차이즈 점포 중 {(fr['브랜드_매칭'] == '1').mean():.0%}")


def main():
    cache = {}
    for base_period, compare_period in PAIRS:
        build_pair(base_period, compare_period, cache)


if __name__ == "__main__":
    main()
