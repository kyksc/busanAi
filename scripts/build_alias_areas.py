"""골목형 별칭(해리단길 등) 7곳의 구역 다각형 초안을 만들고, 구역 안 2024-12 점포 자리 수를 센다.

왜: 채팅은 '해리단길' 을 행정동(우1동) 점수로 답하는데, 우1동에는 해운대역 아래 구남로·해수욕장 상권이 섞여 있다.
    별칭 구역 안 자리만으로 점수를 따로 내려면 먼저 구역이 필요하다 (점수 계산은 다음 단계).

구역 = 아래 재료를 합친 뒤 폭(buffer_m)을 두르고, backend DONG_ALIASES 의 행정동 경계 안으로 자른다.
  - shops: 상호명·지점명에 별칭이 들어간 실제 점포 좌표 (T_bc3h parquet 2022~2024, 행정동 필터)
  - roads: 출처가 말하는 도로 (OpenStreetMap 선 모양, Nominatim)
  - path:  출처가 말하는 랜드마크를 순서대로 이은 선 (서리단길·의리단길처럼 '○~○ 잇는 길')
  - hull=True 면 재료 전체의 볼록 껍질로 면을 만든다 (점포가 흩어진 골목 상권)
  - exclude_roads: 그 큰길 양옆 30m(큰길에 면한 상가)는 구역에서 뺀다
  - addr_roads: 도로명주소가 그 길인 점포 좌표 (OSM 에 도로가 없을 때, 예: 흰여울길)
  - scripts/alias_areas_manual.geojson 에 같은 이름 구역이 있으면 위 재료 대신 그 모양을 쓴다 (사용자가 지도에서 고친 범위)
근거 출처는 backend/normalize.py DONG_ALIASES 주석과 같다 (2026-11-15 조사).
광리단길·범리단길·서리단길은 구역 안 자리가 너무 적어(4개 업종 모두 10곳 미만) 구역 점수 대상에서 뺐다
(2026-11-15 사용자 결정). 채팅에서는 DONG_ALIASES 의 행정동 점수로 답한다.

실행 (pandas·pyarrow·shapely 필요):
  python scripts/build_alias_areas.py            # OSM 캐시가 없으면 Nominatim 조회 (1초 간격)
출력:
  backend/data/alias_areas.geojson   구역 다각형 + 업종별 자리 수
  scripts/alias_areas_osm_cache.json OSM 응답 캐시 (재실행 시 네트워크 없이 같은 결과)
"""
import json
import math
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

import pandas as pd
from shapely.geometry import LineString, MultiPoint, Point, mapping, shape
import shapely
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parent.parent
PARQUET_DIR = ROOT / "data" / "processed" / "T_bc3h 최종"
BOUNDARY = ROOT / "data" / "raw" / "busan_dong_boundary" / "busan_dong.geojson"
CACHE = ROOT / "scripts" / "alias_areas_osm_cache.json"
OUT = ROOT / "backend" / "data" / "alias_areas.geojson"
# 사용자가 지도에서 직접 고친 구역 (확인용 지도의 'GeoJSON 저장' 결과). 이름이 같은 구역은 자동 초안 대신 이 모양을 쓴다
MANUAL = ROOT / "scripts" / "alias_areas_manual.geojson"
# draft=True 구역(검토 중)은 서비스용 OUT 에 넣지 않고 여기에만 쓴다 (git 밖, 확인용 지도 재료)
DRAFT_OUT = ROOT / "data" / "interim" / "alias_areas_draft.geojson"

sys.path.insert(0, str(ROOT / "backend"))
from normalize import ADMIN_DONGS, DONG_ALIASES  # noqa: E402

