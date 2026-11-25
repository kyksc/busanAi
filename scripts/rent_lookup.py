"""
점포 좌표 -> 가까운 상권의 임대료 조회 (data/service/rent_by_area.json, build_rent_by_area.py가 만든다).

  nearest_rent(lon, lat, type="소규모 상가", quarter=None) -> dict

- 그 상가 유형·분기에 값이 있고 좌표가 확정된 상권 중 가장 가까운 곳을 고른다.
- 거리(m)는 EPSG:5179 평면 거리다. 2km(near_limit_m)를 넘으면 area=None, message="근처 상권 없음"이다.
- quarter를 주지 않으면 그 유형에서 값이 있는 가장 최근 분기를 쓴다.
- 응답에는 항상 note가 붙는다: 상권 평균 임대료이며 가게 한 곳의 월세가 아니다.
- 이 값은 점수(모델)에 쓰지 않는다. 임대료를 피처로 넣어도 AUC가 오르지 않았다(0.657 -> 0.657). 화면에 정보로만 보여 준다.
"""
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from pyproj import Transformer

DATA = Path(__file__).resolve().parent.parent / "data" / "service" / "rent_by_area.json"
_to_5179 = Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)


@lru_cache(maxsize=1)
def _load():
    d = json.loads(DATA.read_text(encoding="utf-8"))
    placed = [a for a in d["areas"] if a["lat"] is not None]
    xy = np.array(_to_5179.transform([a["lon"] for a in placed], [a["lat"] for a in placed])).T
    return d, placed, xy


def latest_quarter(type_="소규모 상가"):
    d, _, _ = _load()
    series = d["busan"][type_]
    return d["meta"]["quarters"][max(i for i, v in enumerate(series) if v is not None)]


def nearest_rent(lon, lat, type_="소규모 상가", quarter=None):
    d, areas, xy = _load()
    meta = d["meta"]
    if type_ not in meta["types"]:
        raise ValueError(f"상가 유형은 {meta['types']} 중 하나여야 한다")
    quarter = quarter or latest_quarter(type_)
    qi = meta["quarters"].index(quarter)
    base = {"type": type_, "quarter": quarter, "unit": meta["unit"], "note": meta["note"]}
    px, py = _to_5179.transform(lon, lat)
    dist = np.hypot(xy[:, 0] - px, xy[:, 1] - py)
    ok = [i for i, a in enumerate(areas) if type_ in a["types"] and a["types"][type_][qi] is not None]
    if not ok:
        return {**base, "area": None, "message": "그 분기에 이 유형의 임대료 값이 있는 상권이 없음"}
    i = min(ok, key=lambda k: dist[k])
    if dist[i] > meta["near_limit_m"]:
        return {**base, "area": None, "distance_m": round(float(dist[i])), "nearest_area": areas[i]["name"], "message": "근처 상권 없음"}
    series = areas[i]["types"][type_]
    rent, busan = series[qi], d["busan"][type_][qi]
    prev = series[qi - 4] if qi >= 4 else None
    return {**base, "area": areas[i]["name"], "distance_m": round(float(dist[i])), "rent": rent, "busan_rent": busan,
            "ratio_to_busan": round(rent / busan, 3), "yoy": round(rent / prev - 1, 4) if prev else None}


if __name__ == "__main__":
    import sys
    lon, lat = float(sys.argv[1]), float(sys.argv[2])
    print(json.dumps(nearest_rent(lon, lat, *(sys.argv[3:4] or ["소규모 상가"])), ensure_ascii=False, indent=2))
