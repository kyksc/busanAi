"""지하철역 이름 → 행정동 조회표(backend/data/station_aliases.json)를 만든다 ('강남역 카페', '서면역 치킨').

역 = Supabase subway_stations (city, name, line, lat, lon. 상철님 supabase_busan_seoul zip). 환승역은 호선마다 좌표가 달라 모두 쓴다.
행정동 = 역이 들어 있는 동 + 역에서 TOLERANCE_M 안에 경계가 있는 이웃 동 (역이 동 경계 근처면 이웃 동 상권이기도 하다).
  - 부산 경계: backend/data/busan_dong_boundary.geojson (vuski/admdongkor 2026-07, 실제 경위도)
  - 서울 경계: frontend/public/data/seoul_dong_paths.json (정훈님 조건 분석 지도, 같은 출처를 SVG 좌표로 바꾼 것)
    파일에 투영 기준점이 없어서 동별 점포 좌표 평균(data/seoul_dongs.json)으로 기준점을 추정해 경위도로 되돌린다.
    같은 방법을 부산 파일에 쓰면 실제 경계와 약 45m 차이 (2026-11-17 확인) → TOLERANCE_M 이 그 오차를 덮는다
역에서 TOLERANCE_M 안에 동이 하나도 없으면 (김해·양산·경기·인천 역) 넣지 않는다.

실행 (backend/.env 의 SUPABASE_URL, SUPABASE_ANON_KEY 필요. 읽기만 한다):
    python backend/scripts/build_station_aliases.py [--seoul-paths frontend/public/data/seoul_dong_paths.json]
"""
import argparse
import json
import math
import re
import statistics
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
ENV = ROOT / "backend" / ".env"
BUSAN_BOUNDARY = ROOT / "backend" / "data" / "busan_dong_boundary.geojson"
BUSAN_TABLE = ROOT / "backend" / "data" / "busan_dongs.json"
SEOUL_TABLE = ROOT / "backend" / "data" / "seoul_dongs.json"
SEOUL_PATHS = ROOT / "frontend" / "public" / "data" / "seoul_dong_paths.json"
DST = ROOT / "backend" / "data" / "station_aliases.json"
TOLERANCE_M = 100
SVG_SCALE = 10000  # scripts/build_boundary_json.py: 위도 1도 = 10,000 단위


def fetch_stations():
    env = dotenv_values(ENV)
    url, key = env.get("SUPABASE_URL"), env.get("SUPABASE_ANON_KEY")
    if not url or not key:
        raise SystemExit("backend/.env 에 SUPABASE_URL, SUPABASE_ANON_KEY 가 필요합니다")
    res = httpx.get(f"{url}/rest/v1/subway_stations", params={"select": "city,name,line,lat,lon", "limit": 5000},
                    headers={"apikey": key, "Authorization": f"Bearer {key}"}, timeout=60)
    res.raise_for_status()
    return [r for r in res.json() if r["lat"] is not None and r["lon"] is not None]


# ---------- 경계 (도시별 [(id, [고리: [(lon, lat), ...]])]) ----------
def busan_polygons():
    known = set(json.loads(BUSAN_TABLE.read_text(encoding="utf-8"))["admin_dongs"])
    polys, unknown = {}, set()
    for f in json.loads(BUSAN_BOUNDARY.read_text(encoding="utf-8"))["features"]:
        name = f["properties"]["dong"]
        if name not in known:
            unknown.add(name)
            continue
        g = f["geometry"]
        parts = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        polys.setdefault(name, []).extend([tuple(p) for p in part[0]] for part in parts)
    return polys, unknown


