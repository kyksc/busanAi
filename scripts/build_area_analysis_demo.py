"""
상권분석 시연 페이지(단일 HTML)를 만든다. 지도를 눌러 위치와 반경을 정하면 점포·인구·교통·임대료·점포 증감을 한 화면에서 본다.

입력: data/raw/상가(상권)정보_부산_202606.csv                 현재 점포 (지도 점, 업종 현황)
      data/processed/sangga_labeled_202412_202512.csv        1년 생존 라벨 (2024-12 -> 2025-12, 재등록 보정 후)
      data/service/flow_by_hour.json, busan_dong.geojson     생활인구, 행정동 경계
      data/service/area_trend.json, rent_by_area.json        점포 증감(2025 창), 임대료
      data/raw/도시철도역사정보_표준데이터.csv, 부산교통공사_역별수송실적_20241231.csv
      data/interim/kindergarten_2026.csv
출력: docs/map_area_analysis_demo.html

점포 좌표는 (경도-128.70)/2e-5, (위도-34.80)/2e-5를 uint16으로 담아 base64로 넣는다(약 2m 단위). 업종은 중분류(75개) 번호,
생존 레이어는 상위 비트에 생존 여부를 같이 담는다. 경쟁 강도는 부산 점포 위치 4,000곳 표본에서 반경 안 업종별 점포 수의
분위수(5% 단위)를 미리 구해 두고, 화면에서 이 반경의 점포 수가 표본의 몇 %보다 많은지로 5칸을 정한다.
"""
import base64
import csv
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import access_features as acc  # noqa: E402
import build_labels as bl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LON0, LAT0, RES = 128.70, 34.80, 2e-5
GROUPS = ["외식업", "소매업", "서비스업"]
GROUP_OF = {"음식": "외식업", "소매": "소매업"}  # 나머지 대분류는 서비스업 (build_area_trend.py와 같은 규칙)
RADII = (500, 1000, 2000)
SAMPLE = 4000
to5179 = Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)
dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
b64 = lambda a: base64.b64encode(np.ascontiguousarray(a).tobytes()).decode()


def quant(lon, lat):
    x = np.rint((np.asarray(lon, float) - LON0) / RES)
    y = np.rint((np.asarray(lat, float) - LAT0) / RES)
    assert x.min() >= 0 and y.min() >= 0 and x.max() < 65536 and y.max() < 65536
    return x.astype("<u2"), y.astype("<u2")


