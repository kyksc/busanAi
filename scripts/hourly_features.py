"""
시간대별 소비매출 + 생활인구(주거·직장·방문) 피처. 시간대는 오전(06~11) / 오후(12~21) / 심야(22~05).
부산시 "일별 행정동 시간 소비매출 월별 일평균", "일별 행정동 시간 생활인구 월별 일평균"의 2023년 12개월 평균을 쓴다.

[시간 소비매출] 동 단위 (업종 구분 없음). 시간대별 일평균 이용금액 합계
  시간매출_오전_일평균, 시간매출_오후_일평균, 시간매출_심야_일평균, 시간매출_오전비중, 시간매출_심야비중,
  시간객단가_오후, 시간객단가_심야 (금액 / 건수)

[생활인구] 시간대별 평균 인구 (스톡이라 시간대 안에서 평균). 주거=사는 사람, 직장=일하는 사람, 방문=머무는 사람
  생활_방문_오전/오후/심야, 생활_직장_오후, 생활_주거_심야,
  생활_방문비중_오후 = 방문 / (주거+직장+방문)  (상권성: 높을수록 사는 곳보다 놀러 오는 곳)
  생활_직장비중_오후, 생활_주야간인구비 = 오후 총인구 / 심야 총인구 (업무·상업지구는 크다)

[조합] 업종마다 중요한 시간대 (카페·미용실 오전+오후, 치킨 오후+심야, 편의점 전 시간대)
  업종관련_방문인구, 업종관련_점포당방문인구 (÷ 같은 동 같은 매출업종 점포 수),
  업종관련_시간매출, 업종관련_방문당_매출 (업종관련_시간매출 / 업종관련_방문인구)

한계 (mobility_features.py와 같다): 2023년 한 장을 모든 시점 T에 쓰므로 T=2020~2022 점포에는 미래 정보가 섞인다.
동×시간대 값이라 점포 단위가 아니고, 소비매출은 업종 구분이 없다.
조인: 점포 행정동코드 앞 8자리. 입력: data/raw/ 위 두 xlsx (openpyxl 필요), data/interim/..._mobility_{T}_{비교}.csv
출력: data/interim/sangga_4industries_hourly_{T}_{비교}.csv
"""
from collections import Counter
from pathlib import Path

import pandas as pd

from build_labels import PAIRS, duplicate_group_ids, load_rows
from mobility_features import RELEVANT, SALES_CATEGORY, sales_category_of

ROOT = Path(__file__).resolve().parent.parent
SALES_PATH = ROOT / "data" / "raw" / "일별 행정동 시간 소비매출 월별 일평균.xlsx"
POP_PATH = ROOT / "data" / "raw" / "일별 행정동 시간 생활인구 월별 일평균.xlsx"
INTERIM_DIR = ROOT / "data" / "interim"
MONTHS = [f"2023{m:02d}" for m in range(1, 13)]
PERIODS = {"오전": range(6, 12), "오후": range(12, 22), "심야": [22, 23, 0, 1, 2, 3, 4, 5]}
SALES_COLS = ["시간매출_오전_일평균", "시간매출_오후_일평균", "시간매출_심야_일평균", "시간매출_오전비중", "시간매출_심야비중",
              "시간객단가_오후", "시간객단가_심야"]
POP_COLS = ["생활_방문_오전", "생활_방문_오후", "생활_방문_심야", "생활_직장_오후", "생활_주거_심야",
            "생활_방문비중_오후", "생활_직장비중_오후", "생활_주야간인구비"]
COMBO_COLS = ["업종관련_방문인구", "업종관련_점포당방문인구", "업종관련_시간매출", "업종관련_방문당_매출"]
NEW_COLS = SALES_COLS + POP_COLS + COMBO_COLS


def _read(path, months=MONTHS):
    d = pd.read_excel(path, dtype=str)
    d = d[d["기준년월"].isin(months)].copy()
    d["code8"] = d["행정동코드"].str[:8]
    d["hour"] = d["시간대"].str[:2].astype(int)
    return d


def sales_table():
    d = _read(SALES_PATH)
    d["금액"], d["건수"] = pd.to_numeric(d["평균이용금액"]), pd.to_numeric(d["평균이용건수"])
    h = d.groupby(["code8", "hour"])[["금액", "건수"]].mean()  # 월 평균
    out = pd.DataFrame(index=h.index.get_level_values(0).unique())
    amount, count = {}, {}
    for p, hours in PERIODS.items():
        sel = h[h.index.get_level_values("hour").isin(list(hours))].groupby(level=0)[["금액", "건수"]].sum()
        amount[p], count[p] = sel["금액"], sel["건수"]
        out[f"시간매출_{p}_일평균"] = sel["금액"]
    total = sum(amount.values())
    out["시간매출_오전비중"], out["시간매출_심야비중"] = amount["오전"] / total, amount["심야"] / total
    out["시간객단가_오후"], out["시간객단가_심야"] = amount["오후"] / count["오후"], amount["심야"] / count["심야"]
    return out[SALES_COLS]


