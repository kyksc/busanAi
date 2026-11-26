"""전체 연도(관측 2020~2024) 학습 표에 생활인구 5개를 연도별로 맞춰 붙인다 (2026-11-26).

입력:  data/interim/all_years/bc3h_all_years.parquet (부산+서울 933,209행, 61피처)
출력:  data/interim/all_years/bc3h_all_years_livepop.parquet (같은 행 + 생활인구 5열)

열 정의는 seoul_sales_livepop_experiment.py의 L 5개와 같다. 관측 연도 Y의 값은 Y년 1~12월 자료만 쓴다.
  생활인구_일평균_log, 생활인구_낮밤비(11~17시 / 0~5시), 생활인구_2030비율, 생활인구_증감률(전년 대비), 생활인구_대_주민
서울: data/interim/seoul_livepop_year.parquet (2020~2024 전부 있음), 동 연결은 seoul_sales_livepop_experiment.dong_names().
부산: data/raw/busan_living_pop_{age,time}.csv (2023-01부터). 총 생활인구 = 거주 + 근무 + 방문. 2020~2022는 자료가 없어 결측으로 둔다.
      부산 시간대 자료는 시간대별 행이 있어 낮밤비를 계산할 수 있다.
실행: .venv/Scripts/python.exe scripts/build_all_years_livepop.py
"""
import numpy as np
import pandas as pd

import make_t_tuned as m
from seoul_sales_livepop_experiment import dong_names, livepop_year

I = m.ROOT / "data" / "interim" / "all_years"
RAW = m.ROOT / "data" / "raw"
BUSAN_RENAME = {("강서구", "신호동"): "녹산동"}  # 상가정보는 신호동, 생활인구 자료는 녹산동


def busan_livepop():
    age = pd.read_csv(RAW / "busan_living_pop_age.csv")
    tim = pd.read_csv(RAW / "busan_living_pop_time.csv")
    for d in (age, tim):
        d["year"] = d["stdYm"] // 100
        d["tot"] = d["hpopAvg"] + d["wpopAvg"] + d["vpopAvg"]
        d[["구", "동"]] = d["hname"].str.split(" ", n=1, expand=True)
    n_month = age.groupby(["year", "구", "동"])["stdYm"].nunique().rename("months")
    a = age.groupby(["year", "구", "동"])["tot"].sum().to_frame("a").join(n_month)
    a["pop"] = a["a"] / a["months"]  # 월 평균 총생활인구 (연령 합)
    young = age[age["ages"].isin(["20대", "30대"])].groupby(["year", "구", "동"])["tot"].sum()
    a["young"] = young / a["a"]
    tim["hour"] = tim["times"].str[:2].astype(int)
    day = tim[tim["hour"].between(11, 17)].groupby(["year", "구", "동"])["tot"].mean()
    night = tim[tim["hour"].between(0, 5)].groupby(["year", "구", "동"])["tot"].mean()
    a["daynight"] = day / night
    out = a.reset_index()[["year", "구", "동", "pop", "daynight", "young"]].sort_values("year")
    out["growth"] = out.groupby(["구", "동"])["pop"].pct_change()
    out.loc[out.groupby(["구", "동"])["year"].diff() != 1, "growth"] = np.nan
    return out


def main():
    d = pd.read_parquet(I / "bc3h_all_years.parquet")
    names = dong_names()
    sl = livepop_year().merge(names, on="code").sort_values("year")
    sl["growth"] = sl.groupby("code")["pop"].pct_change()
    sl.loc[sl.groupby("code")["year"].diff() != 1, "growth"] = np.nan
    sl = sl[["year", "구", "동", "pop", "daynight", "young", "growth"]]
    bl = busan_livepop()
    d["구0"] = d["구"].astype(str).str.removeprefix("서울 ")
    d["동0"] = d["행정동명"]
    for (g, old), new in BUSAN_RENAME.items():
        d.loc[(d["도시"] == "부산") & (d["구0"] == g) & (d["동0"] == old), "동0"] = new
    parts = []
    for city, lp in (("서울", sl), ("부산", bl)):
        x = d[d["도시"] == city].merge(lp.rename(columns={"year": "연도", "구": "구0", "동": "동0"}), on=["연도", "구0", "동0"], how="left")
        parts.append(x)
    r = pd.concat(parts).sort_index() if False else pd.concat(parts, ignore_index=True)
    r["생활인구_일평균_log"] = np.log1p(r["pop"])
    r["생활인구_낮밤비"] = r["daynight"]
    r["생활인구_2030비율"] = r["young"]
    r["생활인구_증감률"] = r["growth"]
    r["생활인구_대_주민"] = r["pop"] / r["동총인구"].replace(0, np.nan)
    r = r.drop(columns=["pop", "daynight", "young", "growth", "구0", "동0"])
    assert len(r) == len(d), (len(r), len(d))
    r.to_parquet(I / "bc3h_all_years_livepop.parquet", index=False)
    cov = r.groupby(["도시", "연도"])["생활인구_일평균_log"].apply(lambda s: round(s.notna().mean(), 3)).unstack(0)
    print(f"저장: {len(r):,}행, 열 {r.shape[1]}개")
    print("생활인구 값이 있는 비율 (도시 x 연도)\n", cov)


if __name__ == "__main__":
    main()
