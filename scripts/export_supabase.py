"""
Supabase 적재용 CSV를 만든다 (Text-to-SQL F4, PRD 5장). 스키마는 docs/data/supabase_schema.sql.
이 스크립트는 DB에 접속하지 않고 CSV만 만든다. 부산·서울 두 도시를 한 표에 넣고 city 열('부산'/'서울')로 나눈다
(중구·강서구처럼 두 도시에 같은 구 이름이 있다).

출력: data/interim/supabase_busan_seoul/{stores, dong_population, subway_stations, station_traffic, closure_stats}.csv
      (UTF-8, BOM 없음: Supabase CSV import·psql \\copy가 첫 열 이름에 BOM을 붙이지 않도록)

  stores            점포. 202512 스냅샷의 전 업종. 같은 가게의 중복 등록(build_labels 4차 보정)은 한 건으로 합쳤다.
                    is_target = 서비스 38업종(filter_industries.TARGET_SUBCATEGORIES, 상권업종소분류명 정확일치).
                    연도별 이력은 넣지 않는다 (두 도시 38업종 이력이면 약 240만 행으로 무료 500MB를 넘는다). 연도별 점포 수는 closure_stats로 본다.
  dong_population   행정동 인구 (2020~2024년 12월). 2020·2021은 세대수가 없어 가구 컬럼이 비어 있다.
  subway_stations   도시철도 역 (도시 좌표 범위 안, 인접 시 포함). station_traffic: 연간 승하차(환승역은 호선 합산).
                    승하차는 부산교통공사 1~4호선, 서울교통공사 1~8호선만 있다. 서울 승하차 역 중 6곳(강일·남위례·하남시청·하남검단산·
                    자양·암사역사공원)은 표준데이터에 좌표가 없어 subway_stations에 없다 (최근 개통·개명 역).
  closure_stats     관측 연도 x 업종 x 구 x 행정동의 점포 수와 1년 내 폐업 수 (38업종 학습셋 라벨 기준, 인허가 미매칭 포함 전체 점포).

입력 함수는 38업종 파이프라인(C:/busanAi-ext/scripts)의 도시별 버전을 쓴다. 모듈이 import 시점에 CITY 환경변수를 읽어서
도시마다 이 스크립트를 하위 프로세스로 한 번씩 돌려 parts/에 저장하고, 마지막에 합친다.
합칠 때 clean()이 동 이름 통일(DONG_RENAME), 공백 정리, 자료 없음 행·중복 역 줄 제거를 한다.
실행: .venv/Scripts/python.exe scripts/export_supabase.py  (정리 규칙만 바꿨으면 --from-parts 로 parts/ 만 다시 합친다)
"""
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
EXT_SCRIPTS = ROOT.parent / "busanAi-ext" / "scripts"
OUT_DIR = ROOT / "data" / "interim" / "supabase_busan_seoul"
PARTS = OUT_DIR / "parts"
CITIES = ["부산", "서울"]
TABLES = ["stores", "dong_population", "subway_stations", "station_traffic", "closure_stats"]
STORE_PERIOD = "202512"
YEARS = ["202012", "202112", "202212", "202312", "202412"]
SPLITS = ["train_2020", "train_2021", "train", "val", "test"]


def city_part(city):
    """CITY 환경변수가 정해진 하위 프로세스에서 한 도시의 표 5개를 parts/{도시}_{표}.parquet로 저장한다."""
    sys.path.insert(0, str(EXT_SCRIPTS))
    import access_features as acc
    import population_features as pop
    from build_labels import duplicate_group_ids, load_rows
    from city import PROCESSED
    from filter_industries import TARGET_SUBCATEGORIES

    def save(df, name):
        df.insert(0, "city", city)
        df.to_parquet(PARTS / f"{city}_{name}.parquet", index=False)
        print(f"  [{city}] {name}: {len(df):,}행", flush=True)

    rows = load_rows(STORE_PERIOD)
    seen, keep = set(), []
    for r, g in zip(rows, duplicate_group_ids(rows)):
        if g not in seen:
            seen.add(g)
            keep.append(r)
    df = pd.DataFrame(keep)
    save(pd.DataFrame({
        "snapshot": STORE_PERIOD,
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
        "is_target": df["상권업종소분류명"].isin(TARGET_SUBCATEGORIES),
    }), "stores")

    out = []
    for period in YEARS:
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
    save(df, "dong_population")

    d = pd.read_csv(acc.STATION_PATH, dtype=str, encoding="utf-8-sig")
    d["lat"], d["lon"] = pd.to_numeric(d["역위도"], errors="coerce"), pd.to_numeric(d["역경도"], errors="coerce")
    d = d[d.lat.between(*acc.LAT_RANGE) & d.lon.between(*acc.LON_RANGE)]
    # 원천 좌표 오류: 대구 1호선 신천역에 서울 잠실새내(옛 신천)역 좌표가 들어 있다. 다른 도시 노선은 뺀다 (인천 노선은 서울 범위 안에 실제로 있어 둔다)
    other = tuple({"대구", "대전", "광주", "부산", "서울"} - {city})
    d = d[~d["노선명"].fillna("").str.startswith(other)]
    save(pd.DataFrame({"name": d["역사명"].map(acc.normalize_station), "line": d["노선명"],
                       "operator": d["운영기관명"], "lat": d.lat, "lon": d.lon}).drop_duplicates(), "subway_stations")
    rows = [{"year": int(period[:4]), "station": name, "riders": riders}
            for period in YEARS for name, riders in acc.load_ridership(period).items()]
    save(pd.DataFrame(rows), "station_traffic")

    frames = []
    for split in SPLITS:
        d = pd.read_parquet(PROCESSED / f"{split}.parquet", columns=["업종", "구", "행정동명", "survived", "관측시점"])
        g = d.groupby(["관측시점", "업종", "구", "행정동명"], observed=True).survived.agg(["size", "sum"]).reset_index()
        frames.append(pd.DataFrame({
            "obs_year": g["관측시점"].str[:4].astype(int), "industry": g["업종"].astype(str), "gu": g["구"].astype(str),
            "dong": g["행정동명"], "stores": g["size"], "closed_within_1y": g["size"] - g["sum"]}))
    save(pd.concat(frames, ignore_index=True), "closure_stats")


