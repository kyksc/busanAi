"""
시간대별 생활인구 지도 시연 페이지(단일 HTML)를 만든다.
입력: data/service/flow_by_hour.json, data/service/busan_dong.geojson (build_map_base.py가 만든다), scripts/flow_demo_template.html
출력: docs/map_flow_demo.html  (데이터를 안에 넣은 한 파일. 외부 지도 타일 없음)
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
flow = json.loads((ROOT / "data" / "service" / "flow_by_hour.json").read_text(encoding="utf-8"))
geo = json.loads((ROOT / "data" / "service" / "busan_dong.geojson").read_text(encoding="utf-8"))
latest = flow["meta"]["latest"]

data = [{"c": d["code"], "g": d["gu"], "d": d["dong"],
         "r": d[latest]["resident"], "w": d[latest]["worker"], "v": d[latest]["visitor"]} for d in flow["dongs"]]
# 지도에는 코드와 좌표만 있으면 된다
geo_min = {"type": "FeatureCollection",
           "features": [{"type": "Feature", "properties": {"code": f["properties"]["code"]},
                         "geometry": {"type": "Polygon", "coordinates": f["geometry"]["coordinates"]}} for f in geo["features"]]}
meta = {"latest": latest}

dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
html = (ROOT / "scripts" / "flow_demo_template.html").read_text(encoding="utf-8")
for key, obj in (("__GEO__", geo_min), ("__DATA__", data), ("__META__", meta)):
    assert html.count(key) == 1
    html = html.replace(key, dump(obj))
out = ROOT / "docs" / "map_flow_demo.html"
out.write_text(html, encoding="utf-8")
print(f"{out.relative_to(ROOT)} {out.stat().st_size / 1e6:.2f}MB, 동 {len(data)}곳, Polygon {len(geo_min['features'])}개, 자료 월 {latest}")
