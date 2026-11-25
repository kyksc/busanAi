"""새로 받은 자료로 만드는 피처 3묶음 (110업종 확장 학습셋 C:/busanAi-ext2의 점포 기준). 관측 시점 T 이전 정보만 쓴다.

Q 분기 변화 (상가정보 분기 스냅샷 27개): T 직전 4개 분기 스냅샷으로
  분기_등장분기수      최근 5개 스냅샷(T-4분기 ~ T) 중 이 상가업소번호가 있던 횟수
  분기_상호변경        T-4분기에도 있던 번호인데 정규화 상호가 달라졌으면 1 (T-4분기에 없으면 결측)
  분기_최근폐업_동종/전체   반경 300m에서 T-1분기에는 있었는데 T에는 없는 번호 수
  분기_최근신규_동종/전체   반경 300m에서 T에는 있는데 T-1분기에는 없는 번호 수
  분기_동업종증감      행정동 x 업종 점포 수 (T / T-1분기 - 1)
P 자리 이력 (place_history.py의 기록 49.9만 건: 상가정보 + 인허가 4종 + 부산시 점포이력 API): 반경 10m, 종료일이 T보다 90일 이상 앞선 기록만
  자리_이전폐업수, 자리_이전평균영업월, 자리_마지막폐업후경과월, 자리_이전기록수
D 행정동 면적·밀도 (admdongkor 행정동 경계 2026-07, EPSG:5179 면적):
  동면적_km2, 동_점포밀도(T 스냅샷 점포 수 / 면적), 동_인구밀도(동총인구 / 면적)
출력: C:/busanAi-ext2/data/new_features_{split}.parquet  (상가업소번호 + 위 피처)
실행: python new_data_features.py
"""
import json
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.spatial import cKDTree

os.environ.setdefault("QUARTERLY", "1")
from build_labels import QUARTER_FILES, normalize_name  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
EXT2 = Path("C:/busanAi-ext2")
SPLITS = {"train_2020": "202012", "train_2021": "202112", "train": "202212", "val": "202312", "test": "202412"}
_to5179 = Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)
IX = {p: i for i, p in enumerate(QUARTER_FILES)}
USE = ["상가업소번호", "상호명", "상권업종소분류명", "시군구명", "행정동명", "경도", "위도"]


def norm_dong(s):
    s, prev = re.sub(r"[\s·.]", "", str(s)), None
    while s != prev:
        s, prev = re.sub(r"제(\d)", r"\1", s), s
    return s


def load_snap(period):
    d = pd.read_csv(RAW / f"상가(상권)정보_부산_{period}.csv", dtype=str, encoding="utf-8-sig", usecols=USE).dropna(subset=["경도", "위도"])
    d = d[d["경도"].astype(float).between(128.7, 129.4) & d["위도"].astype(float).between(34.9, 35.4)].drop_duplicates("상가업소번호")
    d["x"], d["y"] = _to5179.transform(d["경도"].astype(float).values, d["위도"].astype(float).values)
    return d.set_index("상가업소번호")


def near(points, others, ind_pts, ind_oth):
    if len(others) == 0:
        return np.zeros(len(points)), np.zeros(len(points))
    tree_all = cKDTree(others[["x", "y"]].values)
    allc = np.asarray(tree_all.query_ball_point(points[["x", "y"]].values, 300, return_length=True), float)
    same = np.zeros(len(points))
    ind_oth = ind_oth.values
    for ind in pd.unique(ind_pts):
        o = others[ind_oth == ind]
        mk = ind_pts == ind
        if len(o) and mk.any():
            same[mk] = cKDTree(o[["x", "y"]].values).query_ball_point(points.loc[mk, ["x", "y"]].values, 300, return_length=True)
    return allc, same


def quarter_feats(t, ids, inds):
    q = lambda k: QUARTER_FILES[IX[t] - k]
    cur = load_snap(q(0))
    s1, s2, s3, s4 = (load_snap(q(k)) for k in (1, 2, 3, 4))
    pts = cur.reindex(ids)
    ok = pts["x"].notna().values
    out = pd.DataFrame(index=ids)
    sets = [set(x.index) for x in (cur, s1, s2, s3, s4)]
    out["분기_등장분기수"] = [sum(i in s for s in sets) for i in ids]
    p4 = s4["상호명"].map(lambda s: normalize_name(s) if isinstance(s, str) else "")
    cn = pts["상호명"].map(lambda s: normalize_name(s) if isinstance(s, str) else "")
    out["분기_상호변경"] = [(np.nan if i not in p4.index else float(p4[i] != n)) for i, n in zip(ids, cn)]
    closed1 = s1[~s1.index.isin(cur.index)]
    opened = cur[~cur.index.isin(s1.index)]
    p = pts[ok]
    ip = inds[ok]
    for name, others in (("최근폐업", closed1), ("최근신규", opened)):
        a, s = near(p, others, ip, others["상권업종소분류명"])
        out.loc[p.index, f"분기_{name}_전체"], out.loc[p.index, f"분기_{name}_동종"] = a, s
    from collections import Counter
    c0, c1 = Counter(zip(cur["행정동명"], cur["상권업종소분류명"])), Counter(zip(s1["행정동명"], s1["상권업종소분류명"]))
    out["분기_동업종증감"] = [(c0[(h, u)] / c1[(h, u)] - 1) if c1.get((h, u)) else np.nan for h, u in zip(pts["행정동명"], inds)]
    return out


