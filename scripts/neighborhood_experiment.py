"""주변 시설·배후 인구 피처를 38업종 T_tuned_all, 그리고 건물+비용대비수요(B+C3) 조합에 더해 본다.

기준·평가는 feature_combo_experiment.py와 같다. 건물 정상 연결 점포만, 시험 구간(test)은 쓰지 않는다.
  val   관측 2020~2022 학습 -> 2023 관측(2024 생존) 평가
  2022  관측 2020~2021 학습 -> 2022 관측(2023 생존) 평가
행정동 주민등록인구(동총인구 등)와 도시철도(최근접역거리, 역이용객수)는 이미 기준 피처에 있다.

G 반경 배후인구 (SGIS 500m 격자, 관측 연도 T 값. 격자 중심이 반경 안에 드는 격자의 합. 파일에 없는 격자는 0)
  반경500m_거주인구, 반경1km_거주인구, 반경500m_가구, 반경1km_가구, 반경500m_종사자, 반경1km_종사자, 반경1km_종사자_대_인구
S 학교 (전국초중등학교위치표준데이터 2026-10. 설립일자가 T 이전인 학교. 지금 운영 중인 학교만 있어 그 사이 폐교는 빠진다)
  반경500m_초등학교수, 반경500m_중고등학교수, 최근접_초등학교거리, 최근접_중고등학교거리
  최근접_대학거리, 반경1km_대학수 (OSM 대학·전문대 캠퍼스 면 중심. 현재 지도 한 장)
A 어린이집 (LOCALDATA 집단급식소 중 업태 '어린이집', T 12월 말 영업 중. 하루 50명 이상 급식하는 곳만 있다)
  반경500m_어린이집수, 최근접_어린이집거리
H 병원 (LOCALDATA 병원·의원, T 12월 말 영업 중)
  최근접_종합병원거리, 반경1km_병원병상수 (종합·일반·한방·치과병원, 요양·정신병원 제외), 반경300m_의원수 (의원·한의원·치과의원)
U 버스 (국토부 전국 버스정류장 위치정보 2026-10-20 수집, 부산BIS. 현재 한 장)
  반경200m_버스정류장수, 최근접_버스정류장거리
K 유치원 (부산교육청 유치원 명부 2026, 좌표는 geocode_kindergarten.py. 설립·폐원일이 없어 모든 연도에 2026년 명부를 쓴다)
  반경500m_유치원수, 최근접_유치원거리
출력: 표준출력 (결과표)
실행: .venv/Scripts/python.exe scripts/neighborhood_experiment.py          G·S·A·H·U 묶음 (2026-11-05 첫 실험)
      .venv/Scripts/python.exe scripts/neighborhood_experiment.py kinder   K 유치원만 기준·B+C3+H에 더한다
"""
import glob
import json
import sys

import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.spatial import cKDTree

import feature_combo_experiment as fc
import grid_features as gf
import kosis_feature_experiment as kx
import make_t_tuned as m

RAW = fc.RAW
SPLITS = fc.SPLITS
TM = Transformer.from_crs("EPSG:5174", "EPSG:5179", always_xy=True)

G_COLS = ["반경500m_거주인구", "반경1km_거주인구", "반경500m_가구", "반경1km_가구", "반경500m_종사자", "반경1km_종사자",
          "반경1km_종사자_대_인구"]
S_COLS = ["반경500m_초등학교수", "반경500m_중고등학교수", "최근접_초등학교거리", "최근접_중고등학교거리", "최근접_대학거리", "반경1km_대학수"]
A_COLS = ["반경500m_어린이집수", "최근접_어린이집거리"]
H_COLS = ["최근접_종합병원거리", "반경1km_병원병상수", "반경300m_의원수"]
U_COLS = ["반경200m_버스정류장수", "최근접_버스정류장거리"]
K_COLS = ["반경500m_유치원수", "최근접_유치원거리"]


def count_within(pts, p, r):
    if len(pts) == 0:
        return np.zeros(len(p))
    return np.array([len(x) for x in cKDTree(pts).query_ball_point(p, r)], float)


def nearest(pts, p):
    return cKDTree(pts).query(p)[0] if len(pts) else np.full(len(p), np.nan)


# ---------------------------------------------------------------- G 격자
def grid_tables():
    cells = gf.load_cells()
    wide = gf.load_stats(cells)
    out = {}
    for y in SPLITS.values():
        t = wide.xs(y, level="연도")
        c = np.c_[t.index.get_level_values("col") * gf.CELL + gf.CELL / 2, t.index.get_level_values("row") * gf.CELL + gf.CELL / 2]
        out[y] = (cKDTree(c), t)
    return out