def pop_table():
    d = _read(POP_PATH)
    for c in ["평균주거인구수", "평균직장인구수", "평균방문인구수"]:
        d[c] = pd.to_numeric(d[c])
    h = d.groupby(["code8", "hour"])[["평균주거인구수", "평균직장인구수", "평균방문인구수"]].mean()

    def mean_in(period, col):
        sel = h[h.index.get_level_values("hour").isin(list(PERIODS[period]))]
        return sel.groupby(level=0)[col].mean()
    out = pd.DataFrame({
        "생활_방문_오전": mean_in("오전", "평균방문인구수"), "생활_방문_오후": mean_in("오후", "평균방문인구수"),
        "생활_방문_심야": mean_in("심야", "평균방문인구수"), "생활_직장_오후": mean_in("오후", "평균직장인구수"),
        "생활_주거_심야": mean_in("심야", "평균주거인구수"),
    })
    afternoon_total = mean_in("오후", "평균주거인구수") + mean_in("오후", "평균직장인구수") + mean_in("오후", "평균방문인구수")
    night_total = mean_in("심야", "평균주거인구수") + mean_in("심야", "평균직장인구수") + mean_in("심야", "평균방문인구수")
    out["생활_방문비중_오후"] = out["생활_방문_오후"] / afternoon_total
    out["생활_직장비중_오후"] = out["생활_직장_오후"] / afternoon_total
    out["생활_주야간인구비"] = afternoon_total / night_total
    return out[POP_COLS]


def build_pair(base_period, compare_period, sales, pop):
    in_path = INTERIM_DIR / f"sangga_4industries_mobility_{base_period}_{compare_period}.csv"
    out_path = INTERIM_DIR / f"sangga_4industries_hourly_{base_period}_{compare_period}.csv"
    df = pd.read_csv(in_path, dtype=str, encoding="utf-8-sig", keep_default_na=False)

    snapshot = load_rows(base_period)
    code8 = {r["상가업소번호"]: r["행정동코드"][:8] for r in snapshot}
    seen, shops = set(), Counter()
    for r, gid in zip(snapshot, duplicate_group_ids(snapshot)):
        if gid in seen:
            continue
        seen.add(gid)
        cat = sales_category_of(r)
        if cat:
            shops[(r["행정동코드"][:8], cat)] += 1

    key = df["상가업소번호"].map(code8)
    for col in SALES_COLS:
        df[col] = key.map(sales[col])
    for col in POP_COLS:
        df[col] = key.map(pop[col])

    rel_visit, rel_per_shop, rel_sales = [], [], []
    for k, industry in zip(key, df["상권업종소분류명"]):
        periods = RELEVANT[industry]
        if k in pop.index and k in sales.index:
            visit = sum(pop.loc[k, f"생활_방문_{p}"] for p in periods) / len(periods)
            rev = sum(sales.loc[k, f"시간매출_{p}_일평균"] for p in periods)
        else:
            visit = rev = None
        n = shops.get((k, SALES_CATEGORY[industry]), 0)
        rel_visit.append(visit)
        rel_sales.append(rev)
        rel_per_shop.append(visit / n if visit is not None and n else None)
    df["업종관련_방문인구"], df["업종관련_점포당방문인구"], df["업종관련_시간매출"] = rel_visit, rel_per_shop, rel_sales
    df["업종관련_방문당_매출"] = pd.Series(rel_sales, dtype=float) / pd.Series(rel_visit, dtype=float)

    for col in NEW_COLS:
        df[col] = df[col].map(lambda v: "" if pd.isna(v) else f"{float(v):.6g}")
    df.to_csv(out_path, index=False, encoding="utf-8-sig")
    print(f"[T={base_period}] 시간 매출 매칭 {(df['시간매출_오전_일평균'] != '').mean():.1%} / 생활인구 매칭 {(df['생활_방문_오전'] != '').mean():.1%}")


def main():
    sales, pop = sales_table(), pop_table()
    print(f"시간 매출 {len(sales)}개 동, 생활인구 {len(pop)}개 동")
    for base_period, compare_period in PAIRS:
        build_pair(base_period, compare_period, sales, pop)


if __name__ == "__main__":
    main()