# name: 대표 별칭(구역 이름), aliases: 같은 구역을 가리키는 다른 별칭 (DONG_ALIASES 키)
AREAS = [
    # '해리단'(해운대로, 해운대역 남쪽)은 이름만 같고 해리단길(역 위쪽 골목) 밖이라 기준 점포에서 뺀다
    dict(name="해리단길", aliases=[], shops=["해리단"], exclude_shops=["해리단"], hull=True, buffer_m=30,
         roads=["우동1로20번길", "우동1로20번가길", "우동1로38번길", "우동1로38번가길"]),
    dict(name="전포카페거리", aliases=["전리단길", "전포공구길"], shops=["전리단", "전포카페", "공구길"], hull=True, buffer_m=30,
         roads=["전포대로199번길", "전포대로209번길", "서전로38번길", "서전로46번길", "서전로58번길", "서전로68번길", "동천로108번길"]),
    dict(name="깡리단길", aliases=["깡통시장", "부평깡통시장"], shops=["깡통", "깡리단"], hull=True, buffer_m=30,
         roads=["중구로47번길", "중구로43번길", "중구로33번길"]),
    dict(name="부리단길", aliases=["부산대앞", "부대앞"], shops=["부리단"], hull=False, buffer_m=80, roads=["부산대학로"]),
    # 구역 점수는 핵심 거리만 (2026-11-15 사용자 결정): "망미번영로52번길 일대, 주택가를 개조한 카페·소품숍·책방·공방·갤러리가
    # 골목골목 자리 잡은 곳". 52번길과 거기서 갈라지는 주택가 골목(폭 60m)만 넣고, 큰길(연수로·망미번영로·수영로)에 면한 상가와
    # 연수로357번길(52번길에서 약 300m 북쪽), 망미역·F1963 쪽은 뺀다. 이름에 '망미단'이 들어간 가게 2곳은
    # 좌수영로101번길(망미2동)·연수로357번길에 있어 구역을 그쪽으로 끌기 때문에 기준 점포로 쓰지 않는다.
    # 채팅 별칭의 행정동 목록(수영동·망미1·2동)은 그대로 둔다
    dict(name="망미단길", aliases=["망리단길"], shops=[], hull=False, buffer_m=60, clip=["수영동"],
         roads=["망미번영로52번길"], exclude_roads=["연수로", "망미번영로", "수영로@수영동", "수영로@망미동"]),
    dict(name="하리단길", aliases=[], shops=["하리단"], hull=True, buffer_m=60,
         roads=["낙동남로1423번길"], path=[("하단", "railway"), "에덴공원"]),
    # 부산시 자료: 가야대로에서 동의대로 이어지는 '대학로' (도로명도 대학로, 가야1동)
    # 영도구 흰여울문화마을 — 2026-11-15 사용자가 지도에서 범위를 직접 고침(scripts/alias_areas_manual.geojson, 아래 재료보다 우선). 근거: 나무위키·여행 기사 — 영선동4가, 흰여울길(절벽 위 골목)이 마을 핵심,
    # 마을 끝 바위터널(흰여울해안터널)·이송도전망대, 대표 주소 흰여울길 379. 절영해안산책로는 터널 이후 중리까지 2km 라 빼고,
    # OSM 에 흰여울길 도로가 없어 주소가 흰여울길인 점포 좌표로 대신한다. 절영로(마을 바로 위 큰길) 양옆 30m 를 빼면
    # 흰여울길 가게까지 잘려 나가서(절벽 위 좁은 마을) 빼지 않았다 — 지도에서 직접 다듬을 곳
    dict(name="흰여울문화마을", aliases=["흰여울마을"], shops=[], addr_roads=["영도구 흰여울길"], hull=True, buffer_m=35,
         points=["흰여울문화마을", "흰여울해안터널", "이송도전망대"]),
    dict(name="의리단길", aliases=[], shops=["의리단"], hull=False, buffer_m=40, roads=["대학로", "대학로36번길"]),
]
CHAT_CATEGORIES = ("카페", "편의점", "미용실", "치킨")
MIN_SITES = 10  # 구역은 좁아 동(5곳)보다 높게. 모자라면 동 점수로 대신 답한다 (2026-11-15 사용자 결정)