def place_feats(t, pts_xy):
    rec = pd.read_parquet(ROOT / "data" / "service" / "place_records.parquet")
    tdate = pd.Timestamp(f"{t[:4]}-{t[4:]}-01") + pd.offsets.MonthEnd(0)
    rec = rec[rec["end"].notna() & (rec["end"] <= tdate - pd.Timedelta(days=90)) & rec["start"].notna()]
    tree = cKDTree(rec[["x", "y"]].values)
    end, start = rec["end"].values.astype("datetime64[D]"), rec["start"].values.astype("datetime64[D]")
    months = ((end - start).astype(float) / 30.4)
    td = np.datetime64(tdate.date())
    rows = []
    for nb in tree.query_ball_point(pts_xy, 10):
        if not nb:
            rows.append((0, np.nan, np.nan, 0))
            continue
        nb = np.array(nb)
        rows.append((len(nb), float(np.nanmean(months[nb])), float((td - end[nb].max()).astype(float) / 30.4), len(nb)))
    return pd.DataFrame(rows, columns=["자리_이전폐업수", "자리_이전평균영업월", "자리_마지막폐업후경과월", "자리_이전기록수"])


def dong_area():
    g = json.load(open(RAW / "admdongkor_HangJeongDong_ver20260701.geojson", encoding="utf-8"))
    from shapely.geometry import shape
    from shapely.ops import transform
    tr = Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True).transform
    rows = []
    for f in g["features"]:
        p = f["properties"]
        if p["sido"] == "26":
            gu = re.sub(r"\s+", "", p["sggnm"])
            rows.append({"구": gu, "동": norm_dong(p["adm_nm"].split()[-1]), "동면적_km2": transform(tr, shape(f["geometry"])).area / 1e6})
    return pd.DataFrame(rows).groupby(["구", "동"], as_index=False)["동면적_km2"].sum()


def main():
    area = dong_area()
    print(f"행정동 면적 {len(area)}개", flush=True)
    for split, t in SPLITS.items():
        path = EXT2 / "data" / "processed" / f"{split}.parquet"
        if not path.exists():
            print("없음", path)
            continue
        d = pd.read_parquet(path, columns=["상가업소번호", "업종", "구", "행정동명", "경도", "위도", "동총인구"])
        ids = d["상가업소번호"].astype(str).values
        inds = d["업종"].astype(str)
        inds.index = ids
        out = quarter_feats(t, ids, inds)
        x, y = _to5179.transform(d["경도"].astype(float).values, d["위도"].astype(float).values)
        out = pd.concat([out.reset_index(drop=True), place_feats(t, np.c_[x, y])], axis=1)
        out["상가업소번호"] = ids
        dd = pd.DataFrame({"구": d["구"].astype(str).map(lambda s: re.sub(r"\s+", "", s)), "동": d["행정동명"].map(norm_dong)})
        dd = dd.merge(area, on=["구", "동"], how="left")
        out["동면적_km2"] = dd["동면적_km2"].values
        snap = load_snap(t)
        cnt = snap.groupby(["시군구명", "행정동명"]).size()
        key = list(zip(d["구"].astype(str), d["행정동명"].astype(str)))
        out["동_점포밀도"] = [cnt.get(k, np.nan) for k in key] / out["동면적_km2"]
        out["동_인구밀도"] = pd.to_numeric(d["동총인구"], errors="coerce").values / out["동면적_km2"]
        out.to_parquet(EXT2 / "data" / f"new_features_{split}.parquet", index=False)
        print(f"[{split} T={t}] {len(out):,}행, 동면적 채움 {out['동면적_km2'].notna().mean():.1%}, 자리 이전폐업 평균 {out['자리_이전폐업수'].mean():.2f}, "
              f"분기 상호변경 {out['분기_상호변경'].mean():.3f}", flush=True)


if __name__ == "__main__":
    main()
