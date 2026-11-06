"""
행정동 경계 SVG 지도(frontend ScoreMap 등)가 읽는 정적 JSON을 만든다.

입력: data/raw/busan_dong_boundary/busan_dong.geojson
      (팀원이 data/raw/busan_dong_boundary.zip 으로 공유. vuski/admdongkor ver20260701 에서 부산만 잘라 약 5m 허용오차로 단순화.
       도형 단위로 나뉘어 있어 209개 도형 = 206개 행정동. 라이선스는 원본 저장소를 따른다)
출력: frontend/public/data/busan_dong_paths.json
      { "viewBox": [x, y, w, h], "dongs": [{ "code", "gu", "name", "d": SVG path, "label": [x, y] }] }

경위도를 화면 좌표로 바꾸는 투영은 부산 중심 위도의 cos 로 경도를 줄이는 등장방형 투영이다 (부산 정도 넓이에서는 왜곡이 작다).
1 단위 = 약 11m. 좌표는 소수 첫째 자리까지만 남긴다 (약 1m).
동 이름표 위치는 가장 넓은 조각의 면적 중심이다.
pandas 없이 표준 라이브러리만 쓴다.
"""
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "raw" / "busan_dong_boundary" / "busan_dong.geojson"
OUT = ROOT / "frontend" / "public" / "data" / "busan_dong_paths.json"
SCALE = 10000  # 위도 1도 = 10,000 단위
PAD = 40


def ring_area_centroid(pts):
    """다각형 면적(부호 없음)과 면적 중심"""
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        cross = x0 * y1 - x1 * y0
        a += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if abs(a) < 1e-9:
        return 0.0, (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
    return abs(a) / 2, (cx / (3 * a), cy / (3 * a))


def main():
    if not SRC.exists():
        raise SystemExit(f"{SRC.relative_to(ROOT)} 가 없습니다. data/raw/busan_dong_boundary.zip 을 같은 폴더에 풀어 주세요.")
    features = json.loads(SRC.read_text(encoding="utf-8"))["features"]
    all_pts = [p for f in features for ring in f["geometry"]["coordinates"] for p in ring]
    lon0 = sum(p[0] for p in all_pts) / len(all_pts)
    lat0 = sum(p[1] for p in all_pts) / len(all_pts)
    kx = math.cos(math.radians(lat0))

    def proj(lon, lat):
        return (lon - lon0) * kx * SCALE, -(lat - lat0) * SCALE

    dongs = {}
    xs, ys = [], []
    for f in features:
        props = f["properties"]
        entry = dongs.setdefault(props["code"], {"code": props["code"], "gu": props["gu"], "name": props["dong"], "d": "", "_best": (-1, None)})
        for ring in f["geometry"]["coordinates"]:
            pts = [proj(lon, lat) for lon, lat in ring]
            if pts[0] == pts[-1]:
                pts = pts[:-1]
            xs += [p[0] for p in pts]
            ys += [p[1] for p in pts]
            entry["d"] += "M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + "Z"
            area, centroid = ring_area_centroid(pts)
            if area > entry["_best"][0]:
                entry["_best"] = (area, centroid)

    out = []
    for e in dongs.values():
        cx, cy = e.pop("_best")[1]
        e["label"] = [round(cx, 1), round(cy, 1)]
        out.append(e)
    out.sort(key=lambda e: e["code"])

    min_x, min_y = min(xs) - PAD, min(ys) - PAD
    view_box = [round(min_x, 1), round(min_y, 1), round(max(xs) - min(xs) + 2 * PAD, 1), round(max(ys) - min(ys) + 2 * PAD, 1)]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"viewBox": view_box, "dongs": out}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(out)}개 동 저장: {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1024:.0f}KB), viewBox {view_box}")


if __name__ == "__main__":
    main()
