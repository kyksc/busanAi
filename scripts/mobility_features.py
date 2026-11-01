"""
행정동 유동(인구이동) + 대략적 매출 피처. 시간대는 오전/오후/심야 3분할이다.

[이동] 부산시 "시간대 행정동별 인구이동건수" 3개월(2022-04~06). 하루 평균으로 환산한다.
  동_이동량_일평균, 이동_대_인구비(이동 / 동총인구, 거주자보다 이동이 많은 번화가인가)
  이동_오전_일평균(06~11시), 이동_오후_일평균(12~21시), 이동_심야_일평균(22~05시)
  오전이동비율, 오후이동비율, 심야이동비율

[대략적 매출] 부산시 "행정동 업종(대) 소비매출 월별 일평균"의 2023년 12개월 평균 (카드 승인 기준).
  업종 대응: 카페·치킨 = 음식/주점, 편의점 = 유통, 미용실 = 미용
  동업종_일평균매출, 동업종_일평균건수, 동업종_객단가(금액/건수)

[조합] 업종마다 중요한 시간대의 유동을 골라 매출·경쟁과 섞는다.
  업종관련_이동량         카페 = 오전+오후, 치킨 = 오후+심야, 미용실 = 오전+오후, 편의점 = 전 시간대
  동업종_점포당일매출      동업종_일평균매출 / 같은 동 같은 매출업종(음식/유통/미용) 점포 수 (T 스냅샷, 중복 통합)
  업종관련_점포당이동량    업종관련_이동량 / 같은 동 같은 매출업종 점포 수 (수요 대비 공급)
  업종관련_이동당_매출     동업종_일평균매출 / 업종관련_이동량
  동업종_매출_대_이동량    동업종_일평균매출 / 동_이동량_일평균
  동업종_매출_대_인구      동업종_일평균매출 / 동총인구

데이터 한계 (공시지가와 같은 성격):
 - 이동은 2022-04~06, 매출은 2023년 한 장이라 모든 시점 T에 같은 값을 쓴다. T 이전 값만 쓰는 원칙을 어기는
   시점이 있다 (이동: T=2020·2021, 매출: T=2020~2022). 동 단위 규모 순위는 해마다 거의 변하지 않는다고 보고 쓴다.
 - 이동 파일은 시간대별 비중이 거의 같아(모든 시간대 4.1~4.2%) 시간대 정보의 구분력이 약하다.
 - 매출은 점포 단위가 아니라 동×업종대분류 평균이다 (카페와 치킨이 같은 값, 편의점은 마트 등과 섞임).
조인: 점포 행정동코드 앞 8자리 (4업종 점포의 98.6%, 못 찾는 곳은 일광읍·신호동).

입력: data/raw/부산광역시_시간대_행정동별 인구이동건수_20220630.csv, data/raw/일별 행정동 업종(대) 소비매출 월별 일평균.xlsx,
      data/interim/sangga_4industries_landprice_{T}_{비교}.csv
출력: data/interim/sangga_4industries_mobility_{T}_{비교}.csv
"""
from collections import Counter
from pathlib import Path

import pandas as pd

from build_labels import PAIRS, duplicate_group_ids, load_rows

ROOT = Path(__file__).resolve().parent.parent
MOBILITY_PATH = ROOT / "data" / "raw" / "부산광역시_시간대_행정동별 인구이동건수_20220630.csv"
SALES_PATH = ROOT / "data" / "raw" / "일별 행정동 업종(대) 소비매출 월별 일평균.xlsx"
INTERIM_DIR = ROOT / "data" / "interim"
DAYS = 91  # 2022-04 ~ 06
SALES_MONTHS = [f"2023{m:02d}" for m in range(1, 13)]

MORNING, AFTERNOON, NIGHT = [f"{h:02d}" for h in range(6, 12)], [f"{h:02d}" for h in range(12, 22)], \
    ["22", "23", "00", "01", "02", "03", "04", "05"]
SALES_CATEGORY = {"카페": "음식/주점", "치킨": "음식/주점", "편의점": "유통", "미용실": "미용"}
RELEVANT = {"카페": ("오전", "오후"), "치킨": ("오후", "심야"), "미용실": ("오전", "오후"), "편의점": ("오전", "오후", "심야")}
NEW_COLS = [
    "동_이동량_일평균", "이동_대_인구비", "이동_오전_일평균", "이동_오후_일평균", "이동_심야_일평균",
    "오전이동비율", "오후이동비율", "심야이동비율",
    "동업종_일평균매출", "동업종_일평균건수", "동업종_객단가", "동업종_점포당일매출",
    "업종관련_이동량", "업종관련_점포당이동량", "업종관련_이동당_매출", "동업종_매출_대_이동량", "동업종_매출_대_인구",
]