# 표마다 다른 동 이름을 모델 점수표·closure_stats 2024 의 행정동 이름으로 맞춘다 (2026-11-24 점검).
#   stores(202512 스냅샷)는 신설동·용두동·신호동을 따로 두고, closure_stats 는 2023년부터 합친 이름, 인구는 처음부터 합친 이름이다.
#   원래 이름은 stores.legal_dong 에 남아 있다. 학습 데이터도 같은 동의 인구를 붙여 쓰고 있다
DONG_RENAME = {
    ("부산", "강서구", "신호동"): "녹산동",
    ("서울", "동대문구", "신설동"): "용신동",
    ("서울", "동대문구", "용두동"): "용신동",
    ("서울", "중랑구", "면목제3.8동"): "면목3.8동",  # 인구 표기만 '제'가 붙어 있다
}


def clean(name, df):
    """합친 표를 정리한다: 글자 공백, 동 이름 통일, 자료 없음(0) 행, 같은 역 중복 줄."""
    for c in df.columns[df.dtypes.astype(str).isin(["object", "str", "string"])]:
        # 원천 상호명·업종 중분류에 전각 공백·끝 공백이 섞여 있어 `industry_mid = '비알코올'` 이 0건이 된다
        df[c] = df[c].str.replace("　", " ", regex=False).str.strip()
    if "dong" in df.columns:
        key = list(zip(df["city"], df["gu"], df["dong"]))
        df["dong"] = [DONG_RENAME.get(k, d) for k, d in zip(key, df["dong"])]
    if name == "closure_stats":  # 2020~2022 의 신설동·용두동(+ 용신동 3업종)처럼 합친 동은 더한다
        df = df.groupby(["city", "obs_year", "industry", "gu", "dong"], as_index=False)[["stores", "closed_within_1y"]].sum()
    if name == "dong_population":  # 서울 2020 상일1·2동, 2021 상일동: 분동 전후로 원천에 인구 0 행이 같이 있다
        df = df[df["population"] > 0]
    if name == "station_traffic":  # 신내, 7호선 부천·인천 구간 일부 연도: 원천에 승하차가 0 (자료 없음)
        df = df[df["riders"] > 0]
    if name == "subway_stations":  # 부산 2호선 양산·부산대양산캠퍼스·금곡: 좌표 자릿수만 다른 같은 역 두 줄
        df = df.drop_duplicates(["city", "name", "line"])
    return df.reset_index(drop=True)


def main():
    PARTS.mkdir(parents=True, exist_ok=True)
    if "--from-parts" not in sys.argv:  # --from-parts: 원천을 다시 읽지 않고 parts/ 만 합친다 (정리 규칙만 바꿨을 때)
        for city in CITIES:
            subprocess.run([sys.executable, __file__], env={**os.environ, "CITY": city, "SUPABASE_PART": "1"}, check=True)
    keys = {"stores": ["city", "snapshot", "store_id"], "dong_population": ["city", "year", "gu", "dong"],
            "subway_stations": ["city", "name", "line"],
            "station_traffic": ["city", "year", "station"], "closure_stats": ["city", "obs_year", "industry", "gu", "dong"]}
    for name in TABLES:
        df = clean(name, pd.concat([pd.read_parquet(PARTS / f"{c}_{name}.parquet") for c in CITIES], ignore_index=True))
        if name in keys:
            dup = df.duplicated(keys[name]).sum()
            assert dup == 0, f"{name}: 기본키 중복 {dup}건"
        path = OUT_DIR / f"{name}.csv"
        df.to_csv(path, index=False, encoding="utf-8")
        print(f"{name}: {len(df):,}행 ({', '.join(f'{c} {(df.city == c).sum():,}' for c in CITIES)}), {path.stat().st_size / 1e6:.1f}MB")


if __name__ == "__main__":
    city_part(os.environ["CITY"]) if os.environ.get("SUPABASE_PART") else main()