# ---------- 좌표계: 위경도 ↔ 미터 (부산 위도에서 등거리 근사, 수 km 범위라 오차 무시) ----------
LAT0 = 35.15
KX, KY = 111320 * math.cos(math.radians(LAT0)), 110540
to_m = lambda g: shapely.transform(g, lambda c: c * [KX, KY])
to_deg = lambda g: shapely.transform(g, lambda c: c / [KX, KY])


# ---------- OSM 조회 (캐시) ----------
cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}

def nominatim(q):
    if q not in cache:
        url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
            {"q": q + " 부산", "format": "json", "limit": 10, "countrycodes": "kr", "polygon_geojson": 1})
        out = subprocess.run(["curl", "-s", "-m", "30", "-A", "Mozilla/5.0 (research script)", url],
                             capture_output=True, text=True).stdout
        cache[q] = [r for r in json.loads(out or "[]") if "부산" in r["display_name"]]
        time.sleep(1.1)
    return cache[q]

def road_lines(name, gu):
    """도로 이름이 정확히 같고 그 구에 있는 OSM 선만.
    '수영로@수영동' 처럼 쓰면 '수영로 수영동' 으로 찾는다 (긴 도로는 검색 결과 10개 안에 그 구간이 안 나올 수 있다)."""
    query = name.replace("@", " ")
    name = name.split("@")[0]
    geoms = []
    for r in nominatim(query):
        if r.get("name") == name and gu in r["display_name"] and r["geojson"]["type"] in ("LineString", "MultiLineString"):
            geoms.append(shape(r["geojson"]))
    return geoms

def landmark_point(name, gu):
    # ("하단", "railway") 처럼 OSM 분류를 같이 주면 그 분류만 (역 이름이 동네 이름과 같은 경우)
    name, cls = name if isinstance(name, tuple) else (name, None)
    for r in nominatim(name):
        if gu in r["display_name"] and (cls is None or r["class"] == cls):
            return Point(float(r["lon"]), float(r["lat"]))
    raise ValueError(f"랜드마크 좌표 없음: {name} ({gu})")


# ---------- 데이터 ----------
# 행정동 경계. 한 동이 여러 도형(part)으로 나뉜 경우 합친다
_b = {}
for f in json.loads(BOUNDARY.read_text(encoding="utf-8"))["features"]:
    _b.setdefault(f["properties"]["dong"], []).append(shape(f["geometry"]))
boundary = {k: unary_union(v) for k, v in _b.items()}

cols = ["상호명", "지점명", "행정동명", "업종", "위도", "경도", "인허가_매칭", "건물_상태", "도로명주소"]
history = pd.concat([pd.read_parquet(PARQUET_DIR / f, columns=cols) for f in ("train.parquet", "val.parquet", "test.parquet")])
sites = pd.read_parquet(PARQUET_DIR / "test.parquet", columns=cols)  # 관측시점 2024-12 = 동 점수표와 같은 시점
for df in (history, sites):
    df["위도"] = pd.to_numeric(df["위도"], errors="coerce")
    df["경도"] = pd.to_numeric(df["경도"], errors="coerce")
sites = sites[sites["건물_상태"] == "정상"].dropna(subset=["위도", "경도"])  # 동 점수표(notebooks/11)·build_alias_scores.py 와 같은 모집단
names = history["상호명"].fillna("") + " " + history["지점명"].fillna("")


# ---------- 구역 만들기 ----------
manual = {f["properties"]["name"]: shape(f["geometry"])
          for f in (json.loads(MANUAL.read_text(encoding="utf-8"))["features"] if MANUAL.exists() else [])}
