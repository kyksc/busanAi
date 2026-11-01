"""
Supabase 적재용 CSV를 만든다 (Text-to-SQL F4, PRD 5장). 스키마는 docs/data/supabase_schema.sql.
이 스크립트는 DB에 접속하지 않고 CSV만 만든다.

출력: data/interim/supabase/{stores, dong_population, subway_stations, station_traffic, closure_stats}.csv

  stores            점포. 4업종은 2019-12~2025-12 연말 스냅샷 전체, 전 업종은 최신(202512)만.
                    같은 가게의 중복 등록(build_labels 4차 보정)은 한 건으로 합쳤다. 용량(무료 500MB) 때문에 전 업종 이력은 뺐다.
  dong_population   행정동 인구 (2020~2024년 12월). 2020·2021은 세대수가 없어 가구 컬럼이 비어 있다.
  subway_stations          도시철도 역 (부산·인접). station_traffic: 연간 승하차(환승역은 호선 합산).
  closure_stats     관측 연도 x 업종 x 구 x 행정동의 점포 수와 1년 내 폐업 수 (학습셋 라벨 기준).
"""
from pathlib import Path

import pandas as pd

import access_features as acc
import population_features as pop
from build_labels import duplicate_group_ids, load_rows

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "interim" / "supabase"
TARGET = {"카페", "편의점", "미용실", "치킨"}
STORE_PERIODS = ["201912", "202012", "202112", "202212", "202312", "202412", "202512"]
ALL_INDUSTRY_PERIODS = {"202512"}
SPLITS = ["train_2020", "train_2021", "train", "val", "test"]


def write(df, name):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"{name}.csv"
    df.to_csv(path, index=False, encoding="utf-8-sig")
    print(f"{name}: {len(df):,}행, {path.stat().st_size / 1e6:.1f}MB")


def stores():
    frames = []
    for period in STORE_PERIODS:
        rows = load_rows(period)
        gids = duplicate_group_ids(rows)
        seen, keep = set(), []
        for r, g in zip(rows, gids):
            if g in seen:
                continue
            seen.add(g)
            if period in ALL_INDUSTRY_PERIODS or r["상권업종소분류명"] in TARGET:
                keep.append(r)
        df = pd.DataFrame(keep)
        frames.append(pd.DataFrame({
            "snapshot": period,
            "store_id": df["상가업소번호"],
            "name": df["상호명"],
            "branch": df["지점명"],
            "industry_major": df["상권업종대분류명"],
            "industry_mid": df["상권업종중분류명"],
            "industry_minor": df["상권업종소분류명"],
            "gu": df["시군구명"],
            "dong": df["행정동명"],
            "legal_dong": df["법정동명"],
            "road_address": df["도로명주소"],
            "floor": df["층정보"],
            "lon": pd.to_numeric(df["경도"]),
            "lat": pd.to_numeric(df["위도"]),
            "is_target": df["상권업종소분류명"].isin(TARGET),
        }))
    write(pd.concat(frames, ignore_index=True), "stores")


def population():
    out = []
    for period in ["202012", "202112", "202212", "202312", "202412"]:
        p, h = pop.load_population(period), pop.load_households(period)
        for (gu, dong), v in p.items():
            hh = h.get((gu, dong))
            out.append({
                "year": int(period[:4]), "gu": gu, "dong": dong, "population": v["total"],
                "age20_ratio": round(v["age20"] / v["total"], 4) if v["total"] else None,
                "age3040_ratio": round(v["age3040"] / v["total"], 4) if v["total"] else None,
                "households": hh["households"] if hh else None,
                "single_household_ratio": round(hh["single"] / hh["households"], 4) if hh and hh["households"] else None,
            })
    df = pd.DataFrame(out)
    # 2020·2021은 세대수가 없어 결측이 섞이면 pandas가 실수로 바꿔 "2437.0"으로 내보낸다. Supabase int 열에 들어가도록 결측 허용 정수형으로 둔다
    df[["population", "households"]] = df[["population", "households"]].astype("Int64")
    write(df, "dong_population")


def stations_and_ridership():
    d = pd.read_csv(acc.STATION_PATH, dtype=str, encoding="utf-8-sig")
    d["lat"], d["lon"] = pd.to_numeric(d["역위도"], errors="coerce"), pd.to_numeric(d["역경도"], errors="coerce")
    d = d[d.lat.between(*acc.LAT_RANGE) & d.lon.between(*acc.LON_RANGE)]
    st = pd.DataFrame({"name": d["역사명"].map(acc.normalize_station), "line": d["노선명"],
                       "operator": d["운영기관명"], "lat": d.lat, "lon": d.lon}).drop_duplicates()
    write(st, "subway_stations")
    rows = []
    for period in ["202012", "202112", "202212", "202312", "202412"]:
        for name, riders in acc.load_ridership(period).items():
            rows.append({"year": int(period[:4]), "station": name, "riders": riders})
    write(pd.DataFrame(rows), "station_traffic")


def closure_stats():
    frames = []
    for split in SPLITS:
        d = pd.read_parquet(ROOT / "data" / "processed" / f"{split}.parquet",
                            columns=["업종", "구", "행정동명", "survived", "관측시점"])
        g = d.groupby(["관측시점", "업종", "구", "행정동명"], observed=True).survived.agg(["size", "sum"]).reset_index()
        frames.append(pd.DataFrame({
            "obs_year": g["관측시점"].str[:4].astype(int), "industry": g["업종"].astype(str), "gu": g["구"].astype(str),
            "dong": g["행정동명"], "stores": g["size"], "closed_within_1y": g["size"] - g["sum"]}))
    write(pd.concat(frames, ignore_index=True), "closure_stats")


if __name__ == "__main__":
    stores()
    population()
    stations_and_ridership()
    closure_stats()
