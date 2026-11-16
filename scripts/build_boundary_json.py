"""
행정동 경계 SVG 지도(frontend ScoreMap)가 읽는 정적 JSON을 도시별로 만든다.

입력: data/raw/busan_dong_boundary.zip (팀원 공유, 압축을 풀지 않고 바로 읽는다)
      - 부산: busan_dong.geojson (vuski/admdongkor ver20260701 에서 부산만 잘라 약 5m 허용오차로 단순화해 둔 것)
      - 서울: admdongkor_HangJeongDong_ver20260701.geojson (전국 원본, 같은 출처) 에서 서울(sido 11)만 잘라
              여기서 약 5m 허용오차(Douglas-Peucker)로 단순화한다
      라이선스는 원본 저장소(vuski/admdongkor)를 따른다.
출력: frontend/public/data/{busan,seoul}_dong_paths.json
      { "viewBox": [x, y, w, h], "dongs": [{ "code", "gu", "name", "d": SVG path, "label": [x, y], "note"? }] }

동 이름은 점수표 표기로 맞춘다 (규칙과 합친 동은 dong_names.py). 바꾼 짝은 실행할 때 출력한다.
경위도를 화면 좌표로 바꾸는 투영은 도시 중심 위도의 cos 로 경도를 줄이는 등장방형 투영이다 (도시 정도 넓이에서는 왜곡이 작다).
1 단위 = 약 11m. 좌표는 소수 첫째 자리까지만 남긴다 (약 1m). 동 이름표 위치는 가장 넓은 조각의 면적 중심이다.
pandas 없이 표준 라이브러리만 쓴다.

실행: python scripts/build_boundary_json.py            (두 도시 모두)
      python scripts/build_boundary_json.py seoul      (한 도시만)
"""
import json
import math
import sys
import zipfile
from pathlib import Path

from dong_names import CITIES, MERGED, NOTES, dong_list, normalize

ROOT = Path(__file__).resolve().parent.parent
ZIP = ROOT / "data" / "raw" / "busan_dong_boundary.zip"
NATIONWIDE = "admdongkor_HangJeongDong_ver20260701.geojson"
SCALE = 10000  # 위도 1도 = 10,000 단위 (1 단위 ≈ 11m)
PAD = 40
SIMPLIFY = 5 / 11.1  # 약 5m (부산 파일과 같은 허용오차)


def out_path(city):
    return ROOT / "frontend" / "public" / "data" / f"{city}_dong_paths.json"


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


def simplify(pts, eps):
    """Douglas-Peucker (반복문). 닫힌 고리는 첫 점·가장 먼 점 두 조각으로 나눠 단순화한다"""
    if len(pts) < 5:
        return pts

    def dp(seg):
        keep = [False] * len(seg)
        keep[0] = keep[-1] = True
        stack = [(0, len(seg) - 1)]
        while stack:
            i, j = stack.pop()
            (x0, y0), (x1, y1) = seg[i], seg[j]
            dx, dy = x1 - x0, y1 - y0
            norm = math.hypot(dx, dy)
            best, idx = -1.0, -1
            for k in range(i + 1, j):
                px, py = seg[k]
                d = abs(dy * (px - x0) - dx * (py - y0)) / norm if norm else math.hypot(px - x0, py - y0)
                if d > best:
                    best, idx = d, k
            if best > eps:
                keep[idx] = True
                stack += [(i, idx), (idx, j)]
        return [p for p, k in zip(seg, keep) if k]

    far = max(range(len(pts)), key=lambda k: (pts[k][0] - pts[0][0]) ** 2 + (pts[k][1] - pts[0][1]) ** 2)
    out = dp(pts[: far + 1])[:-1] + dp(pts[far:] + [pts[0]])[:-1]
    return out if len(out) >= 3 else pts


def dissolve(rings):
    """맞닿은 고리들을 겉 테두리 하나로 합친다 (겹치는 변을 지우고 남은 변을 이어 붙인다). 실패하면 None"""
    edges = {}
    for ring in rings:
        pts = [tuple(p) for p in ring]
        if pts[0] == pts[-1]:
            pts = pts[:-1]
        for a, b in zip(pts, pts[1:] + pts[:1]):
            if (b, a) in edges:
                del edges[(b, a)]  # 두 동이 같이 쓰는 경계
            else:
                edges[(a, b)] = True
    nxt = {}
    for a, b in edges:
        if a in nxt:
            return None  # 한 점에서 갈림 → 단순한 합치기 아님
        nxt[a] = b
    start = next(iter(nxt))
    out, cur = [start], nxt[start]
    while cur != start:
        out.append(cur)
        cur = nxt.get(cur)
        if cur is None or len(out) > len(nxt):
            return None
    if len(out) != len(edges):
        return None  # 고리가 하나로 안 이어짐 (떨어진 조각이 있음)
    return out + [start]