features, report = [], []
for a in AREAS:
    dongs = list(a.get("clip") or DONG_ALIASES[a["name"]])  # 구역을 자를 행정동 (기본은 채팅 별칭과 같은 동)
    gu = ADMIN_DONGS[dongs[0]]["gu"]
    clip = unary_union([boundary[d] for d in dongs])

    shop_rows = history[names.str.contains("|".join(a["shops"])) & history["행정동명"].isin(dongs)] if a["shops"] else history.iloc[:0]
    shop_rows = shop_rows[~shop_rows["상호명"].isin(a.get("exclude_shops", []))]
    shop_rows = shop_rows.drop_duplicates(subset=["위도", "경도"]).dropna(subset=["위도", "경도"])
    for road in a.get("addr_roads", []):
        on_road = history[history["도로명주소"].str.contains(road + " ", na=False, regex=False) & history["행정동명"].isin(dongs)]
        shop_rows = pd.concat([shop_rows, on_road.dropna(subset=["위도", "경도"]).drop_duplicates(subset=["위도", "경도"])])
    parts = [Point(x, y) for x, y in zip(shop_rows["경도"], shop_rows["위도"])]
    for r in a.get("roads", []):
        lines = road_lines(r, gu)
        if not lines:
            print(f"  ⚠️ {a['name']}: OSM 도로 없음 {r}")
        parts += [line.intersection(clip.buffer(0.002)) for line in lines]  # 긴 도로는 구역 동 근처만
    parts += [landmark_point(p, gu) for p in a.get("points", [])]
    if a.get("path"):
        parts.append(LineString([landmark_point(p, gu).coords[0] for p in a["path"]]))
    parts = [p for p in parts if not p.is_empty]

    geom_m = unary_union([to_m(p) for p in parts])
    if a["hull"]:
        geom_m = geom_m.convex_hull
    area_m = geom_m.buffer(a["buffer_m"])
    for r in a.get("exclude_roads", []):
        area_m = area_m.difference(unary_union([to_m(line) for line in road_lines(r, gu)]).buffer(30))
    area = to_deg(area_m).intersection(clip)
    if a["name"] in manual:  # 사용자가 지도에서 고친 범위가 있으면 그걸 쓴다
        area = manual[a["name"]].intersection(clip)

    inside = sites[[area.contains(Point(x, y)) for x, y in zip(sites["경도"], sites["위도"])]]
    counts = inside["업종"].value_counts().to_dict()
    features.append({
        "type": "Feature",
        "properties": {
            "name": a["name"], "aliases": a["aliases"], "dongs": dongs, "gu": gu,
            "sites": int(len(inside)),
            "sites_by_category": {k: int(v) for k, v in counts.items()},
            "anchor_shops": int(len(shop_rows)),
            "anchors": [[round(x, 6), round(y, 6), n] for x, y, n in zip(shop_rows["경도"], shop_rows["위도"], shop_rows["상호명"])],
            "area_m2": round(to_m(area).area),
            "method": {k: a.get(k) for k in ("shops", "exclude_shops", "addr_roads", "roads", "exclude_roads", "path", "points",
                                             "hull", "buffer_m", "clip")} | {"manual": a["name"] in manual},
            "draft": bool(a.get("draft")),
        },
        "geometry": mapping(area),
    })
    chat = " ".join(f"{c} {counts.get(c, 0)}" for c in CHAT_CATEGORIES)
    report.append((a["name"] + (" (검토 중)" if a.get("draft") else "") + (" (직접 고침)" if a["name"] in manual else ""), len(shop_rows), len(inside), sum(v >= MIN_SITES for v in counts.values()), chat, round(to_m(area).area / 1e4, 1)))

CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
how = __doc__.split("\n\n")[2]
OUT.write_text(json.dumps({"type": "FeatureCollection", "how": how, "features": [f for f in features if not f["properties"]["draft"]]},
                          ensure_ascii=False), encoding="utf-8")
DRAFT_OUT.parent.mkdir(parents=True, exist_ok=True)
DRAFT_OUT.write_text(json.dumps({"type": "FeatureCollection", "how": how, "features": features}, ensure_ascii=False), encoding="utf-8")

print(f"{'구역':<8} 기준점포 자리 {MIN_SITES}곳이상업종  채팅4업종  면적(ha)")
for r in report:
    print(f"{r[0]:<8} {r[1]:>4} {r[2]:>5} {r[3]:>4}   {r[4]}  {r[5]}")
print(f"→ {OUT.relative_to(ROOT)} (서비스용), {DRAFT_OUT.relative_to(ROOT)} (검토 중 포함)")
