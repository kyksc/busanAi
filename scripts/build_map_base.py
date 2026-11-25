"""
지도 시각화(시간대 생활인구·뜨는/지는 상권·임대료)가 같이 쓰는 기초 자료를 만든다.

입력
  data/raw/일별 행정동 시간 생활인구 월별 일평균.xlsx   (기준년월, 행정동코드 10자리, 행정동명 "구 동", 시간대 "00시", 주거·직장·방문)
  data/raw/admdongkor_HangJeongDong_ver20260701.geojson  (vuski/admdongkor ver20260701, adm_cd2 = 행정동코드 10자리, EPSG:4326)
출력
  data/service/flow_by_hour.json     행정동 x 24시간 x {주거, 직장, 방문}, 최신월과 1년 전 같은 달
  data/service/busan_dong.geojson    행정동 경계(허용오차 약 5m 단순화, Polygon 단위로 분해)

자료는 시간별 월 평균이라 요일 구분이 없다. 24시간이 갖춰지지 않은 동은 제외하고 목록을 출력한다.
사용: python build_map_base.py [최신월 YYYYMM, 기본 202606]
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
FLOW_XLSX = ROOT / "data" / "raw" / "일별 행정동 시간 생활인구 월별 일평균.xlsx"
BOUNDARY = ROOT / "data" / "raw" / "admdongkor_HangJeongDong_ver20260701.geojson"
OUT_DIR = ROOT / "data" / "service"
TOLERANCE_M = 5.0
DECIMALS = 5  # 약 1.1m. 단순화 허용오차(5m)보다 작다
SERIES = {"평균주거인구수": "resident", "평균직장인구수": "worker", "평균방문인구수": "visitor"}


def prior_year(month):
    return f"{int(month[:4]) - 1}{month[4:]}"


def build_flow(latest):
    months = [latest, prior_year(latest)]
    df = pd.read_excel(FLOW_XLSX, dtype=str)
    df["hour"] = df["시간대"].str[:2].astype(int)
    dongs, dropped = {}, []
    for code, g in df[df["기준년월"].isin(months)].groupby("행정동코드"):
        name = g["행정동명"].iloc[0]
        gu, dong = name.split(" ", 1)
        entry = {"code": code, "gu": gu, "dong": dong}
        ok = True
        for m in months:
            gm = g[g["기준년월"] == m]
            if sorted(gm["hour"]) != list(range(24)):
                ok = False
                dropped.append((code, name, m, f"{gm['hour'].nunique()}시간"))
                continue
            gm = gm.sort_values("hour")
            entry[m] = {v: [int(float(x)) for x in gm[k]] for k, v in SERIES.items()}
        if ok:
            dongs[code] = entry
    return months, dongs, dropped


# ---- 경계 단순화: 위도 35도 부근 등장방형 근사로 미터 좌표를 만들어 Douglas-Peucker ----
def to_xy(coords, lat0):
    a = np.asarray(coords, dtype=float)
    return np.column_stack([a[:, 0] * 111320.0 * math.cos(math.radians(lat0)), a[:, 1] * 110574.0])


def dp_keep(xy, tol):
    """Douglas-Peucker. 유지할 점 인덱스의 불리언 마스크."""
    n = len(xy)
    keep = np.zeros(n, dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        p, q = xy[i], xy[j]
        seg = xy[i + 1:j]
        d = q - p
        L = math.hypot(*d)
        if L == 0:
            dist = np.hypot(*(seg - p).T)
        else:
            dist = np.abs(d[0] * (seg[:, 1] - p[1]) - d[1] * (seg[:, 0] - p[0])) / L
        k = int(np.argmax(dist))
        if dist[k] > tol:
            m = i + 1 + k
            keep[m] = True
            stack += [(i, m), (m, j)]
    return keep


def simplify_ring(ring, tol):
    pts = ring[:-1] if ring[0] == ring[-1] else ring  # 닫힌 고리의 중복 끝점 제거
    lat0 = sum(p[1] for p in pts) / len(pts)
    xy = to_xy(pts, lat0)
    # 고리는 시작점이 임의라서 가장 먼 두 점(근사) 기준으로 둘로 나눠 각각 단순화한다
    far = int(np.argmax(np.hypot(*(xy - xy[0]).T)))
    a = dp_keep(xy[:far + 1], tol)
    b = dp_keep(np.vstack([xy[far:], xy[:1]]), tol)
    kept = [pts[i] for i in range(far + 1) if a[i]]
    kept += [pts[far + i] for i in range(1, len(b) - 1) if b[i]]
    if len(kept) < 3:
        return None
    out = [[round(x, DECIMALS), round(y, DECIMALS)] for x, y in kept]
    return out + [out[0]]


def ring_area_m2(ring):
    lat0 = sum(p[1] for p in ring) / len(ring)
    xy = to_xy(ring, lat0)
    x, y = xy[:, 0], xy[:, 1]
    return 0.5 * float(np.sum(x[:-1] * y[1:] - x[1:] * y[:-1]))


def polygon_area_m2(rings):
    return abs(ring_area_m2(rings[0])) - sum(abs(ring_area_m2(h)) for h in rings[1:])


def build_boundary(flow_dongs):
    g = json.load(open(BOUNDARY, encoding="utf-8"))
    busan = [f for f in g["features"] if f["properties"]["adm_cd2"].startswith("26")]
    by_code = {f["properties"]["adm_cd2"]: f for f in busan}
    feats, stats = [], {"area_before": 0.0, "area_after": 0.0, "pts_before": 0, "pts_after": 0, "dropped_holes": 0, "dropped_parts": 0}
    name_mismatch = []
    for code, d in flow_dongs.items():
        f = by_code.get(code)
        if f is None:
            continue
        adm_nm = f["properties"]["adm_nm"]
        if not d["gu"].strip():  # 원본 엑셀에서 이름이 빈칸인 동(신호동)은 경계 파일의 이름으로 채운다
            d["gu"], d["dong"] = adm_nm.split(" ")[1:3]
            print(f"  이름 보충: {code} -> {d['gu']} {d['dong']}")
        elif adm_nm.split(" ", 1)[1] != f"{d['gu']} {d['dong']}":
            name_mismatch.append((code, f"{d['gu']} {d['dong']}", adm_nm))
        geom = f["geometry"]
        polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
        part = 0
        for rings in polys:
            stats["area_before"] += polygon_area_m2(rings)
            stats["pts_before"] += sum(len(r) for r in rings)
            new = []
            for i, r in enumerate(rings):
                s = simplify_ring(r, TOLERANCE_M)
                if s is None:
                    stats["dropped_holes" if i else "dropped_parts"] += 1
                    if i == 0:
                        break
                    continue
                new.append(s)
            else:
                if new:
                    stats["area_after"] += polygon_area_m2(new)
                    stats["pts_after"] += sum(len(r) for r in new)
                    feats.append({"type": "Feature",
                                  "properties": {"code": code, "gu": d["gu"], "dong": d["dong"], "part": part},
                                  "geometry": {"type": "Polygon", "coordinates": new}})
                    part += 1
    unmatched_flow = [c for c in flow_dongs if c not in by_code]
    unmatched_boundary = [(c, f["properties"]["adm_nm"]) for c, f in by_code.items() if c not in flow_dongs]
    return feats, stats, name_mismatch, unmatched_flow, unmatched_boundary, len(busan)


def main():
    latest = sys.argv[1] if len(sys.argv) > 1 else "202606"
    months, flow, dropped = build_flow(latest)
    print(f"[생활인구] 월 {months}, 24시간 갖춘 동 {len(flow)}곳, 제외 {len(dropped)}건")
    for r in dropped:
        print("  제외:", r)

    feats, st, name_mis, un_flow, un_bnd, n_bnd = build_boundary(flow)
    print(f"[경계] 부산 행정동 {n_bnd}곳(원본), 생활인구 {len(flow)}곳")
    print(f"  매칭 {len(flow) - len(un_flow)}/{len(flow)}, 경계에 없는 동 {un_flow}, 생활인구에 없는 경계 {un_bnd}, 이름 불일치 {name_mis}")
    print(f"  점 수 {st['pts_before']:,} -> {st['pts_after']:,}, 넓이 변화 {100*(st['area_after']/st['area_before']-1):+.3f}%, 버린 조각 {st['dropped_parts']}, 버린 구멍 {st['dropped_holes']}")

    # 경계와 매칭된 동만 남긴다. 경계가 없는 동이 생기면 flow 쪽에서 빼지 않고 보고만 한다
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    meta = {"source": "일별 행정동 시간 생활인구 월별 일평균.xlsx", "months": months, "latest": months[0], "prior_year": months[1],
            "hours": "0~23시", "series": {"resident": "주거", "worker": "직장", "visitor": "방문"},
            "unit": "명(월 일평균)", "note": "시간별 월 평균이라 요일 구분은 없다", "boundary": "vuski/admdongkor ver20260701"}
    flow_out = {"meta": meta, "dongs": sorted(flow.values(), key=lambda d: d["code"])}
    p1 = OUT_DIR / "flow_by_hour.json"
    p1.write_text(json.dumps(flow_out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    geo = {"type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": "EPSG:4326"}}, "features": feats}
    p2 = OUT_DIR / "busan_dong.geojson"
    p2.write_text(json.dumps(geo, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"[저장] {p1.name} {p1.stat().st_size/1e6:.2f}MB, {p2.name} {p2.stat().st_size/1e6:.2f}MB (동 {len({f['properties']['code'] for f in feats})}곳, Polygon {len(feats)}개)")


if __name__ == "__main__":
    main()
