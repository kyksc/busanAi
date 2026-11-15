"""
상권 임대료 지도 시연 페이지(단일 HTML)를 만든다.
입력: data/service/rent_by_area.json (build_rent_by_area.py), data/service/busan_dong.geojson (build_map_base.py),
      scripts/rent_map_template.html, 공통 스타일은 scripts/flow_demo_template.html의 <style>
출력: docs/map_rent_demo.html
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
rent = json.loads((ROOT / "data" / "service" / "rent_by_area.json").read_text(encoding="utf-8"))
geo = json.loads((ROOT / "data" / "service" / "busan_dong.geojson").read_text(encoding="utf-8"))
geo_min = {"type": "FeatureCollection",
           "features": [{"type": "Feature", "properties": {"code": f["properties"]["code"]},
                         "geometry": {"type": "Polygon", "coordinates": f["geometry"]["coordinates"]}} for f in geo["features"]]}
base_css = re.search(r"<style>(.*?)</style>", (ROOT / "scripts" / "flow_demo_template.html").read_text(encoding="utf-8"), re.S).group(1)

dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
html = (ROOT / "scripts" / "rent_map_template.html").read_text(encoding="utf-8")
for key, val in (("/*__BASE_CSS__*/", base_css), ("__GEO__", dump(geo_min)), ("__DATA__", dump(rent))):
    assert html.count(key) == 1, key
    html = html.replace(key, val)
out = ROOT / "docs" / "map_rent_demo.html"
out.write_text(html, encoding="utf-8")
print(f"{out.relative_to(ROOT)} {out.stat().st_size / 1e6:.2f}MB")
