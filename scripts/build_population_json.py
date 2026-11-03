"""
유동인구 시각화 페이지(frontend /population)가 읽는 동별 정적 JSON을 만든다.

[방문·직장·주거] 부산시 "일별 행정동 시간 생활인구" 2023년 12개월 평균 (scripts/hourly_features.py).
  시간대 안 평균 인구. 오전 06~11시, 오후 12~21시, 심야 22~05시.
[이동건수] 부산시 "시간대 행정동별 인구이동건수" 2022-04~06 일평균 (scripts/mobility_features.py).
  시간당으로 환산하면 오전·오후·심야가 거의 같아(동 중앙값 약 12,600건) 시간대 비교에 쓸 수 없다.
  그래서 하루 합계만 내보낸다. 일부 동은 값이 없다 (null).

입력: data/processed/N_allfeat/{train,val,test}.parquet (생활인구·이동 값은 동마다 하나),
      backend/data/busan_dongs.json (동 좌표)
출력: frontend/src/data/population.json
"""
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed" / "N_allfeat"
DONG_TABLE = ROOT / "backend" / "data" / "busan_dongs.json"
OUT = ROOT / "frontend" / "src" / "data" / "population.json"
COLUMNS = {
    "morning": "생활_방문_오전",
    "afternoon": "생활_방문_오후",
    "night": "생활_방문_심야",
    "work": "생활_직장_오후",
    "home": "생활_주거_심야",
    "moves": "동_이동량_일평균",
}


def main():
    frames = [pd.read_parquet(PROCESSED / f"{split}.parquet") for split in ("train", "val", "test")]
    rows = pd.concat(frames).groupby("행정동명")[["구", *COLUMNS.values()]].first()
    coords = json.loads(DONG_TABLE.read_text(encoding="utf-8"))["admin_dongs"]

    dongs, missing = [], []
    for name, r in rows.iterrows():
        if pd.isna(r[COLUMNS["afternoon"]]) or name not in coords:
            missing.append(name)
            continue
        whole = lambda col: round(float(r[col]))
        dongs.append({
            "name": name,
            "gu": r["구"],
            "lat": coords[name]["lat"],
            "lng": coords[name]["lng"],
            "visit": {slot: whole(COLUMNS[slot]) for slot in ("morning", "afternoon", "night")},
            "work": whole(COLUMNS["work"]),
            "home": whole(COLUMNS["home"]),
            "moves": None if pd.isna(r[COLUMNS["moves"]]) else whole(COLUMNS["moves"]),
        })

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"dongs": dongs}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(dongs)}개 동 저장: {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1024:.0f}KB)")
    print(f"제외: {missing}, 이동건수 없음: {[d['name'] for d in dongs if d['moves'] is None]}")


if __name__ == "__main__":
    main()