def grid_features(p, year, grids):
    tree, t = grids[year]
    out = {}
    for r, tag in ((500, "500m"), (1000, "1km")):
        idx = tree.query_ball_point(p, r)
        for kind, name in (("인구", "거주인구"), ("가구", "가구"), ("종사자", "종사자")):
            v = t[kind].values
            out[f"반경{tag}_{name}"] = np.array([v[i].sum() for i in idx], float)
    out["반경1km_종사자_대_인구"] = out["반경1km_종사자"] / (out["반경1km_거주인구"] + 1)
    return out


# ---------------------------------------------------------------- 시설
def license_open(name, kinds=None):
    """LOCALDATA 파일 -> (좌표 5179, 시작일, 끝일, 업태, 병상수). 끝일은 폐업일·취소일 중 이른 값."""
    path = (RAW / ("license" if kx.CITY == "부산" else f"license_{kx.CITY}")) / f"{name}.csv"
    if not path.exists():  # 서울은 61피처에 쓰는 18종만 받았다 (집단급식소 등 없음). 빈 시설로 둔다
        print(f"  {path.name} 없음: 빈 시설로 둠", flush=True)
        empty = np.array([], "datetime64[ns]")
        return {"p": np.zeros((0, 2)), "start": empty, "end": empty, "kind": np.array([], object), "beds": np.zeros(0)}
    d = pd.read_csv(path, dtype=str, encoding="cp949", encoding_errors="replace", low_memory=False)
    if kinds is not None:
        d = d[d["업태구분명"].isin(kinds)]
    x, y = pd.to_numeric(d["좌표정보(X)"], errors="coerce"), pd.to_numeric(d["좌표정보(Y)"], errors="coerce")
    start = pd.to_datetime(d["인허가일자"], errors="coerce")
    end = pd.concat([pd.to_datetime(d[c].where(d[c].str[:4] < "2100"), errors="coerce")
                     for c in ("폐업일자", "인허가취소일자") if c in d], axis=1).min(axis=1)
    # 제외/삭제/전출은 날짜가 없어 언제 없어졌는지 모른다. 뺀다
    keep = x.notna() & start.notna() & ~(d["영업상태명"].str.startswith("제외") & end.isna())
    d, x, y, start, end = d[keep], x[keep], y[keep], start[keep], end[keep]
    xx, yy = TM.transform(x.values, y.values)
    beds = pd.to_numeric(d.get("병상수", pd.Series(0, index=d.index)), errors="coerce").fillna(0).values
    return {"p": np.c_[xx, yy], "start": start.values, "end": end.values, "kind": d["업태구분명"].values, "beds": beds}


def open_at(f, year, kinds=None):
    t = np.datetime64(f"{year}-12-31")
    ok = (f["start"] <= t) & (np.isnat(f["end"]) | (f["end"] > t))
    if kinds is not None:
        ok &= np.isin(f["kind"], kinds)
    return ok


def facilities():
    sch = pd.read_csv(glob.glob(str(RAW / "school" / "전국초중등학교위치표준데이터_*.csv"))[0], dtype=str, encoding="utf-8-sig")
    sch = sch[sch["시도교육청명"].str.contains("부산", na=False)]
    sch_p = fc.xy(pd.to_numeric(sch["경도"]), pd.to_numeric(sch["위도"]))
    uni = [e for e in json.loads((RAW / "osm" / "universities.json").read_text(encoding="utf-8"))["elements"]
           if e["type"] != "node" and "center" in e and e.get("tags", {}).get("name")
           and not any(w in e["tags"]["name"] for w in ("부지", "예정"))]
    bus = pd.read_csv(sorted(glob.glob(str(RAW / "bus" / "국토교통부_전국버스정류장위치정보_*.csv")))[-1], dtype=str, encoding="cp949")
    bus = bus[bus["관리도시명"] == "부산BIS"]
    return {
        "school_p": sch_p, "school_year": pd.to_datetime(sch["설립일자"], errors="coerce").dt.year.fillna(1900).values,
        "school_se": sch["학교급구분"].values,
        "uni_p": fc.xy([e["center"]["lon"] for e in uni], [e["center"]["lat"] for e in uni]),
        "bus_p": fc.xy(pd.to_numeric(bus["경도"]), pd.to_numeric(bus["위도"])),
        "hosp": license_open("건강_병원"), "clinic": license_open("건강_의원", ["의원", "한의원", "치과의원"]),
        "daycare": license_open("식품_집단급식소", ["어린이집"]),
        "kinder_p": kinder_points(),
    }