def main():
    # ---- 점포 ----
    cur = pd.read_csv(ROOT / "data" / "raw" / "상가(상권)정보_부산_202606.csv", dtype=str, usecols=["상권업종대분류명", "상권업종중분류명", "경도", "위도"]).dropna()
    cur[["경도", "위도"]] = cur[["경도", "위도"]].astype(float)
    lab = pd.read_csv(ROOT / "data" / "processed" / "sangga_labeled_202412_202512.csv", dtype=str,
                      usecols=["상권업종대분류명", "상권업종중분류명", "경도", "위도", "survived"]).dropna()
    lab[["경도", "위도"]] = lab[["경도", "위도"]].astype(float)
    lab["survived"] = lab["survived"].astype(int)
    both = pd.concat([cur[["상권업종대분류명", "상권업종중분류명"]], lab[["상권업종대분류명", "상권업종중분류명"]]])
    order = both.groupby(["상권업종대분류명", "상권업종중분류명"]).size().sort_values(ascending=False)
    cats = [{"n": mid, "m": major, "g": GROUP_OF.get(major, "서비스업")} for (major, mid) in order.index]
    cid = {c["n"]: i for i, c in enumerate(cats)}
    assert len(cats) < 128 and len(cid) == len(cats), "중분류 이름이 대분류마다 겹치거나 128개 이상"
    cur["c"] = cur["상권업종중분류명"].map(cid).astype(int)
    lab["c"] = lab["상권업종중분류명"].map(cid).astype(int)

    cx, cy = quant(cur["경도"], cur["위도"])
    lx, ly = quant(lab["경도"], lab["위도"])
    stores = {"x": b64(cx), "y": b64(cy), "c": b64(cur["c"].to_numpy().astype("u1"))}
    surv = {"x": b64(lx), "y": b64(ly), "c": b64((lab["c"].to_numpy() | (lab["survived"].to_numpy() << 7)).astype("u1"))}

    # 부산 전체 1년 생존율 (전체 / 그룹 / 중분류)
    lab["g"] = [cats[i]["g"] for i in lab["c"]]
    busan_surv = {"all": [int(len(lab)), round(float(lab["survived"].mean()), 4)]}
    for g, d in lab.groupby("g"):
        busan_surv[g] = [int(len(d)), round(float(d["survived"].mean()), 4)]
    for c, d in lab.groupby("c"):
        busan_surv[cats[c]["n"]] = [int(len(d)), round(float(d["survived"].mean()), 4)]

    # 경쟁 강도: 점포 위치 표본에서 반경 안 업종별 점포 수 분위수 (0, 5, ..., 100%)
    xy = np.column_stack(to5179.transform(cur["경도"].to_numpy(), cur["위도"].to_numpy()))
    tree = cKDTree(xy)
    rng = np.random.default_rng(0)
    samp = rng.choice(len(xy), SAMPLE, replace=False)
    cvals = cur["c"].to_numpy()
    gidx = {g: [i for i, c in enumerate(cats) if c["g"] == g] for g in GROUPS}
    qs = np.arange(0, 101, 5)
    cuts = {}
    for r in RADII:
        neigh = tree.query_ball_point(xy[samp], r)
        cnt = np.zeros((SAMPLE, len(cats)), dtype=np.int32)
        for j, nb in enumerate(neigh):
            cnt[j] = np.bincount(cvals[nb], minlength=len(cats))
        d = {"all": np.percentile(cnt.sum(1), qs).round().astype(int).tolist()}
        for g in GROUPS:
            d[g] = np.percentile(cnt[:, gidx[g]].sum(1), qs).round().astype(int).tolist()
        for i, c in enumerate(cats):
            d[c["n"]] = np.percentile(cnt[:, i], qs).round().astype(int).tolist()
        cuts[str(r)] = d

    # ---- 행정동 경계, 생활인구, 점포 증감 ----
    geo = json.loads((ROOT / "data" / "service" / "busan_dong.geojson").read_text(encoding="utf-8"))
    feats = []
    for f in geo["features"]:
        rings = f["geometry"]["coordinates"]
        area = 0.0
        for k, ring in enumerate(rings):
            px, py = to5179.transform([p[0] for p in ring], [p[1] for p in ring])
            a = 0.5 * abs(sum(px[i] * py[i + 1] - px[i + 1] * py[i] for i in range(len(ring) - 1)))
            area += a if k == 0 else -a
        feats.append({"c": f["properties"]["code"], "a": round(area), "r": rings})
    flow = json.loads((ROOT / "data" / "service" / "flow_by_hour.json").read_text(encoding="utf-8"))
    trend = json.loads((ROOT / "data" / "service" / "area_trend.json").read_text(encoding="utf-8"))
    wi = trend["meta"]["window_order"].index("2025")
    keep = ["all"] + GROUPS
    tdata = {d["code"]: {k: d["d"][k]["w"][wi] for k in keep if k in d["d"]} for d in trend["dongs"]}
    rent = json.loads((ROOT / "data" / "service" / "rent_by_area.json").read_text(encoding="utf-8"))

    # ---- 지하철역 (좌표, 노선, 2024 일평균 승하차) ----
    rid = acc.load_ridership("202412")
    st = {}
    with open(acc.STATION_PATH, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            try:
                lat, lon = float(row["역위도"]), float(row["역경도"])
            except (TypeError, ValueError):
                continue
            if not (acc.LAT_RANGE[0] <= lat <= acc.LAT_RANGE[1] and acc.LON_RANGE[0] <= lon <= acc.LON_RANGE[1]):
                continue
            name = acc.normalize_station(row["역사명"])
            line = row["노선명"].replace("부산도시철도 ", "").replace("부산 도시철도 ", "").replace("부산-김해경전철", "김해경전철")
            for e in st.setdefault(name, []):
                if abs(e["lat"] - lat) < 0.004 and abs(e["lon"] - lon) < 0.005:
                    e["lines"].add(line); break
            else:
                st[name].append({"lat": lat, "lon": lon, "lines": {line}})
    stations = []
    for name, es in st.items():
        for e in es:
            stations.append({"n": name, "lat": round(e["lat"], 5), "lon": round(e["lon"], 5), "l": sorted(e["lines"]),
                             "d": round(rid[name] / 366) if name in rid else None})
    kd = pd.read_csv(ROOT / "data" / "interim" / "kindergarten_2026.csv", encoding="utf-8-sig").dropna(subset=["경도", "위도"])
    kinder = [[r["유치원명"], r["구분"], round(float(r["경도"]), 5), round(float(r["위도"]), 5)] for _, r in kd.iterrows()]

    data = {
        "meta": {"lon0": LON0, "lat0": LAT0, "res": RES, "groups": GROUPS, "radii": list(RADII), "sample": SAMPLE,
                 "stores_month": "2026-06", "survival": "2024-12 → 2025-12", "flow_months": flow["meta"]["months"],
                 "n_stores": int(len(cur)), "n_surv": int(len(lab)), "station_year": "2024"},
        "cats": cats, "stores": stores, "surv": surv, "busan_surv": busan_surv, "cuts": cuts,
        "geo": feats, "flow": {d["code"]: {"g": d["gu"], "d": d["dong"], **{m: d[m] for m in flow["meta"]["months"]}} for d in flow["dongs"]},
        "trend": tdata, "trend_meta": {"from": trend["meta"]["windows"]["2025"]["from"], "to": trend["meta"]["windows"]["2025"]["to"], "min": trend["meta"]["min_sample"]},
        "rent": rent, "stations": stations, "kinder": kinder,
    }
    base_css = re.search(r"<style>(.*?)</style>", (ROOT / "scripts" / "flow_demo_template.html").read_text(encoding="utf-8"), re.S).group(1)
    html = (ROOT / "scripts" / "area_analysis_template.html").read_text(encoding="utf-8")
    for key, val in (("/*__BASE_CSS__*/", base_css), ("__DATA__", dump(data))):
        assert html.count(key) == 1, key
        html = html.replace(key, val)
    out = ROOT / "docs" / "map_area_analysis_demo.html"
    out.write_text(html, encoding="utf-8")
    print(f"{out.relative_to(ROOT)} {out.stat().st_size / 1e6:.2f}MB, 점포 {len(cur):,} 생존레이어 {len(lab):,} 업종 {len(cats)} 역 {len(stations)} 유치원 {len(kinder)}")
    print("노선:", sorted({l for s in stations for l in s["l"]}))


if __name__ == "__main__":
    main()