def seoul_polygons(paths_file: Path):
    table = json.loads(SEOUL_TABLE.read_text(encoding="utf-8"))["admin_dongs"]
    centers = {(v["gu"], v["dong"]): (v["lat"], v["lng"]) for v in table if v.get("lat")}
    data = json.loads(paths_file.read_text(encoding="utf-8"))
    pairs = [(d["label"], centers[(d["gu"], d["name"])]) for d in data["dongs"] if (d["gu"], d["name"]) in centers]
    lat0 = statistics.median(lat + y / SVG_SCALE for (x, y), (lat, lon) in pairs)
    kx = math.cos(math.radians(lat0))
    lon0 = statistics.median(lon - x / (kx * SVG_SCALE) for (x, y), (lat, lon) in pairs)
    polys, unknown = {}, set()
    for d in data["dongs"]:
        if (d["gu"], d["name"]) not in centers:
            unknown.add((d["gu"], d["name"]))
            continue
        rings = []
        for sub in re.split(r"(?=M)", d["d"]):
            pts = [tuple(map(float, p.split(","))) for p in re.findall(r"-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?", sub)]
            if len(pts) >= 3:
                rings.append([(lon0 + x / (kx * SVG_SCALE), lat0 - y / SVG_SCALE) for x, y in pts])
        polys.setdefault(f"서울 {d['gu']} {d['name']}", []).extend(rings)
    return polys, unknown


# ---------- 기하 (역 근처 수백 m 라 평면 근사) ----------
def to_m(lon, lat, lat_ref):
    return lon * 111320 * math.cos(math.radians(lat_ref)), lat * 110540


def inside(pt, ring):
    x, y = pt
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def seg_dist(p, a, b):
    (px, py), (ax, ay), (bx, by) = p, a, b
    dx, dy = bx - ax, by - ay
    t = 0 if dx == dy == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def near_dongs(lon, lat, polys):
    """역을 담은 동 + TOLERANCE_M 안에 경계가 있는 동. [(거리m, id)] 가까운 순 (담은 동은 0)."""
    p = to_m(lon, lat, lat)
    found = []
    for place, rings in polys.items():
        best = None
        for ring in rings:
            r = [to_m(x, y, lat) for x, y in ring]
            if abs(r[0][0] - p[0]) > 20000 or abs(r[0][1] - p[1]) > 20000:
                continue
            if inside(p, r):
                best = 0.0
                break
            d = min(seg_dist(p, a, b) for a, b in zip(r, r[1:] + r[:1]))
            best = d if best is None else min(best, d)
        if best is not None and best <= TOLERANCE_M:
            found.append((round(best), place))
    return sorted(found)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seoul-paths", type=Path, default=SEOUL_PATHS)
    args = parser.parse_args()
    if not args.seoul_paths.exists():
        raise SystemExit(f"{args.seoul_paths} 가 없습니다 (feature/simulator 의 frontend/public/data/seoul_dong_paths.json)")

    busan, busan_unknown = busan_polygons()
    seoul, seoul_unknown = seoul_polygons(args.seoul_paths)
    print(f"경계: 부산 {len(busan)}동 (조회표에 없는 이름 {sorted(busan_unknown)}), 서울 {len(seoul)}동 (조회표에 없는 이름 {sorted(seoul_unknown)})")

    stations = fetch_stations()
    by_key, skipped = {}, []
    for s in stations:
        polys = busan if s["city"] == "부산" else seoul
        found = near_dongs(s["lon"], s["lat"], polys)
        if not found:
            skipped.append(f"{s['city']} {s['name']}({s['line']})")
            continue
        key = f"{s['name']}역"
        entry = by_key.setdefault(key, {})
        for dist, place in found:
            entry[place] = min(dist, entry.get(place, dist))
    table = {
        "source": "Supabase subway_stations + 행정동 경계 (부산 busan_dong_boundary.geojson, 서울 seoul_dong_paths.json 역투영)",
        "tolerance_m": TOLERANCE_M,
        "stations": {k: [p for p, _ in sorted(v.items(), key=lambda x: (x[1], x[0]))] for k, v in sorted(by_key.items())},
    }
    DST.write_text(json.dumps(table, ensure_ascii=False, indent=1), encoding="utf-8")
    sizes = [len(v) for v in table["stations"].values()]
    print(f"저장: {DST.relative_to(ROOT)} (역 이름 {len(sizes)}개, 동 1곳 {sizes.count(1)} / 2곳 {sizes.count(2)} / 3곳 이상 {sum(n >= 3 for n in sizes)})")
    print(f"도시 경계 밖이라 뺀 역 {len(skipped)}곳: {skipped[:8]} ...")


if __name__ == "__main__":
    main()