def load_features(city, sido):
    """(구, 경계 파일 동 이름, 행정동코드, 고리 목록[경위도]) 목록"""
    with zipfile.ZipFile(ZIP) as z:
        if city == "busan":
            fs = json.loads(z.read("busan_dong.geojson"))["features"]
            return [(f["properties"]["gu"], f["properties"]["dong"], f["properties"]["code"], f["geometry"]["coordinates"], False) for f in fs]
        fs = json.loads(z.read(NATIONWIDE))["features"]
    out = []
    for f in fs:
        p = f["properties"]
        if p["sido"] != sido:
            continue
        g = f["geometry"]
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        rings = [ring for poly in polys for ring in poly]
        out.append((p["sggnm"], p["adm_nm"].split()[-1], p["adm_cd2"], rings, True))
    return out


def build(city):
    city_name, sido = CITIES[city]
    if not ZIP.exists():
        raise SystemExit(f"{ZIP.relative_to(ROOT)} 가 없습니다. 팀 공유 드라이브에서 받아 data/raw/ 에 두세요.")
    features = load_features(city, sido)

    # 합친 동: 경계 파일 이름 → 점수표 이름
    by_gu = dong_list(ROOT, city)
    merged_from = {(gu, part): name for (c, gu, name), parts in MERGED.items() if c == city for part in parts}
    merged_codes = {}
    groups = {}
    for f in features:
        if (f[0], f[1]) in merged_from:
            groups.setdefault((f[0], merged_from[(f[0], f[1])]), []).append(f)
    for (gu, name), parts in groups.items():
        outline = dissolve([ring for f in parts for ring in f[3]])
        if outline is None:
            raise SystemExit(f"{gu} {name}: 합칠 동들의 경계가 한 테두리로 이어지지 않습니다. 팀장에게 보고하세요.")
        merged_codes[(gu, name)] = [f"{f[1]}({f[2]})" for f in parts]
        features = [f for f in features if f not in parts] + [(gu, name, min(f[2] for f in parts), [outline], parts[0][4])]

    all_pts = [p for f in features for ring in f[3] for p in ring]
    lon0 = sum(p[0] for p in all_pts) / len(all_pts)
    lat0 = sum(p[1] for p in all_pts) / len(all_pts)
    kx = math.cos(math.radians(lat0))

    def proj(lon, lat):
        return (lon - lon0) * kx * SCALE, -(lat - lat0) * SCALE

    dongs, renamed = {}, set()
    xs, ys = [], []
    for gu, raw_name, code, rings, needs_simplify in features:
        name = normalize(raw_name, set(by_gu.get(gu, [])))
        if name != raw_name:
            renamed.add(f"{gu} {raw_name} → {name}")
        entry = dongs.setdefault((gu, name), {"code": code, "gu": gu, "name": name, "d": "", "_best": (-1, None)})
        for ring in rings:
            pts = [proj(lon, lat) for lon, lat in ring]
            if pts[0] == pts[-1]:
                pts = pts[:-1]
            if needs_simplify:
                pts = simplify(pts, SIMPLIFY)
            xs += [p[0] for p in pts]
            ys += [p[1] for p in pts]
            entry["d"] += "M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + "Z"
            area, centroid = ring_area_centroid(pts)
            if area > entry["_best"][0]:
                entry["_best"] = (area, centroid)

    missing = sorted(f"{gu} {d}" for gu, ds in by_gu.items() for d in ds if (gu, d) not in dongs)
    out = []
    for e in dongs.values():
        cx, cy = e.pop("_best")[1]
        e["label"] = [round(cx, 1), round(cy, 1)]
        note = NOTES.get((city, e["gu"], e["name"]))
        if note:
            e["note"] = note
        out.append(e)
    out.sort(key=lambda e: e["code"])

    min_x, min_y = min(xs) - PAD, min(ys) - PAD
    view_box = [round(min_x, 1), round(min_y, 1), round(max(xs) - min(xs) + 2 * PAD, 1), round(max(ys) - min(ys) + 2 * PAD, 1)]
    dst = out_path(city)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps({"viewBox": view_box, "dongs": out}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"[{city_name}] {len(out)}개 동 저장: {dst.relative_to(ROOT)} ({dst.stat().st_size / 1024:.0f}KB), viewBox {view_box}")
    for line in sorted(renamed):
        print(f"  표기 규칙으로 바꿈: {line}")
    for (gu, name), parts in merged_codes.items():
        print(f"  합친 동: {gu} {' + '.join(parts)} → {name}")
    print(f"  점수표에 있는데 경계가 없는 동: {missing or '없음'}")
    extra = sorted(f"{e['gu']} {e['name']}" for e in out if e["name"] not in by_gu.get(e["gu"], []))
    print(f"  경계에만 있는 동(지도에 회색): {extra or '없음'}")


def main():
    for city in sys.argv[1:] or list(CITIES):
        build(city)


if __name__ == "__main__":
    main()
