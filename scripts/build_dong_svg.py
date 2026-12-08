"""부산 행정동 경계 SVG와 전달용 zip 만들기. 가벼운 경계(data/service/busan_dong.geojson, build_map_base.py 출력)를 SVG path로 바꾼다.
동 1개 = path 1개 (id = 행정동코드 10자리, data-gu, data-dong). 색은 CSS 변수/클래스로 칠하면 된다 (기본 fill은 회색).
투영: 위도 중심 코사인 보정한 등각 투영. 출력: data/service/busan_dong_boundary.zip (원본 geojson, 가벼운 geojson, SVG, README)
실행: python build_dong_svg.py
"""
import json
import math
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIGHT = ROOT / "data" / "service" / "busan_dong.geojson"
ORIG = ROOT / "data" / "raw" / "admdongkor_HangJeongDong_ver20260701.geojson"
OUT = ROOT / "data" / "service"
W = 1000  # SVG 가로 픽셀


def main():
    g = json.loads(LIGHT.read_text(encoding="utf-8"))
    by = {}
    for f in g["features"]:
        p = f["properties"]
        by.setdefault(p["code"], {"gu": p["gu"], "dong": p["dong"], "rings": []})["rings"].extend(f["geometry"]["coordinates"])
    pts = [pt for d in by.values() for ring in d["rings"] for pt in ring]
    lon0, lon1 = min(p[0] for p in pts), max(p[0] for p in pts)
    lat0, lat1 = min(p[1] for p in pts), max(p[1] for p in pts)
    k = math.cos(math.radians((lat0 + lat1) / 2))
    scale = W / ((lon1 - lon0) * k)
    H = round((lat1 - lat0) * scale)
    xy = lambda lon, lat: ((lon - lon0) * k * scale, (lat1 - lat) * scale)
    paths = []
    for code, d in sorted(by.items()):
        seg = "".join("M" + "L".join("%.1f,%.1f" % xy(lo, la) for lo, la in ring) + "Z" for ring in d["rings"])
        paths.append(f'<path id="{code}" data-gu="{d["gu"]}" data-dong="{d["dong"]}" d="{seg}"><title>{d["gu"]} {d["dong"]}</title></path>')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">\n'
           '<style>path{fill:#e6e9ee;stroke:#ffffff;stroke-width:.6;stroke-linejoin:round}path:hover{fill:#b9c6d8}</style>\n'
           + "\n".join(paths) + "\n</svg>\n")
    readme = f"""부산 행정동 경계 ({len(by)}개 행정동, 2026-07-01 기준)
- admdongkor_HangJeongDong_ver20260701.geojson : 원본 (vuski/admdongkor), 전국 3,558개. 부산은 sido == "26" (206개). 좌표 EPSG:4326
- busan_dong.geojson : 부산만, 허용오차 약 5m 단순화, 도형 단위로 분해(209개 도형). properties = code(행정동코드 10자리, 원본 adm_cd2), gu, dong, part
- busan_dong.svg : 지도용 SVG. 동 1개 = path 1개, id = 행정동코드(adm_cd2), data-gu/data-dong 속성. fill 은 JS/CSS로 바꾸면 된다
  예) document.getElementById("2611051000").style.fill = "#d62828"
- 행정동코드(adm_cd2)로 생활인구 등 동별 자료와 바로 붙는다 (206/206 일치 확인).
- 라이선스: 원본 저장소의 라이선스를 따른다.
"""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "busan_dong.svg").write_text(svg, encoding="utf-8")
    zp = OUT / "busan_dong_boundary.zip"
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(ORIG, ORIG.name)
        z.write(LIGHT, LIGHT.name)
        z.write(OUT / "busan_dong.svg", "busan_dong.svg")
        z.writestr("README.txt", readme)
    print(f"동 {len(by)}개, SVG {W}x{H}, {len(svg) / 1024:.0f}KB -> {zp} ({zp.stat().st_size / 1e6:.1f}MB)")


if __name__ == "__main__":
    main()