def kinder_points():
    k = pd.read_csv(fc.CACHE / "kindergarten_2026.csv", dtype=str, encoding="utf-8-sig").dropna(subset=["경도"])
    return fc.xy(pd.to_numeric(k["경도"]), pd.to_numeric(k["위도"]))


def facility_features(p, year, fac):
    out = {}
    built = fac["school_year"] <= year
    elem = fac["school_p"][built & (fac["school_se"] == "초등학교")]
    mid = fac["school_p"][built & np.isin(fac["school_se"], ["중학교", "고등학교"])]
    out["반경500m_초등학교수"] = count_within(elem, p, 500)
    out["반경500m_중고등학교수"] = count_within(mid, p, 500)
    out["최근접_초등학교거리"] = nearest(elem, p)
    out["최근접_중고등학교거리"] = nearest(mid, p)
    out["최근접_대학거리"] = nearest(fac["uni_p"], p)
    out["반경1km_대학수"] = count_within(fac["uni_p"], p, 1000)

    dc = fac["daycare"]
    dp = dc["p"][open_at(dc, year)]
    out["반경500m_어린이집수"] = count_within(dp, p, 500)
    out["최근접_어린이집거리"] = nearest(dp, p)

    h = fac["hosp"]
    out["최근접_종합병원거리"] = nearest(h["p"][open_at(h, year, ["종합병원"])], p)
    ok = open_at(h, year, ["종합병원", "병원", "한방병원", "치과병원"])
    idx = cKDTree(h["p"][ok]).query_ball_point(p, 1000)
    beds = h["beds"][ok]
    out["반경1km_병원병상수"] = np.array([beds[i].sum() for i in idx], float)
    c = fac["clinic"]
    out["반경300m_의원수"] = count_within(c["p"][open_at(c, year)], p, 300)

    out["반경200m_버스정류장수"] = count_within(fac["bus_p"], p, 200)
    out["최근접_버스정류장거리"] = nearest(fac["bus_p"], p)
    out["반경500m_유치원수"] = count_within(fac["kinder_p"], p, 500)
    out["최근접_유치원거리"] = nearest(fac["kinder_p"], p)
    return out


def add_features(data):
    grids, fac = grid_tables(), facilities()
    for s, d in data.items():
        y = SPLITS[s]
        p = fc.xy(d["경도"], d["위도"])
        f = grid_features(p, y, grids) | facility_features(p, y, fac)
        data[s] = pd.concat([d, pd.DataFrame(f, index=d.index)], axis=1)
    return data


def main():
    data = fc.build()
    for s, d in data.items():
        data[s] = d[d["건물_상태"] == "정상"].reset_index(drop=True)
    data = add_features(data)
    groups = {"G 배후인구": G_COLS, "S 학교": S_COLS, "A 어린이집": A_COLS, "H 병원": H_COLS, "U 버스": U_COLS, "K 유치원": K_COLS}
    for name, cols in groups.items():
        for c in cols:
            v = data["val"][c]
            print(f"  {name} {c}: 채움 val {v.notna().mean():.1%} / train_2020 {data['train_2020'][c].notna().mean():.1%}, "
                  f"val 중앙값 {v.median():.1f}, val 폐업 상관 {v.corr(1 - data['val']['survived'], method='spearman'):+.3f}", flush=True)
    bc3 = fc.groups_of(data)["B 건물"] + fc.C_GROUPS["C3 비용대비수요"]
    if sys.argv[1:] == ["kinder"]:
        configs = {"기준 T_tuned_all": m.FEATURES, "+ K 유치원": m.FEATURES + K_COLS, "+ A 어린이집 + K 유치원": m.FEATURES + A_COLS + K_COLS,
                   "B + C3 + H": m.FEATURES + bc3 + H_COLS, "B + C3 + H + K": m.FEATURES + bc3 + H_COLS + K_COLS}
        return evaluate(data, configs)
    every = sum([c for n, c in groups.items() if n != "K 유치원"], [])
    configs = {"기준 T_tuned_all": m.FEATURES} | {f"+ {n}": m.FEATURES + c for n, c in groups.items()} | {
        "+ 다섯 묶음 전부": m.FEATURES + every,
        "B + C3 (지난 최고)": m.FEATURES + bc3,
        "B + C3 + 다섯 묶음 전부": m.FEATURES + bc3 + every,
    }
    evaluate(data, configs)


def evaluate(data, configs):
    for w in kx.WINDOWS:
        preds = {}
        for n, f in configs.items():
            preds[n] = (fc.run(data, w, f, m.SEEDS), len(f))
            print(f"  {w} {n} 학습 끝", flush=True)
        fc.report(data, w, preds, "기준 T_tuned_all")


if __name__ == "__main__":
    main()
