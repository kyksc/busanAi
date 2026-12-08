"""
유동인구 페이지(frontend /population)의 서울 데이터를 만든다.

[생활인구] 서울 열린데이터광장 OA-14991 「행정동 단위 서울 생활인구(내국인)」 2023년 1~12월.
  부산 페이지와 같은 2023년. 부산(방문·직장·주거 구분, 시간대별)과 달리 동마다 아래 값만 있다.
    total     시간대별 총생활인구의 연 평균 (그 동에 머무는 평균 인구. 보행량 아님)
    dayNight  낮(11~17시) 평균 ÷ 밤(0~5시) 평균. 1보다 크면 낮에 사람이 모이는 동
    young     20~39세 생활인구 비율
    perResident  일평균 생활인구 ÷ 주민등록 인구
  원본 zip 은 git 에 없다. 팀원이 집계해 학습표에 붙인 값을 읽는다:
    data/processed/all_years_학습표_20261126/bc3h_all_years_livepop.parquet
    (scripts/build_all_years_livepop.py, 브랜치 feature/all-years-livepop. 생활인구_일평균_log = log1p(일평균))
  같은 동·연도 행은 값이 모두 같다. 값이 없는 동(18곳)은 뺀다.

좌표: backend/data/seoul_dongs.json (점포 좌표 평균)
출력: frontend/src/data/population_seoul.json
실행: python scripts/build_population_seoul_json.py  (pandas, pyarrow 필요)
"""
import json
import math
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "processed" / "all_years_학습표_20261126" / "bc3h_all_years_livepop.parquet"
DONG_TABLE = ROOT / "backend" / "data" / "seoul_dongs.json"
OUT = ROOT / "frontend" / "src" / "data" / "population_seoul.json"
YEAR = 2023
COLS = ["생활인구_일평균_log", "생활인구_낮밤비", "생활인구_2030비율", "생활인구_대_주민"]


def main():
    df = pd.read_parquet(SRC, columns=["도시", "연도", "구", "행정동명", *COLS])
    df = df[(df["도시"] == "서울") & (df["연도"] == YEAR)]
    rows = df.groupby(["구", "행정동명"])[COLS].first()
    coords = {(d["gu"], d["dong"]): d for d in json.loads(DONG_TABLE.read_text(encoding="utf-8"))["admin_dongs"]}

    dongs, no_value, no_coord = [], [], []
    for (gu_full, name), r in rows.iterrows():
        gu = gu_full.removeprefix("서울 ")  # 학습표의 구는 '서울 강남구'
        if pd.isna(r["생활인구_일평균_log"]):
            no_value.append(f"{gu} {name}")
            continue
        c = coords.get((gu, name))
        if c is None:
            no_coord.append(f"{gu} {name}")
            continue
        dongs.append({
            "name": name,
            "gu": gu,
            "lat": c["lat"],
            "lng": c["lng"],
            "total": round(math.expm1(r["생활인구_일평균_log"])),
            "dayNight": round(float(r["생활인구_낮밤비"]), 2),
            "young": round(float(r["생활인구_2030비율"]), 3),
            "perResident": None if pd.isna(r["생활인구_대_주민"]) else round(float(r["생활인구_대_주민"]), 2),
        })

    OUT.write_text(json.dumps({"year": YEAR, "dongs": dongs}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(dongs)}개 동 저장: {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1024:.0f}KB)")
    print(f"생활인구 없음 {len(no_value)}: {no_value}")
    print(f"좌표 없음 {len(no_coord)}: {no_coord}")


if __name__ == "__main__":
    main()
