"""
OpenStreetMap(Overpass API)에서 부산의 도로망·버스정류장·횡단보도·주차장·대학교를 받는다. 키 필요 없음.

출력: data/raw/osm/{roads,bus_stops,crossings,parking,universities}.json (Overpass 원본 JSON)
  roads      차도(motorway ~ living_street, service 제외)의 way와 그 node 좌표 (교차로 계산용)
  bus_stops  highway=bus_stop 노드
  crossings  highway=crossing 노드 (횡단보도)
  parking    amenity=parking 노드·면 (면은 중심점)
  universities  amenity=university|college 노드·면 (면은 중심점). 대학교·전문대 캠퍼스
OSM은 현재 지도 한 장이라 과거 시점이 없다. 도로·정류장은 잘 바뀌지 않는다고 보고 모든 연도에 같은 값을 쓴다.
"""
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "raw" / "osm"
URL = "https://overpass-api.de/api/interpreter"
BBOX = "34.88,128.75,35.40,129.32"  # 부산 (남, 서, 북, 동)
ROAD = "motorway|trunk|primary|secondary|tertiary|unclassified|residential|living_street|motorway_link|trunk_link|primary_link|secondary_link|tertiary_link"
QUERIES = {
    "roads": f'[out:json][timeout:600];way["highway"~"^({ROAD})$"]({BBOX});(._;>;);out skel qt;',
    "road_tags": f'[out:json][timeout:600];way["highway"~"^({ROAD})$"]({BBOX});out tags qt;',
    "bus_stops": f'[out:json][timeout:300];node["highway"="bus_stop"]({BBOX});out qt;',
    "crossings": f'[out:json][timeout:300];node["highway"="crossing"]({BBOX});out qt;',
    "parking": f'[out:json][timeout:300];nwr["amenity"="parking"]({BBOX});out center qt;',
    "universities": f'[out:json][timeout:300];nwr["amenity"~"^(university|college)$"]({BBOX});out center qt;',
}


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, q in QUERIES.items():
        path = OUT_DIR / f"{name}.json"
        if path.exists():
            continue
        for attempt in range(4):
            try:
                req = urllib.request.Request(URL, data=urllib.parse.urlencode({"data": q}).encode(),
                                             headers={"User-Agent": "busanAi-research/1.0"})
                with urllib.request.urlopen(req, timeout=900) as r:
                    body = r.read()
                n = len(json.loads(body)["elements"])
                path.write_bytes(body)
                print(f"{name}: {n:,}개 ({len(body) / 1e6:.1f}MB)", flush=True)
                break
            except Exception as e:
                print(f"{name} 재시도 {attempt + 1}: {e}", flush=True)
                time.sleep(30 * (attempt + 1))


if __name__ == "__main__":
    main()