def mobility_table():
    m = pd.read_csv(MOBILITY_PATH, dtype=str, encoding="cp949")
    m["이동건수"] = pd.to_numeric(m["이동건수"])
    m["code8"] = m["행정동코드"].str[:8]
    g = m.pivot_table(index="code8", columns="시간대", values="이동건수", aggfunc="sum")
    total = g.sum(axis=1)
    out = pd.DataFrame({
        "동_이동량_일평균": total / DAYS,
        "이동_오전_일평균": g[MORNING].sum(axis=1) / DAYS,
        "이동_오후_일평균": g[AFTERNOON].sum(axis=1) / DAYS,
        "이동_심야_일평균": g[NIGHT].sum(axis=1) / DAYS,
    })
    for name, col in [("오전", "이동_오전_일평균"), ("오후", "이동_오후_일평균"), ("심야", "이동_심야_일평균")]:
        out[f"{name}이동비율"] = out[col] * DAYS / total
    return out


def sales_table():
    s = pd.read_excel(SALES_PATH, dtype=str)
    s = s[s["기준년월"].isin(SALES_MONTHS)].copy()
    s["code8"] = s["행정동코드"].str[:8]
    s["금액"], s["건수"] = pd.to_numeric(s["평균이용금액"]), pd.to_numeric(s["평균이용건수"])
    g = s.groupby(["code8", "업종대분류"])[["금액", "건수"]].mean()
    return g


def sales_category_of(row):
    if row["상권업종대분류명"] == "음식":
        return "음식/주점"
    if row["상권업종대분류명"] == "소매":
        return "유통"
    if row["상권업종중분류명"].strip() == "이용·미용":
        return "미용"
    return None


def build_pair(base_period, compare_period, mob, sales):
    in_path = INTERIM_DIR / f"sangga_4industries_landprice_{base_period}_{compare_period}.csv"
    out_path = INTERIM_DIR / f"sangga_4industries_mobility_{base_period}_{compare_period}.csv"
    df = pd.read_csv(in_path, dtype=str, encoding="utf-8-sig", keep_default_na=False)

    snapshot = load_rows(base_period)
    code8 = {r["상가업소번호"]: r["행정동코드"][:8] for r in snapshot}
    seen, shops = set(), Counter()  # (동, 매출업종)별 점포 수, 중복 등록은 한 가게로
    for r, gid in zip(snapshot, duplicate_group_ids(snapshot)):
        if gid in seen:
            continue
        seen.add(gid)
        cat = sales_category_of(r)
        if cat:
            shops[(r["행정동코드"][:8], cat)] += 1

    key = df["상가업소번호"].map(code8)
    for col in ["동_이동량_일평균", "이동_오전_일평균", "이동_오후_일평균", "이동_심야_일평균",
                "오전이동비율", "오후이동비율", "심야이동비율"]:
        df[col] = key.map(mob[col])
    pop = pd.to_numeric(df["동총인구"].replace("", pd.NA))
    df["이동_대_인구비"] = df["동_이동량_일평균"] / pop

    period_cols = {"오전": "이동_오전_일평균", "오후": "이동_오후_일평균", "심야": "이동_심야_일평균"}
    amount, count, rel_move, per_shop, rel_per_shop = [], [], [], [], []
    for sid_key, industry in zip(key, df["상권업종소분류명"]):
        cat = SALES_CATEGORY[industry]
        a = sales.loc[(sid_key, cat)] if (sid_key, cat) in sales.index else None
        amount.append(a["금액"] if a is not None else None)
        count.append(a["건수"] if a is not None else None)
        n_shops = shops.get((sid_key, cat), 0)
        per_shop.append(a["금액"] / n_shops if a is not None and n_shops else None)
        mrow = mob.loc[sid_key] if sid_key in mob.index else None
        rel = sum(mrow[period_cols[p]] for p in RELEVANT[industry]) if mrow is not None else None
        rel_move.append(rel)
        rel_per_shop.append(rel / n_shops if rel is not None and n_shops else None)
    df["동업종_일평균매출"], df["동업종_일평균건수"] = amount, count
    df["동업종_객단가"] = pd.Series(amount, dtype=float) / pd.Series(count, dtype=float)
    df["동업종_점포당일매출"], df["업종관련_이동량"], df["업종관련_점포당이동량"] = per_shop, rel_move, rel_per_shop
    sales_s, rel_s = pd.Series(amount, dtype=float), pd.Series(rel_move, dtype=float)
    df["업종관련_이동당_매출"] = sales_s / rel_s
    df["동업종_매출_대_이동량"] = sales_s / pd.to_numeric(df["동_이동량_일평균"])
    df["동업종_매출_대_인구"] = sales_s / pop

    for col in NEW_COLS:
        df[col] = df[col].map(lambda v: "" if pd.isna(v) else f"{float(v):.6g}")
    df.to_csv(out_path, index=False, encoding="utf-8-sig")
    print(f"[T={base_period}] 이동 매칭 {(df['동_이동량_일평균'] != '').mean():.1%} / 매출 매칭 {(df['동업종_일평균매출'] != '').mean():.1%}")


def main():
    mob, sales = mobility_table(), sales_table()
    print(f"이동 {len(mob)}개 동, 매출 {len(sales)}개 동×업종")
    for base_period, compare_period in PAIRS:
        build_pair(base_period, compare_period, mob, sales)


if __name__ == "__main__":
    main()
