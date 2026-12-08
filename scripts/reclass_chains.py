"""프랜차이즈 브랜드 표로 상가정보 업종(소분류) 충돌을 찾는다. 데이터에는 적용하지 않고 확인용 CSV만 만든다 (dry-run).

배경: 상가정보 소분류가 체인 점포에서 흔들린다 (롯데리아가 "피자", 파파존스가 "버거", 2022-12 햄버거 체인이 "경양식" 등).
공정위 정보공개서 브랜드 파일(ftc_brands_*.csv)의 업종 중분류와 주요 취급 상품(majrGdsNm)으로 브랜드를 두 묶음으로 나눈다.

  버거  중분류 "패스트푸드" 이고 주요 상품에 "버거"가 있는 브랜드. 상품이 비어 있으면 브랜드 이름에 "버거"가 있을 때만.
  피자  중분류 "피자", 또는 "패스트푸드" 이고 주요 상품에 "피자"가 있고 "버거"는 없는 브랜드.
  수동  공정위 파일에 상품이 비어 있거나 없는 브랜드는 MANUAL에 사람이 정했다 (롯데리아, 맥도날드 등). 반드시 눈으로 확인할 것.

매칭: 점포 상호(공백·괄호 제거)가 브랜드 이름(같은 정규화)을 포함하면 그 브랜드 점포. 더 긴 이름이 우선.
한계: 공정위에 없는 브랜드와 개인 가게는 다루지 않는다. 브랜드 이름이 흔한 단어이면 오매칭이 생길 수 있어 3글자 이상만 쓰고 STOP으로 뺀다.

출력: data/interim/reclass_brand_table.csv (브랜드 표)
      data/interim/reclass_dryrun.csv (시점별 충돌 점포: 현재 소분류 -> 제안 소분류)
실행: python reclass_chains.py
"""
import glob
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "interim"
PERIODS = ["202012", "202112", "202212", "202312", "202412", "202512", "202606"]

# 공정위 파일에 상품이 비어 있거나 브랜드가 없는 곳. group = 제안 소분류. 확인 필요
MANUAL = {
    "롯데리아": ("버거", "공정위 상품 비어 있음"),
    "맥도날드": ("버거", "공정위 상품 비어 있음 (상가정보에는 한국맥도날드로 등록)"),
    "쉐이크쉑": ("버거", "공정위 파일에 없음, 직영 브랜드로 추정 (확인 필요)"),
    "파이브가이즈": ("버거", "공정위 파일에 없음, 직영 브랜드로 추정 (확인 필요)"),
    "파파존스": ("피자", "공정위 파일에 없음 (확인 필요)"),
}
STOP = {"피자", "버거", "햄버거", "수제버거", "치킨", "토스트", "도시락"}  # 너무 흔한 이름은 뺀다


def norm(s):
    s = re.sub(r"[\(\[（].*?[\)\]）]", "", str(s))
    return re.sub(r"[\s\.\-·&㈜(주)]", "", s).upper()


def build_brand_table():
    frames = []
    for f in sorted(glob.glob(str(RAW / "ftc_brands_20*.csv"))):
        d = pd.read_csv(f, dtype=str, encoding="utf-8-sig")
        frames.append(d[["jngBizCrtraYr", "brandNm", "indutyMlsfcNm", "majrGdsNm"]])
    d = pd.concat(frames, ignore_index=True)
    d["majrGdsNm"] = d["majrGdsNm"].fillna("")
    d = d.sort_values("jngBizCrtraYr").drop_duplicates("brandNm", keep="last")  # 가장 최근 연도 기준
    rows = []
    for r in d.itertuples():
        mid, goods, name = r.indutyMlsfcNm, r.majrGdsNm, r.brandNm
        group = basis = None
        if mid == "패스트푸드":
            if "버거" in goods:
                group, basis = "버거", f"공정위 패스트푸드, 상품 '{goods}'"
            elif goods == "" and "버거" in name:
                group, basis = "버거", "공정위 패스트푸드, 상품 비어 있음 + 이름에 버거"
            elif "피자" in goods:
                group, basis = "피자", f"공정위 패스트푸드, 상품 '{goods}'"
        elif mid == "피자":
            group, basis = "피자", "공정위 피자"
        if group:
            rows.append(dict(브랜드=name, 정규화=norm(name), 제안소분류=group, 근거=basis, 공정위연도=r.jngBizCrtraYr))
    t = pd.DataFrame(rows)
    for name, (group, basis) in MANUAL.items():
        if norm(name) not in set(t["정규화"]):
            t = pd.concat([t, pd.DataFrame([dict(브랜드=name, 정규화=norm(name), 제안소분류=group, 근거="수동: " + basis, 공정위연도="")])], ignore_index=True)
        else:  # 공정위 파일에 있어도 상품이 비어 있어 분류되지 않았으면 위 근거로 덮는다
            t.loc[t["정규화"] == norm(name), ["제안소분류", "근거"]] = [group, "수동: " + basis]
    t = t[(t["정규화"].str.len() >= 3) & ~t["브랜드"].isin(STOP)].drop_duplicates("정규화").reset_index(drop=True)
    return t


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    table = build_brand_table()
    table.to_csv(OUT / "reclass_brand_table.csv", index=False, encoding="utf-8-sig")
    print(f"브랜드 표: 버거 {int((table['제안소분류'] == '버거').sum())}개, 피자 {int((table['제안소분류'] == '피자').sum())}개")
    group_of = dict(zip(table["정규화"], table["제안소분류"]))
    brand_of = dict(zip(table["정규화"], table["브랜드"]))
    pat = re.compile("|".join(re.escape(k) for k in sorted(group_of, key=len, reverse=True)))

    out = []
    for p in PERIODS:
        d = pd.read_csv(RAW / f"상가(상권)정보_부산_{p}.csv", dtype=str, encoding="utf-8-sig", low_memory=False)
        d["정규상호"] = d["상호명"].fillna("").map(norm)
        m = d["정규상호"].map(lambda s: (pat.search(s).group(0) if pat.search(s) else None))
        keep = m.notna() & (d["상권업종대분류명"] == "음식")  # 비음식 점포(가전·컨설팅·사진 등)는 브랜드 이름이 흔한 단어라 걸린 오매칭이다
        d, m = d[keep].copy(), m[keep]
        d["매칭브랜드"] = m.map(brand_of)
        d["제안"] = m.map(group_of)
        d["시점"] = p
        d = d[d["상권업종소분류명"] != d["제안"]]
        out.append(d[["시점", "상가업소번호", "상호명", "지점명", "행정동명", "상권업종소분류명", "제안", "매칭브랜드"]]
                   .rename(columns={"상권업종소분류명": "현재소분류", "제안": "제안소분류"}))
    res = pd.concat(out, ignore_index=True)
    res.to_csv(OUT / "reclass_dryrun.csv", index=False, encoding="utf-8-sig")
    print(f"충돌 점포 {len(res):,}건 -> {OUT / 'reclass_dryrun.csv'}")
    print(res.groupby(["시점", "현재소분류", "제안소분류"]).size().rename("점포").reset_index().to_string(index=False))


if __name__ == "__main__":
    main()
